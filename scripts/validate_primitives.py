#!/usr/bin/env python3
"""Structural + editorial validation of the policy evidence corpus.

Runs offline. Enforces three classes of rule:

  1. SCHEMA      — every record matches schema/primitive.schema.json
  2. REFERENTIAL — every source_id and every citation domain is registered in
                   data/sources.yaml; the model cannot smuggle in a source
  3. EDITORIAL   — the balance rules that keep a contested primitive from being
                   argued entirely from one side of the spectrum

Exit 0 = clean. Exit 1 = at least one ERROR. Warnings never fail the build.
"""

from __future__ import annotations

import json
import sys
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlparse

import yaml
from jsonschema import Draft202012Validator

import corpus_yaml

ROOT = Path(__file__).resolve().parent.parent
SCHEMA_PATH = ROOT / "schema" / "primitive.schema.json"
SOURCES_PATH = ROOT / "data" / "sources.yaml"
PRIMITIVES_DIR = ROOT / "primitives"

# Which "side" each lean label counts as for the balance rule.
SIDE = {
    "left": "left-of-center",
    "center-left": "left-of-center",
    "center": "neutral",
    "none-by-mandate": "neutral",
    "mixed-panel": "neutral",
    "center-right": "right-of-center",
    "right": "right-of-center",
}

# Domains allowed in citations without being a registered *source* — these are
# raw data or primary legal text, not expert findings.
PRIMARY_DOCUMENT_DOMAINS = {
    "congress.gov",
    "api.congress.gov",
    "govinfo.gov",
    "federalregister.gov",
    "supremecourt.gov",
    "law.cornell.edu",
    "fec.gov",
    "openstates.org",
}


@dataclass
class Report:
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    def error(self, where: str, msg: str) -> None:
        self.errors.append(f"{where}: {msg}")

    def warn(self, where: str, msg: str) -> None:
        self.warnings.append(f"{where}: {msg}")


def domain_of(url: str) -> str:
    host = (urlparse(url).hostname or "").lower()
    return host[4:] if host.startswith("www.") else host


def load_sources() -> tuple[dict, dict, set]:
    """Return (sources_by_id, domain -> source_id, excluded_domains)."""
    raw = yaml.safe_load(SOURCES_PATH.read_text())
    by_id: dict[str, dict] = {}
    by_domain: dict[str, str] = {}
    for src in raw.get("sources", []):
        sid = src["id"]
        if sid in by_id:
            raise SystemExit(f"data/sources.yaml: duplicate source id {sid!r}")
        if src["lean"] not in SIDE:
            raise SystemExit(f"data/sources.yaml: {sid} has unknown lean {src['lean']!r}")
        by_id[sid] = src
        for dom in src.get("domains", []):
            by_domain[dom.lower()] = sid

    excluded: set[str] = set()
    for group in raw.get("excluded_as_evidence", []):
        excluded.update(d.lower() for d in group.get("domains", []))
    return by_id, by_domain, excluded


def iter_citations(node, path="") -> list[tuple[str, dict]]:
    """Walk a record and yield (json-path, citation-object) for every citation."""
    found = []
    if isinstance(node, dict):
        for key, val in node.items():
            here = f"{path}.{key}" if path else key
            if key == "citation" and isinstance(val, dict) and "url" in val:
                found.append((here, val))
            else:
                found.extend(iter_citations(val, here))
    elif isinstance(node, list):
        for i, item in enumerate(node):
            found.extend(iter_citations(item, f"{path}[{i}]"))
    return found


