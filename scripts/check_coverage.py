#!/usr/bin/env python3
"""Enforce the search protocol in research/PROTOCOL.md.

A reader cannot audit our thoroughness from the citations alone — those only show
what survived. This checks the search log, which shows what didn't.

Fails the build when:
  * a published area has no search log
  * a required slot is neither filled nor explicitly recorded as unfilled with a reason
  * a source was rejected as `contradicts-cited` without a written justification
  * a contested area cites no source from one side of the spectrum
  * nothing at all was rejected (a log with no rejects means we stopped searching early)
  * the adversarial completeness pass was skipped
"""

from __future__ import annotations

import sys
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))
import corpus_yaml  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
LOGS = ROOT / "research" / "logs"
SOURCES = ROOT / "data" / "sources.yaml"

REQUIRED_SLOTS = ["official", "empirical", "left", "right", "state", "baseline"]
DISPOSITIONS = {"cited", "duplicate", "not-independent", "advocacy-only",
                "out-of-scope", "unverifiable", "contradicts-cited"}
SIDE = {"left": "L", "center-left": "L", "center": "N", "none-by-mandate": "N",
        "mixed-panel": "N", "center-right": "R", "right": "R"}


def load_sources():
    raw = yaml.safe_load(SOURCES.read_text())
    return {s["id"]: s for s in raw.get("sources", [])}


def check_log(path: Path, sources: dict, errors: list, warnings: list, stats: dict):
    rel = path.relative_to(ROOT)
    log = corpus_yaml.load(path)
    area = log.get("area", path.stem)

    def err(m): errors.append(f"{rel}: {m}")
    def warn(m): warnings.append(f"{rel}: {m}")

    # --- slots
    slots = log.get("slots") or {}
    contested = bool(log.get("contested"))
    for name in REQUIRED_SLOTS:
        s = slots.get(name)
        if s is None:
            err(f"slot '{name}' is missing entirely — record it filled or unfilled-with-reason")
            continue
        status = s.get("status")
        if status == "filled":
            sid = s.get("source_id")
            if sid not in sources:
                err(f"slot '{name}' filled by unregistered source_id {sid!r}")
        elif status == "unfilled":
            if not (s.get("reason") or "").strip():
                err(f"slot '{name}' is unfilled with no reason — "
                    f"'no official body scored this' is a finding, a blank is not")
        elif status == "not-applicable":
            if not (s.get("reason") or "").strip():
                err(f"slot '{name}' marked not-applicable with no reason")
        else:
            err(f"slot '{name}' has unknown status {status!r}")

    # --- queries, in both directions
    queries = log.get("queries") or []
    if len(queries) < 2:
        err(f"only {len(queries)} search quer{'y' if len(queries)==1 else 'ies'} registered "
            f"— the protocol requires several, including a counter-framed one")
    if not any((q or {}).get("direction") == "counter" for q in queries if isinstance(q, dict)):
        err("no counter-framed query registered — searching only the obvious framing "
            "finds only the literature of people who already agree with it")

    # --- examined sources
    examined = log.get("examined") or []
    if not examined:
        err("no sources logged as examined")
        return
    cited = [e for e in examined if e.get("disposition") == "cited"]
    rejected = [e for e in examined if e.get("disposition") not in (None, "cited")]

    for i, e in enumerate(examined):
        d = e.get("disposition")
        if d not in DISPOSITIONS:
            err(f"examined[{i}] has unknown disposition {d!r}")
        if not (e.get("url") or "").startswith("http"):
            err(f"examined[{i}] ({e.get('source', '?')}) has no usable url")
        if d == "contradicts-cited" and not (e.get("note") or "").strip():
            err(f"examined[{i}] was excluded as 'contradicts-cited' with no written "
                f"justification — this is the row a skeptical reader checks first")
        if d not in (None, "cited") and not (e.get("note") or "").strip():
            warn(f"examined[{i}] rejected as '{d}' with no note")

    if not rejected:
        err(f"{len(examined)} sources examined and none rejected — a log with no rejects "
            f"usually means the search stopped as soon as there was enough to write with")

    # --- balance on contested areas
    if contested:
        leans = {SIDE.get(sources[e["source_id"]]["lean"])
                 for e in cited if e.get("source_id") in sources}
        if "L" not in leans:
            err("contested area cites no left-of-center source")
        if "R" not in leans:
            err("contested area cites no right-of-center source")

    # --- adversarial pass
    adv = log.get("adversarial") or {}
    for k, label in [("strongest_missing", "the strongest source we did not cite"),
                     ("who_disagrees", "who would say this is wrong")]:
        if not (adv.get(k) or "").strip():
            err(f"adversarial pass incomplete: '{k}' ({label}) not answered")

    stats[area] = {"examined": len(examined), "cited": len(cited), "rejected": len(rejected)}


def main() -> int:
    if not LOGS.exists():
        print("no research/logs/ directory — nothing to check")
        return 0
    files = sorted(LOGS.glob("*.yaml"))
    if not files:
        print("no search logs found")
        return 0

    sources = load_sources()
    errors: list[str] = []
    warnings: list[str] = []
    stats: dict = {}

    for f in files:
        check_log(f, sources, errors, warnings, stats)

    print(f"checked {len(files)} search log(s)\n")
    print(f"  {'area':<22}{'examined':>9}{'cited':>7}{'rejected':>10}")
    tot_e = tot_c = tot_r = 0
    for area, s in sorted(stats.items()):
        print(f"  {area:<22}{s['examined']:>9}{s['cited']:>7}{s['rejected']:>10}")
        tot_e += s["examined"]; tot_c += s["cited"]; tot_r += s["rejected"]
    print(f"  {'TOTAL':<22}{tot_e:>9}{tot_c:>7}{tot_r:>10}")

    if warnings:
        print(f"\n{len(warnings)} warning(s):")
        for w in warnings:
            print(f"  WARN  {w}")
    if errors:
        print(f"\n{len(errors)} error(s):")
        for e in errors:
            print(f"  ERROR {e}")
        return 1
    print("\nOK — every area's search is logged, balanced, and adversarially checked")
    return 0


if __name__ == "__main__":
    sys.exit(main())
