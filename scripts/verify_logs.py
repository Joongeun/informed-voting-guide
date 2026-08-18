#!/usr/bin/env python3
"""Independently verify every quote in the research search logs.

The research was produced by subagents. Their self-reports are not evidence —
this refetches every cited page and checks the quote is actually on it.

Falls back to a real headless browser for domains that refuse plain HTTP
clients but serve a browser (Cato, EPI, data.census.gov, the IGM host).
Anything still unreachable is reported as needing attestation, never silently
passed.

Usage: python3 scripts/verify_logs.py [--browser] [area ...]
"""

from __future__ import annotations

import hashlib
import json
import subprocess
import sys
import time
from pathlib import Path
from urllib.parse import urlparse

import requests

sys.path.insert(0, str(Path(__file__).resolve().parent))
import corpus_yaml  # noqa: E402
from check_citations import norm, strip_html, MIN_RENDERED_TEXT  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
LOGS = ROOT / "research" / "logs"
CACHE = ROOT / ".cache" / "logquotes.json"
SUMMARY = ROOT / ".cache" / "logquotes-summary.json"  # per-area verified counts, read by check_site_numbers.py
BROWSE = Path.home() / ".claude/skills/gstack/browse/dist/browse"
UA = "Mozilla/5.0 (compatible; VotingResearchAgent/0.1; citation-integrity-check)"


def pdf_text(data: bytes) -> str:
    """Extract text from a PDF so cited PDFs can be verified, not just skipped.

    Several of the strongest sources (CRS reports, PPIC fact sheets, working
    papers) are PDF-only. Reporting them 'unreachable' would quietly push the
    corpus toward whoever publishes in HTML.
    """
    try:
        from pypdf import PdfReader
    except ImportError:
        try:
            from PyPDF2 import PdfReader  # type: ignore
        except ImportError:
            return ""
    import io
    try:
        reader = PdfReader(io.BytesIO(data))
        return " ".join((pg.extract_text() or "") for pg in reader.pages[:60])
    except Exception:
        return ""


def fetch_http(url: str) -> tuple[int | None, str]:
    try:
        r = requests.get(url, timeout=25, allow_redirects=True, headers={"User-Agent": UA})
        ctype = r.headers.get("content-type", "").lower()
        if "pdf" in ctype or url.lower().endswith(".pdf"):
            return r.status_code, pdf_text(r.content)
        if "charset" not in ctype:
            r.encoding = r.apparent_encoding or "utf-8"
        return r.status_code, strip_html(r.text)
    except requests.RequestException:
        return None, ""


def fetch_browser(url: str) -> str:
    """Real browser for sites that refuse plain HTTP clients. Human pace."""
    if not BROWSE.exists():
        return ""
    try:
        subprocess.run([str(BROWSE), "goto", url], capture_output=True, timeout=60)
        time.sleep(1.5)
        out = subprocess.run(
            [str(BROWSE), "js", "document.body.innerText"],
            capture_output=True, text=True, timeout=45)
        return out.stdout
    except (subprocess.SubprocessError, OSError):
        return ""


def main() -> int:
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    use_browser = "--browser" in sys.argv

    files = sorted(LOGS.glob("*.yaml"))
    if args:
        files = [f for f in files if f.stem in args]
    if not files:
        print("no logs to verify")
        return 0

    cache = {}
    if CACHE.exists():
        try:
            cache = json.loads(CACHE.read_text())
        except json.JSONDecodeError:
            cache = {}

    totals = {"ok": 0, "bad": 0, "unreachable": 0, "noquote": 0, "browser": 0}
    summary: dict = {}
    bad: list[str] = []
    unreachable: list[str] = []

    for f in files:
        log = corpus_yaml.load(f)
        rows = [e for e in (log.get("examined") or [])
                if e.get("disposition") == "cited"]
        area = log.get("area", f.stem)
        per = {"ok": 0, "bad": 0, "unreachable": 0, "noquote": 0}

        for e in rows:
            url, quote = e.get("url", ""), e.get("supports_quote")
            if not quote:
                per["noquote"] += 1; totals["noquote"] += 1
                continue
            # hashlib, not hash(): Python salts hash() per process, which made every
            # run a cache miss and refetched the whole corpus.
            key = f"{url}||{hashlib.sha1(quote.encode()).hexdigest()[:16]}"
            if key in cache:
                verdict = cache[key]
            else:
                status, text = fetch_http(url)
                verdict = None
                if status and 200 <= status < 300 and len(norm(text)) >= MIN_RENDERED_TEXT:
                    verdict = "ok" if norm(quote) in norm(text) else "bad"
                elif use_browser:
                    btext = fetch_browser(url)
                    if len(norm(btext)) >= MIN_RENDERED_TEXT:
                        verdict = "ok-browser" if norm(quote) in norm(btext) else "bad"
                        totals["browser"] += 1
                if verdict is None:
                    verdict = "unreachable"
                else:
                    cache[key] = verdict  # never cache "unreachable": it is transient, and caching it would hide a recovery
                time.sleep(0.4)

            if verdict.startswith("ok"):
                per["ok"] += 1; totals["ok"] += 1
            elif verdict == "bad":
                per["bad"] += 1; totals["bad"] += 1
                bad.append(f"{area}: {e.get('source','?')} — quote not found on {url}")
            else:
                per["unreachable"] += 1; totals["unreachable"] += 1
                unreachable.append(f"{area}: {e.get('source','?')} — {url}")

        summary[area] = dict(per, cited=len(rows))
        print(f"  {area:<14} cited={len(rows):>3}  verified={per['ok']:>3}  "
              f"MISMATCH={per['bad']:>2}  unreachable={per['unreachable']:>2}  "
              f"no-quote={per['noquote']:>2}")

    CACHE.parent.mkdir(parents=True, exist_ok=True)
    CACHE.write_text(json.dumps(cache, indent=2, sort_keys=True))
    if not args:  # only a full run is a trustworthy summary
        SUMMARY.write_text(json.dumps({"areas": summary, "totals": totals}, indent=2, sort_keys=True))

    print(f"\ntotal: {totals['ok']} verified, {totals['bad']} MISMATCHED, "
          f"{totals['unreachable']} unreachable, {totals['noquote']} without a quote")
    if totals["browser"]:
        print(f"       ({totals['browser']} needed a real browser)")

    if bad:
        print(f"\n{len(bad)} quote(s) NOT found on the cited page — these are fabrications "
              f"or transcription errors and must be fixed or dropped:")
        for b in bad:
            print(f"  MISMATCH {b}")
    if unreachable:
        print(f"\n{len(unreachable)} unreachable (needs a named human attestation "
              f"or a different source):")
        for u in unreachable[:15]:
            print(f"  UNREACH  {u}")
        if len(unreachable) > 15:
            print(f"  ... and {len(unreachable) - 15} more")

    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
