# Phase 0 Findings

**Date:** 2026-08-17
**Question the phase existed to answer:** does credible expert analysis actually exist for the
claims real candidates make, or only for presidential-scale platforms — and can a machine verify
that we quoted it correctly?

**Verdict: the thesis holds, but with one finding that changes the architecture.**

---

## 1. The expert layer exists and is joinable ✅

Built `primitives/housing/rent-stabilization-cap.yaml` end to end. For a single, ordinary
state-level policy the corpus assembled, with real verified citations:

| Slot | Source | Lean | What it gave us |
|---|---|---|---|
| Neutral anchor | IGM Economic Experts Panel | mixed-panel | ~41 economists disagree vs 1 agree |
| Best identification | Diamond/McQuade/Qian (NBER→AER) | center | 15% supply cut, 5.1% citywide rent rise, 20% tenant retention |
| Left-of-center | Urban Institute | center-left | Supply objection weaker than claimed; tenant benefits documented |
| Right-of-center | Manhattan Institute | right | Wealth transfer to incumbents; NYC uncontrolled rents 22–25% higher |
| Baseline | Census Bureau | none-by-mandate | 49.7% of renters cost-burdened (21M of 42.5M) |

All five machine-verified: every URL resolves and every quoted finding was found on the cited page.

**The schema's central bet paid off.** Rent control is a hard case — near-unanimous economist
disapproval sitting on top of a genuine values dispute. The record holds both without flattening
either, because `assessment.disagreement` forces each dispute to declare whether it is
`empirical`, `modeling-assumption`, `values`, or `legal`. The San Francisco supply effect is
tagged `empirical`; "is the transfer from future renters to current tenants worth making" is
tagged `values` — and that is the row a voter must actually decide for themselves. No expert
resolves it, and the card says so out loud.

## 2. The finding that changes the architecture ⚠️

**The most authoritative sources are the least machine-accessible, and the blocking is not
politically neutral.**

Measured across all 31 registered domains (`scripts/probe_sources.py` → `data/fetchability.json`):

```
side       auto   api   manual
left-of-center  5     0      1     blocked: cbpp
neutral        11     3      3     blocked: bls, jct, data.census
right-of-center 3     0      3     blocked: cato, heritage, mercatus
```

CBO, GAO, CRS, congress.gov, JCT and BLS return **403 to every client regardless of user-agent**.
So do Cato, Heritage, Mercatus and CBPP.

**Half of right-of-center sources are bot-blocked, versus one-sixth of left-of-center ones.**

> **CORRECTION, 2026-08-17 — this number was overstated twice and is now measured properly.**
>
> It was first computed over only 12 partisan sources, then repeated after the roster grew
> without being recomputed. Two things have since changed it:
>
> 1. **The roster doubled** (31 → 45 sources), which alone moved it to 43% vs 22%.
> 2. **A real browser reaches most of the "blocked" sites.** These domains refuse plain HTTP
>    clients but serve a normal browser at human pace, and their `robots.txt` permits it:
>    **Cato, EPI, data.census.gov, and the IGM panel host**. Only an active Cloudflare
>    challenge is a genuine wall — **JCT, BLS, CBPP and Mercatus** — and for the federal ones
>    an official API exists, so nothing needs circumventing.
>
> **Measured figure: 29% of right-of-center sources blocked, versus 17% of left-of-center.**
> The direction of the finding survives; the magnitude does not. It is roughly a 1.7×
> difference across a small sample, not the 3× originally claimed.
>
> The architectural conclusion is unchanged and, if anything, better supported: verification
> difficulty is not politically neutral, so the balance rule stays a hard build error and
> hard-to-fetch sources get attested rather than dropped. But the original number should not
> have been published at that confidence off that sample size — which is the same error the
> corpus rules exist to catch in *content*, committed in *analysis*.

