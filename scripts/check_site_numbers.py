#!/usr/bin/env python3
"""Check that every audit number printed on the site is the number in the logs.

The site says "16 sources examined · 6 cited · 10 rejected" per area, and one
verified-quote total. Those used to be typed by hand. A hand-typed number that
drifts from the log is a small lie with a citation next to it, so this compares
each one against research/logs/*.yaml and the last full verify_logs.py run.

Run: python3 scripts/check_site_numbers.py
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import corpus_yaml  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
SITE = ROOT / "site" / "index.html"
LOGS = ROOT / "research" / "logs"
SUMMARY = ROOT / ".cache" / "logquotes-summary.json"


def site_numbers(html: str) -> tuple[dict, int | None]:
    per: dict[str, dict] = {}
    # each area object starts with {id:"xxx", ... and carries one audit:{...} or audit:null
    for m in re.finditer(r'\{id:"([a-z]+)",name:', html):
        aid = m.group(1)
        seg = html[m.end(): m.end() + 60000]
        nxt = re.search(r'\{id:"[a-z]+",name:', seg)
        if nxt:
            seg = seg[: nxt.start()]
        am = re.search(r'audit:\{examined:(\d+),cited:(\d+),rejected:(\d+)\}', seg)
        if am:
            per[aid] = {"examined": int(am[1]), "cited": int(am[2]), "rejected": int(am[3])}
        elif "audit:null" in seg:
            per[aid] = None
    vm = re.search(r'var VERIFIED=(\d+);', html)
    return per, (int(vm[1]) if vm else None)


def log_numbers() -> dict:
    out = {}
    for f in sorted(LOGS.glob("*.yaml")):
        log = corpus_yaml.load(f)
        ex = log.get("examined") or []
        cited = sum(1 for e in ex if e.get("disposition") == "cited")
        out[log.get("area", f.stem)] = {"examined": len(ex), "cited": cited, "rejected": len(ex) - cited}
    return out


def main() -> int:
    html = SITE.read_text()
    site, verified = site_numbers(html)
    logs = log_numbers()
    errors = []

    for area, nums in site.items():
        if nums is None:
            if area in logs:
                errors.append(f"{area}: site says audit:null but research/logs/{area}.yaml exists")
            continue
        if area not in logs:
            errors.append(f"{area}: site prints audit numbers but there is no research/logs/{area}.yaml")
            continue
        if nums != logs[area]:
            errors.append(f"{area}: site {nums} != log {logs[area]}")
    for area in logs:
        if area not in site:
            errors.append(f"{area}: has a research log but the site has no area with that id")

    if verified is None:
        errors.append("site has no `var VERIFIED=` count")
    elif SUMMARY.exists():
        ok = json.loads(SUMMARY.read_text())["totals"]["ok"]
        if verified != ok:
            errors.append(f"site says {verified} quotes verified; last full verify_logs.py run says {ok}")
    else:
        print("  (no .cache/logquotes-summary.json — run verify_logs.py fully to check VERIFIED)")

    print(f"checked {len(site)} site areas against {len(logs)} logs; VERIFIED={verified}")
    if errors:
        for e in errors:
            print(f"  ERROR {e}")
        return 1
    print("OK — every number on the site is the number in the logs")
    return 0


if __name__ == "__main__":
    sys.exit(main())