def check_referential(rec: dict, rel: str, sources: dict, by_domain: dict,
                      excluded: set, rep: Report) -> None:
    # every source_id resolves
    for i, ev in enumerate(rec.get("evidence", [])):
        sid = ev.get("source_id")
        if sid not in sources:
            rep.error(rel, f"evidence[{i}] cites unregistered source_id {sid!r} "
                           f"— add it to data/sources.yaml by hand, with a lean and a basis")

    for i, dis in enumerate(rec.get("assessment", {}).get("disagreement", [])):
        for j, pos in enumerate(dis.get("positions", [])):
            sid = pos.get("source_id")
            if sid not in sources:
                rep.error(rel, f"assessment.disagreement[{i}].positions[{j}] "
                               f"cites unregistered source_id {sid!r}")

    # every citation domain is either a registered source or a primary document
    for where, cit in iter_citations(rec):
        dom = domain_of(cit["url"])
        if not dom:
            rep.error(rel, f"{where}: unparseable url {cit['url']!r}")
            continue
        if dom in excluded or any(dom.endswith("." + e) for e in excluded):
            rep.error(rel, f"{where}: {dom} is on the excluded-as-evidence list "
                           f"— quotable as a claim, never citable as a finding")
        elif dom not in by_domain and dom not in PRIMARY_DOCUMENT_DOMAINS:
            rep.error(rel, f"{where}: {dom} is not a registered source domain")


def check_balance(rec: dict, rel: str, sources: dict, rep: Report) -> None:
    """The countermeasure to one-sided sourcing on contested questions."""
    assessment = rec.get("assessment", {})
    contested = assessment.get("contested")
    evidence = rec.get("evidence", [])

    leans = [sources[e["source_id"]]["lean"]
             for e in evidence if e.get("source_id") in sources]
    sides = {SIDE[l] for l in leans}
    partisan = {s for s in sides if s != "neutral"}

    if contested:
        if sides == {"left-of-center"} or sides == {"right-of-center"}:
            rep.error(rel, f"contested primitive is sourced entirely from "
                           f"{next(iter(sides))} — the balance rule requires an opposing-lean "
                           f"or mandate-neutral source")
        elif len(partisan) == 1 and "neutral" in sides:
            rep.warn(rel, f"contested primitive has partisan evidence only from "
                          f"{next(iter(partisan))}, balanced solely by neutral sources — "
                          f"prefer adding an opposing-lean source")
        elif not sides:
            rep.error(rel, "contested primitive has no resolvable evidence sources")

        if not assessment.get("disagreement"):
            rep.error(rel, "contested is true but assessment.disagreement is empty — "
                           "say what the disagreement actually is")
    else:
        if len(partisan) == 2:
            rep.warn(rel, "primitive is marked uncontested but cites sources from both "
                          "sides — confirm they actually agree")

    # tier-3 (viewpoint) sources may not stand alone
    tier3 = [e["source_id"] for e in evidence
             if e.get("source_id") in sources and sources[e["source_id"]].get("tier") == 3]
    if tier3:
        t3_sides = {SIDE[sources[s]["lean"]] for s in tier3}
        others = {SIDE[sources[e["source_id"]]["lean"]] for e in evidence
                  if e.get("source_id") in sources and sources[e["source_id"]].get("tier") != 3}
        if not others and len(t3_sides) < 2:
            rep.error(rel, f"tier-3 viewpoint source(s) {sorted(set(tier3))} are the only "
                           f"evidence — tier 3 must appear alongside an opposing-lean or "
                           f"higher-tier source")


