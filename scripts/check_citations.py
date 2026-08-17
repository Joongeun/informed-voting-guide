#!/usr/bin/env python3
"""Citation integrity check — the highest-value gate in the project.

Broken or non-supporting sourcing is the failure mode that ends this product's
credibility outright, so it fails the build rather than warning.

For every citation in the corpus:
  1. the URL resolves (2xx)
  2. where an evidence entry carries `supports_quote`, that text actually appears
     on the cited page

Results are cached in .cache/citations.json keyed by (url, quote-hash) so reruns
are fast and we do not hammer sources. Use --refresh to re-check everything, or
--max-age DAYS to re-check entries older than a cutoff.

Network failures are reported separately from content failures: a source being
temporarily down is not the same as a citation being wrong, and only the latter
should block a merge.
"""

from __future__ import annotations

import argparse
import hashlib
import html
import json
import re
import sys
import time
from datetime import date, datetime, timedelta
from pathlib import Path
from urllib.parse import urlparse

import requests

import corpus_yaml

ROOT = Path(__file__).resolve().parent.parent
PRIMITIVES_DIR = ROOT / "primitives"
CACHE_PATH = ROOT / ".cache" / "citations.json"

UA = ("Mozilla/5.0 (compatible; VotingResearchAgent/0.1; "
      "citation-integrity-check)")
TIMEOUT = 25
POLITE_DELAY = 1.0   # seconds between requests to the same host
MIN_RENDERED_TEXT = 400  # below this, the page gave us no prose to check against


def norm(text: str) -> str:
    """Normalize for quote matching: collapse whitespace, unify quotes/dashes, casefold.

    Also drops whitespace sitting immediately before punctuation. Stripping an
    inline tag turns "San Francisco</em>, have" into "San Francisco , have", which
    made a verbatim-correct quote fail to match. That false positive is the worst
    outcome this checker can produce -- flagging honest citations as fabricated
    teaches everyone to ignore the gate.
    """
    for a, b in (("\u2019", "'"), ("\u2018", "'"), ("\u201c", '"'), ("\u201d", '"'),
                 ("\u2013", "-"), ("\u2014", "-"), ("\u00a0", " "), ("\u200b", "")):
        text = text.replace(a, b)
    text = re.sub(r"\s+", " ", text).strip().casefold()
    return re.sub(r"\s+([,.;:!?%)\]])", r"\1", text)


def strip_html(raw: str) -> str:
    """Strip tags and decode ALL HTML entities.

    Hand-listing a few named entities was not enough. California's LAO serves
    non-breaking spaces and hyphens as numeric references (&#160;, &#8209;), so
    "almost $18 billion" arrives as "almost $18&#160;billion" and a
    verbatim-correct quote fails to match. That false positive would have made
    us discard good research as fabricated -- the most expensive kind of bug
    this checker can have.
    """
    raw = re.sub(r"(?is)<(script|style|noscript)[^>]*>.*?</\1>", " ", raw)
    raw = re.sub(r"(?s)<!--.*?-->", " ", raw)
    raw = re.sub(r"(?s)<[^>]+>", " ", raw)
    return html.unescape(raw)


def iter_citations(node, path=""):
    if isinstance(node, dict):
        for key, val in node.items():
            here = f"{path}.{key}" if path else key
            if key == "citation" and isinstance(val, dict) and "url" in val:
                yield here, val, node
            else:
                yield from iter_citations(val, here)
    elif isinstance(node, list):
        for i, item in enumerate(node):
            yield from iter_citations(item, f"{path}[{i}]")


def cache_key(url: str, quote: str | None) -> str:
    h = hashlib.sha256((url + "\x00" + (quote or "")).encode()).hexdigest()
    return h[:32]


