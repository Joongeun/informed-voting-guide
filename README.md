# Voting Research Agent

Existing voter guides tell you **what candidates claim**. Almost none tell you **whether the
claim holds up** — and the ones that could refuse on principle ("we do not edit, summarize, or
add commentary"). Meanwhile the expert analysis exists, siloed at CBO, Penn Wharton, the IGM
panel, KFF and a dozen think tanks, where no first-time voter will ever find it.

This project closes that gap by aggregating expert analysis that already exists, and joining it
to the specific claims on your ballot.

## The core idea: analyze policies, not candidates

A thousand candidates propose maybe two hundred distinct **policy primitives** — canonical,
reusable policy instruments like "statewide cap on annual rent increases."

Expensive research happens **once per primitive**. Adding a candidate is then a cheap
classification job: map their claims onto primitives already researched. Cost per new race stays
flat while coverage compounds.

## What's in the box

```
data/sources.yaml        Hand-registered sources with editorial lean labels + written basis.
                         The model may NEVER add a source. Most consequential file here.
data/fetchability.json   Measured: which sources a machine can actually verify (probe output).
schema/primitive.*.json  The record format. Nothing ships without a resolving citation.
primitives/<area>/*.yaml The corpus — the compounding asset.
scripts/verify.sh        The one command.
tests/test_gates.py      Negative tests proving every rule rejects what it should.
PHASE0-FINDINGS.md       What the first end-to-end build actually proved.
```

## Design commitments

**Never a verdict.** `assessment.disagreement` forces each dispute to declare its nature —
`empirical`, `modeling-assumption`, `values`, or `legal`. Tagging something `values` is the site
saying out loud: *no amount of expertise settles this, it's yours to decide.*

**The authority flag.** Most campaign claims fail on "can this office even do that?" long before
they fail on economics. It's a lookup, not a judgment, and no voter guide surfaces it.

**Balance is enforced, not promised.** A contested primitive sourced entirely from one side of
the spectrum fails the build. This is a hard error because
[Phase 0 measured](PHASE0-FINDINGS.md#2-the-finding-that-changes-the-architecture-️) that the
infrastructure itself pushes left: half of right-of-center sources are bot-blocked versus a sixth
of left-of-center ones. Sources that are hard to fetch get **attested by a named human, not
dropped** — dropping them *is* the bias.

**Auditability is the neutrality claim.** The corpus is plain YAML in git. Anyone can diff exactly
what changed, when, and who signed off. We don't ask to be trusted; we make the work inspectable.

## Verify

```bash
./scripts/verify.sh              # gates + corpus rules + live citation check
./scripts/verify.sh --offline    # skip network (do NOT report work verified from this)
./scripts/verify.sh --refresh    # re-fetch every citation, ignore cache
python3 scripts/probe_sources.py # re-measure source fetchability
```

Every gate has a test that proves it rejects what it should. A suite that only ever passes
manufactures confidence rather than earning it.

## Status

Phase 0 complete — thesis validated end to end on one primitive, 19/19 gates proven, 7/7 citations
verified. See [PHASE0-FINDINGS.md](PHASE0-FINDINGS.md). Phase 1 (corpus tooling + API ingest) is next;
claim→primitive mapping and its eval are unbuilt, and `verify.sh` says so rather than passing silently.

## Setup

```bash
pip install pyyaml jsonschema requests
```

Phase 1 will additionally need free API keys for `api.data.gov` (Congress, govinfo, OpenFEC),
FRED, and Open States — the official sources block HTML scraping but serve their APIs freely.
