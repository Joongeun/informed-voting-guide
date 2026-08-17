#!/usr/bin/env python3
"""Probe every registered source domain for automated fetchability.

Phase 0 discovered the thing that shapes this whole pipeline: the most
authoritative sources (CBO, GAO, CRS, congress.gov, Cato) sit behind bot
protection and return 403 to any non-browser client, while the *least*
authoritative are wide open. Citation verification therefore cannot assume
"fetch the URL and grep for the quote."

This script measures that instead of guessing, and writes data/fetchability.json
so the verification strategy per source is a recorded fact we can re-check when
a site changes its posture.

Tiers:
  auto   — HTML fetches; quotes can be verified automatically
  api    — HTML blocked, but a machine-readable endpoint exists (see verify_via)
  manual — blocked with no known endpoint; requires recorded human verification
"""

from __future__ import annotations

import json
import re
import sys
import time
from datetime import date
from pathlib import Path

import requests
import yaml

ROOT = Path(__file__).resolve().parent.parent
SOURCES_PATH = ROOT / "data" / "sources.yaml"
OUT_PATH = ROOT / "data" / "fetchability.json"

UA = "Mozilla/5.0 (compatible; VotingResearchAgent/0.1; citation-integrity-check)"
TIMEOUT = 20

# Machine-readable fallbacks for sources whose HTML is bot-blocked.
# Verified reachable 2026-08-17; DEMO_KEY works for api.data.gov endpoints at
# low volume — register a real key before any production run.
API_FALLBACKS = {
    "cbo.gov": {
        "endpoint": "https://www.cbo.gov/publications/all/rss.xml",
        "kind": "rss",
        "note": "Feed lists titles/links/descriptions. Individual /publication/<id> pages still 403 — deep quotes need manual verification.",
    },
    "gao.gov": {
        "endpoint": "https://www.gao.gov/rss/reports.xml",
        "kind": "rss",
        "note": "Report feed reachable; report bodies are PDFs.",
    },
    "crsreports.congress.gov": {
        "endpoint": "https://api.govinfo.gov/collections?api_key=DEMO_KEY",
        "kind": "api",
        "note": "CRS reports mirrored in govinfo; requires an api.data.gov key.",
    },
    "congress.gov": {
        "endpoint": "https://api.congress.gov/v3/bill?api_key=DEMO_KEY&format=json",
        "kind": "api",
        "note": "Official Congress.gov API; requires an api.data.gov key.",
    },
    "census.gov": {
        "endpoint": "https://api.census.gov/data/2023/acs/acs1?get=NAME&for=state:*",
        "kind": "api",
        "note": "ACS API returns the underlying figures directly — prefer it over press releases for baselines.",
    },
    "fred.stlouisfed.org": {
        "endpoint": "https://api.stlouisfed.org/fred/releases?file_type=json",
        "kind": "api",
        "note": "Requires a free FRED API key.",
    },
    "fec.gov": {
        "endpoint": "https://api.open.fec.gov/v1/candidates/?api_key=DEMO_KEY&per_page=1",
        "kind": "api",
        "note": "OpenFEC; requires an api.data.gov key.",
    },
    "openstates.org": {
        "endpoint": "https://v3.openstates.org/jurisdictions",
        "kind": "api",
        "note": "Requires an Open States API key (403 without one).",
    },
}


MIN_TEXT = 400  # chars of extractable prose below which a page is unusable


def _text_len(html: str) -> int:
    html = re.sub(r"(?is)<(script|style|noscript)[^>]*>.*?</\1>", " ", html)
    return len(re.sub(r"\s+", " ", re.sub(r"(?s)<[^>]+>", " ", html)).strip())


def probe(session: requests.Session, url: str) -> tuple[int | None, str, int]:
    """Return (status, error, extractable_text_length).

    Status alone is not enough. kentclarkcenter.org (the IGM expert panel — a
    tier-1 source) answers 200 with an empty body because it renders client-side,
    so a status-only probe marks it auto-verifiable and the citation checker then
    reports every quote on it as unsupported. Measure the text, not the code.
    """
    try:
        r = session.get(url, timeout=TIMEOUT, allow_redirects=True,
                        headers={"User-Agent": UA})
        return r.status_code, "", _text_len(r.text)
    except requests.RequestException as exc:
        return None, f"{type(exc).__name__}", 0


def main() -> int:
    raw = yaml.safe_load(SOURCES_PATH.read_text())
    session = requests.Session()
    results: dict[str, dict] = {}

    for src in raw.get("sources", []):
        for dom in src.get("domains", []):
            url = f"https://{dom}/"
            status, err, textlen = probe(session, url)
            fallback = API_FALLBACKS.get(dom)
            reachable = status is not None and 200 <= status < 300

            if reachable and textlen >= MIN_TEXT:
                tier, why = "auto", ""
            elif reachable:
                # Answers, but with no server-rendered prose to match a quote against.
                tier, why = "manual", f"client-rendered ({textlen} chars of text)"
            elif fallback:
                fstatus, _, _ = probe(session, fallback["endpoint"])
                ok = bool(fstatus and 200 <= fstatus < 300)
                tier, why = ("api", "") if ok else ("manual", "fallback endpoint unreachable")
                fallback = {**fallback, "probe_status": fstatus}
            else:
                tier, why = "manual", "bot-blocked, no known endpoint"

            results[dom] = {
                "source_id": src["id"],
                "html_status": status,
                "text_chars": textlen,
                "error": err,
                "tier": tier,
                "reason": why,
                "verify_via": fallback,
            }
            print(f"  {tier:<7} {str(status or err):<6} {textlen:>7}c  {dom}"
                  f"{'  — ' + why if why else ''}")
            time.sleep(0.4)

    payload = {
        "probed": date.today().isoformat(),
        "user_agent": UA,
        "domains": results,
        "summary": {
            t: sorted(d for d, v in results.items() if v["tier"] == t)
            for t in ("auto", "api", "manual")
        },
    }
    OUT_PATH.write_text(json.dumps(payload, indent=2, sort_keys=True))

    s = payload["summary"]
    print(f"\nauto:   {len(s['auto']):>2} domain(s) — quotes verify automatically")
    print(f"api:    {len(s['api']):>2} domain(s) — verify through a machine-readable endpoint")
    print(f"manual: {len(s['manual']):>2} domain(s) — need recorded human verification")
    if s["manual"]:
        print("\nManual-verification domains:")
        for d in s["manual"]:
            print(f"  {d}")
    print(f"\nwrote {OUT_PATH.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
