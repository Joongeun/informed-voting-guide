#!/usr/bin/env python3
"""Negative tests: prove every gate actually fires.

A verification suite that only ever passes is worse than none — it manufactures
confidence. Each case here feeds the validator a corpus that is wrong in exactly
one way and asserts the specific error appears.

This is also the regression corpus. Every sourcing bug found in the wild becomes
a case here BEFORE it gets fixed.

Run: python3 tests/test_gates.py
"""

from __future__ import annotations

import copy
import subprocess
import sys
import tempfile
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
GOOD = ROOT / "primitives" / "housing" / "rent-stabilization-cap.yaml"
sys.path.insert(0, str(ROOT / "scripts"))
import corpus_yaml  # noqa: E402
from check_citations import norm  # noqa: E402


def run_validator(record: dict) -> tuple[int, str]:
    """Write `record` as the only primitive in a temp corpus and validate it."""
    with tempfile.TemporaryDirectory() as td:
        area_dir = Path(td) / record.get("area", "housing")
        area_dir.mkdir(parents=True)
        (area_dir / f"{record.get('id', 'x')}.yaml").write_text(
            yaml.safe_dump(record, sort_keys=False, allow_unicode=True))
        proc = subprocess.run(
            [sys.executable, str(ROOT / "scripts" / "validate_primitives.py"), td],
            capture_output=True, text=True)
    return proc.returncode, proc.stdout + proc.stderr


CASES: list[tuple[str, callable, str]] = []


def case(name: str, expect: str):
    def deco(fn):
        CASES.append((name, fn, expect))
        return fn
    return deco


# ---------------------------------------------------------------- referential gates
@case("unregistered source is rejected", "unregistered source_id")
def _(r):
    r["evidence"][0]["source_id"] = "totally-made-up-institute"
    return r


@case("unregistered citation domain is rejected", "not a registered source domain")
def _(r):
    r["evidence"][0]["citation"]["url"] = "https://some-blog.example.com/post"
    return r


@case("excluded domain cannot be cited as evidence", "excluded-as-evidence")
def _(r):
    r["evidence"][0]["citation"]["url"] = "https://en.wikipedia.org/wiki/Rent_control"
    return r


# ---------------------------------------------------------------- balance gates
@case("contested primitive sourced only from the left is rejected",
      "sourced entirely from left-of-center")
def _(r):
    # urban (center-left) + tpc (center-left); drop the neutral and right sources
    left = copy.deepcopy(r["evidence"][2])
    other = copy.deepcopy(left)
    other["source_id"] = "tpc"
    other["citation"] = {"url": "https://www.taxpolicycenter.org/", "title": "Tax Policy Center",
                         "published": "2024"}
    other.pop("supports_quote", None)
    r["evidence"] = [left, other]
    r["assessment"]["disagreement"] = [{
        "question": "q", "nature": "empirical",
        "positions": [{"source_id": "urban", "position": "a"},
                      {"source_id": "tpc", "position": "b"}]}]
    return r


@case("contested primitive sourced only from the right is rejected",
      "sourced entirely from right-of-center")
def _(r):
    right = copy.deepcopy(r["evidence"][3])
    other = copy.deepcopy(right)
    other["source_id"] = "aei"
    other["citation"] = {"url": "https://www.aei.org/", "title": "American Enterprise Institute",
                         "published": "2024"}
    other.pop("supports_quote", None)
    r["evidence"] = [right, other]
    r["assessment"]["disagreement"] = [{
        "question": "q", "nature": "empirical",
        "positions": [{"source_id": "manhattan", "position": "a"},
                      {"source_id": "aei", "position": "b"}]}]
    return r


@case("contested primitive with no stated disagreement is rejected",
      "contested is true but assessment.disagreement is empty")
def _(r):
    r["assessment"]["disagreement"] = []
    return r


# Rejected by the schema's minItems before the editorial check reaches it.
# Either path is a correct rejection; assert on the field, not the wording.
@case("a 'disagreement' quoting one source is rejected", "positions")
def _(r):
    r["assessment"]["disagreement"][0]["positions"] = [
        {"source_id": "urban", "position": "only one voice here"}]
    return r


# ---------------------------------------------------------------- sourcing-depth gates
@case("single-source primitive is rejected", "fewer than 2 distinct sources")
def _(r):
    r["evidence"] = [r["evidence"][0], copy.deepcopy(r["evidence"][0])]
    return r


@case("unsourced assertion is rejected", "citation")
def _(r):
    del r["evidence"][0]["citation"]
    return r


@case("citation without a url is rejected", "url")
def _(r):
    del r["evidence"][0]["citation"]["url"]
    return r


@case("http (non-https) citation is rejected", "^https://")
def _(r):
    r["evidence"][0]["citation"]["url"] = "http://www.nber.org/papers/w24181"
    return r


# ---------------------------------------------------------------- coherence gates
@case("authority that is unilateral yet has prerequisites is rejected",
      "contradict each other")
def _(r):
    r["authority"]["unilateral"] = True
    return r


@case("unknown policy area is rejected", "area")
def _(r):
    r["area"] = "vibes"
    return r


def main() -> int:
    base = corpus_yaml.load(GOOD)

    # sanity: the real record must pass, or every negative test is meaningless
    rc, out = run_validator(copy.deepcopy(base))
    if rc != 0:
        print("FAIL  baseline: the real primitive does not validate\n" + out)
        return 1
    print("pass  baseline: the real primitive validates clean")

    failures = 0
    for name, mutate, expect in CASES:
        rc, out = run_validator(mutate(copy.deepcopy(base)))
        if rc == 0:
            print(f"FAIL  {name}\n      gate did not fire — validator returned 0")
            failures += 1
        elif expect.lower() not in out.lower():
            print(f"FAIL  {name}\n      fired, but not for the expected reason "
                  f"(wanted {expect!r})\n{out}")
            failures += 1
        else:
            print(f"pass  {name}")

    # ---- quote-normalization regressions (the false-positive class)
    quote_cases = [
        ("tag-stripping space before comma",
         "San Francisco , have had", "San Francisco, have had", True),
        ("curly apostrophe vs straight",
         "the state’s policy", "the state's policy", True),
        ("non-breaking space", "15% citywide", "15% citywide", True),
        ("genuinely different text must NOT match",
         "supply rose by 15%", "supply fell by 15%", False),
        ("negation flip must NOT match",
         "rent control does reduce supply", "rent control does not reduce supply", False),
    ]
    for name, page, quote, should_match in quote_cases:
        got = norm(quote) in norm(page)
        if got == should_match:
            print(f"pass  quote-norm: {name}")
        else:
            print(f"FAIL  quote-norm: {name} — expected match={should_match}, got {got}")
            failures += 1

    print(f"\n{len(CASES) + len(quote_cases) + 1} checks, {failures} failure(s)")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