def fetch(session: requests.Session, url: str, last_hit: dict) -> tuple[int | None, str, str]:
    """Return (status, text, error). Polite per-host delay."""
    host = urlparse(url).hostname or ""
    since = time.monotonic() - last_hit.get(host, 0.0)
    if since < POLITE_DELAY:
        time.sleep(POLITE_DELAY - since)
    try:
        resp = session.get(url, timeout=TIMEOUT, allow_redirects=True,
                           headers={"User-Agent": UA})
        last_hit[host] = time.monotonic()
        # requests falls back to ISO-8859-1 when a page declares no charset,
        # which mangles UTF-8: a non-breaking space becomes "\u00c2 " and a
        # verbatim-correct quote stops matching mid-sentence. Sniff instead.
        if "charset" not in resp.headers.get("content-type", "").lower():
            resp.encoding = resp.apparent_encoding or "utf-8"
    except requests.RequestException as exc:
        last_hit[host] = time.monotonic()
        return None, "", f"{type(exc).__name__}: {exc}"

    ctype = resp.headers.get("content-type", "")
    if "pdf" in ctype.lower() or url.lower().endswith(".pdf"):
        return resp.status_code, "", "PDF"
    return resp.status_code, strip_html(resp.text), ""


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--refresh", action="store_true", help="ignore the cache entirely")
    ap.add_argument("--max-age", type=int, default=30,
                    help="re-check cached entries older than N days (default 30)")
    ap.add_argument("--allow-network-failures", action="store_true",
                    help="treat unreachable URLs as warnings, not errors (use in flaky CI)")
    args = ap.parse_args()

    if not PRIMITIVES_DIR.exists() or not any(PRIMITIVES_DIR.rglob("*.yaml")):
        print("no primitives found — nothing to check")
        return 0

    cache: dict = {}
    if CACHE_PATH.exists() and not args.refresh:
        try:
            cache = json.loads(CACHE_PATH.read_text())
        except json.JSONDecodeError:
            cache = {}

    cutoff = date.today() - timedelta(days=args.max_age)
    session = requests.Session()
    last_hit: dict[str, float] = {}

    checked = cached = 0
    buckets: dict[str, list[str]] = {
        "dead": [], "unsupported": [], "unreachable": [],
        "pdf": [], "needs_manual": [], "attested": [],
    }

    for path in sorted(PRIMITIVES_DIR.rglob("*.yaml")):
        rel = str(path.relative_to(ROOT))
        rec = corpus_yaml.load(path)
        if not isinstance(rec, dict):
            continue

        for where, cit, parent in iter_citations(rec):
            url = cit["url"]
            quote = parent.get("supports_quote")
            key = cache_key(url, quote)
            entry = cache.get(key)

            if entry and not args.refresh:
                try:
                    when = datetime.fromisoformat(entry["checked"]).date()
                except (KeyError, ValueError):
                    when = date.min
                if when >= cutoff:
                    cached += 1
                    _record(entry, rel, where, url, cit, buckets)
                    continue

            status, text, err = fetch(session, url, last_hit)
            checked += 1
            entry = {"checked": date.today().isoformat(), "status": status,
                     "error": err, "quote_found": None,
                     "text_chars": len(text.strip())}

            if err == "PDF":
                entry["quote_found"] = "pdf-skipped"
            elif status is None:
                pass
            elif quote:
                # Distinguish "the page rendered and does not contain this quote"
                # (the citation is wrong — a real error) from "the page returned
                # no server-side text at all" (client-rendered; we learned nothing).
                # Conflating them either brands good citations as fabricated or
                # lets bad ones hide behind a rendering excuse.
                if len(norm(text)) < MIN_RENDERED_TEXT:
                    entry["quote_found"] = "no-rendered-text"
                else:
                    entry["quote_found"] = norm(quote) in norm(text)

            cache[key] = entry
            _record(entry, rel, where, url, cit, buckets)

    CACHE_PATH.parent.mkdir(parents=True, exist_ok=True)
    CACHE_PATH.write_text(json.dumps(cache, indent=2, sort_keys=True))

    print(f"citations: {checked} fetched, {cached} from cache")

    def show(key, header, label):
        if buckets[key]:
            print(f"\n{len(buckets[key])} {header}:")
            for m in buckets[key]:
                print(f"  {label} {m}")

    show("attested", "citation(s) machine-unverifiable but attested by a named human", "ATTEST")
    show("pdf", "PDF citation(s) — URL checked, quote NOT machine-verified", "PDF  ")
    show("needs_manual",
         "citation(s) on client-rendered pages with no attestation "
         "(add verification.tier: manual + verified_by + verified_on)", "ERROR")
    show("unreachable", "unreachable URL(s)",
         "WARN " if args.allow_network_failures else "ERROR")
    show("dead", "dead link(s) (non-2xx, unattested)", "ERROR")
    show("unsupported",
         "citation(s) whose page rendered and does NOT contain the quoted text "
         "(attestation does not excuse these)", "ERROR")

    failed = bool(buckets["dead"] or buckets["unsupported"] or buckets["needs_manual"]) or (
        bool(buckets["unreachable"]) and not args.allow_network_failures)
    if failed:
        print("\nFAIL — fix the sourcing before this ships")
        return 1
    print("\nOK — every citation resolves, and every quoted finding is either "
          "machine-verified or attested")
    return 0


def _attested(cit: dict) -> bool:
    """True if a human recorded that they read the page and confirmed the quote."""
    v = cit.get("verification") or {}
    return v.get("tier") == "manual" and bool(v.get("verified_by")) and bool(v.get("verified_on"))


def _record(entry, rel, where, url, cit, buckets):
    status = entry.get("status")
    msg = f"{rel}: {where}: {url}"
    found = entry.get("quote_found")

    if status is None:
        # A blocked or down origin is still fine if a human attested to the quote.
        (buckets["attested"] if _attested(cit) else buckets["unreachable"]).append(
            msg if _attested(cit) else f"{msg} ({entry.get('error', 'unknown')})")
    elif not (200 <= status < 300):
        (buckets["attested"] if _attested(cit) else buckets["dead"]).append(
            msg if _attested(cit) else f"{msg} (HTTP {status})")
    elif found == "pdf-skipped":
        buckets["pdf"].append(msg)
    elif found == "no-rendered-text":
        (buckets["attested"] if _attested(cit) else buckets["needs_manual"]).append(msg)
    elif found is False:
        # The page rendered and does not say this. A human attestation does NOT
        # excuse it — that is the one case we must never wave through.
        buckets["unsupported"].append(msg)


if __name__ == "__main__":
    sys.exit(main())