This matters more than it looks. A pipeline that cites whatever it can automatically verify
would drift left — not from model judgment, but from pure infrastructure. That is an independent,
mechanical cousin of the [AEI finding](https://www.aei.org/research-products/report/ai-models-rate-right-think-tanks-lower-in-terms-of-morality-objectivity-and-quality-than-those-on-the-left/)
that LLMs rate right-leaning think tanks lower on quality. Two different mechanisms, same
direction of bias.

**Consequences, now built in:**
- Citations carry a `verification` block with tier `auto` / `api` / `manual`.
- `manual` requires a named human and a date. Hard-to-fetch sources get attested, **not dropped** —
  dropping them is the drift.
- Attestation rescues a blocked or unrendered page. It **never** excuses a page that rendered and
  does not contain the quote. That one case is always an error.
- The balance rule is an ERROR, not a warning, precisely because the infrastructure pushes one way.

**Good news:** the official scorekeepers are fully open *programmatically* — `api.congress.gov`,
`api.govinfo.gov`, `api.census.gov`, OpenFEC, Federal Register, FRED, plus CBO and GAO RSS all
return 200. The HTML front doors block; the APIs do not. Phase 1 ingest should target the APIs
and never scrape the front doors.

## 3. Bugs the verification layer caught — in itself

Every one of these would have shipped silently:

1. **YAML ate the dates.** `published: 2024-09-12` parsed to a `datetime.date` and `published: 2024`
   to an `int`, so citation dates were never the strings the schema required. Fixed at the loader
   (`scripts/corpus_yaml.py`) rather than by hand-quoting every date in every file.
2. **I invented an NCSL URL.** It 404'd. The checker caught it — which is the entire argument for
   the checker existing. Replaced with a real Urban Institute page and a verified quote.
3. **I nearly shipped a fabricated statistic.** The draft asserted "36 states preempt local rent
   control." Published tallies actually range 30–36 depending on how partial preemptions are
   counted, with no authoritative register. The corpus now states the *shape* of the constraint
   and defers the per-state number to a state-law table. **Plausible, widely-repeated, unsourceable
   numbers are the most dangerous content this project can produce**, because they survive review
   by sounding right.
4. **Tag-stripping created false accusations.** Removing `<em>` tags turned `San Francisco</em>,`
   into `San Francisco , have`, so a verbatim-correct quote failed to match. A checker that brands
   honest citations as fabricated is worse than no checker — everyone learns to ignore it. Fixed in
   `norm()`, with regression cases both ways (including a negation-flip case that must *not* match).
5. **Status codes lie.** `kentclarkcenter.org` answers 200 with an empty body on survey pages.
   Probing on status alone classified a tier-1 source as auto-verifiable. Now measures extractable
   text, and distinguishes "page didn't render" from "quote is wrong."

## 4. Verification state

`./scripts/verify.sh` — all gates green:

- **19/19 gate tests pass**, each proving a specific rule *rejects* what it should: unregistered
  sources, unregistered domains, Wikipedia-as-evidence, left-only contested primitives,
  right-only contested primitives, single-source primitives, unsourced assertions, non-HTTPS
  URLs, self-contradictory authority blocks, and five quote-normalization cases.
- **Corpus validation clean** — schema, referential and balance rules.
- **7/7 citations verified** — every URL resolves, every quoted finding present on its page.
- **Mapping eval: not built** (Phase 2). `verify.sh` says so rather than passing silently.

Remaining warnings are intentional: three `related` links point at primitives not yet written
(`upzoning-by-right`, `housing-voucher-expansion`, `just-cause-eviction`) — the work queue.

## 5. What Phase 0 did not test

- **Claim→primitive mapping accuracy.** The model-driven step is entirely unbuilt and unmeasured.
- **Coverage at the tail.** One primitive in one well-studied area. Rent control has an unusually
  rich literature; the real risk is the long tail where `evidence_strength: absent` is the honest
  answer. The schema permits that answer — whether it's *common* is Phase 1's question.
- **State-level and down-ballot depth.** Everything here was national literature applied to a
  state policy. Genuinely local claims remain untested.
- **Anything about real candidates.** No candidate, race, or ballot has entered the system yet.

## 6. Recommendation

Proceed to Phase 1, with two amendments to the approved plan:

1. **Ingest through APIs, not HTML.** The plan assumed fetch-and-parse. For official sources that
   does not work; for their APIs it works well. Budget for API keys (`api.data.gov`, FRED,
   Open States) as a Phase 1 prerequisite.
2. **Make manual attestation a first-class editorial workflow, not an escape hatch.** Roughly a
   quarter of registered domains need it, and they skew right. If attestation is painful, the
   corpus will quietly become the set of things that were easy to fetch.