def check_editorial(rec: dict, rel: str, rep: Report) -> None:
    ev = rec.get("evidence", [])
    if len({e.get("source_id") for e in ev}) < 2:
        rep.error(rel, "evidence draws on fewer than 2 distinct sources — "
                       "one source is a quotation, not evidence")

    for i, e in enumerate(ev):
        if not e.get("supports_quote"):
            rep.warn(rel, f"evidence[{i}] has no supports_quote — "
                          f"check_citations.py cannot verify the finding without it")

    assessment = rec.get("assessment", {})
    strength = assessment.get("evidence_strength")
    if strength is None:
        rep.warn(rel, "assessment.evidence_strength is unset — 'absent' is a valid, honest answer")
    if strength == "absent" and not assessment.get("contested"):
        rep.warn(rel, "evidence_strength is 'absent' but contested is false — "
                      "no evidence usually means the question is open, not settled")

    for i, d in enumerate(assessment.get("disagreement", [])):
        srcs = {p.get("source_id") for p in d.get("positions", [])}
        if len(srcs) < 2:
            rep.error(rel, f"assessment.disagreement[{i}] quotes fewer than 2 distinct "
                           f"sources — that is a position, not a disagreement")

    auth = rec.get("authority", {})
    if auth.get("unilateral") is True and auth.get("requires"):
        rep.error(rel, "authority.unilateral is true but authority.requires is non-empty — "
                       "these contradict each other")


def main(primitives_dir: Path | None = None) -> int:
    global PRIMITIVES_DIR
    if primitives_dir is not None:
        PRIMITIVES_DIR = Path(primitives_dir)
    schema = json.loads(SCHEMA_PATH.read_text())
    Draft202012Validator.check_schema(schema)
    validator = Draft202012Validator(schema)
    sources, by_domain, excluded = load_sources()

    files = sorted(PRIMITIVES_DIR.rglob("*.yaml")) if PRIMITIVES_DIR.exists() else []
    if not files:
        print("no primitives found under primitives/ — nothing to validate")
        return 0

    rep = Report()
    seen_ids: dict[str, str] = {}
    all_ids: set[str] = set()
    by_area: dict[str, int] = defaultdict(int)

    records: list[tuple[str, dict]] = []
    for path in files:
        try:
            rel = str(path.relative_to(ROOT))
        except ValueError:
            rel = str(path)  # temp-dir corpora, used by tests/test_gates.py
        try:
            rec = corpus_yaml.load(path)
        except yaml.YAMLError as exc:
            rep.error(rel, f"unparseable YAML: {exc}")
            continue
        if not isinstance(rec, dict):
            rep.error(rel, "top level is not a mapping")
            continue
        records.append((rel, rec))

        errs = sorted(validator.iter_errors(rec), key=lambda e: list(e.path))
        for err in errs:
            loc = ".".join(str(p) for p in err.path) or "<root>"
            rep.error(rel, f"schema: {loc}: {err.message}")
        if errs:
            continue

        pid = rec["id"]
        if pid in seen_ids:
            rep.error(rel, f"duplicate primitive id {pid!r} (also in {seen_ids[pid]})")
        seen_ids[pid] = rel
        all_ids.add(pid)
        by_area[rec["area"]] += 1

        expected_dir = PRIMITIVES_DIR / rec["area"]
        if path.parent != expected_dir:
            rep.warn(rel, f"area is {rec['area']!r} but file sits in {path.parent.name}/")
        if path.stem != pid:
            rep.warn(rel, f"filename {path.stem!r} does not match id {pid!r}")

        check_referential(rec, rel, sources, by_domain, excluded, rep)
        check_balance(rec, rel, sources, rep)
        check_editorial(rec, rel, rep)

    for rel, rec in records:
        for ref in rec.get("related", []) or []:
            if ref not in all_ids:
                rep.warn(rel, f"related references unknown primitive id {ref!r}")

    print(f"validated {len(records)} primitive(s) across {len(by_area)} area(s)")
    for area, n in sorted(by_area.items()):
        print(f"  {area:<16} {n}")

    if rep.warnings:
        print(f"\n{len(rep.warnings)} warning(s):")
        for w in rep.warnings:
            print(f"  WARN  {w}")
    if rep.errors:
        print(f"\n{len(rep.errors)} error(s):")
        for e in rep.errors:
            print(f"  ERROR {e}")
        return 1

    print("\nOK — schema, referential, and balance rules all pass")
    return 0


if __name__ == "__main__":
    sys.exit(main(Path(sys.argv[1]) if len(sys.argv) > 1 else None))
