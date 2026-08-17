# Search protocol

The problem this exists to solve: **if we only publish what we cited, cherry-picking is
invisible.** A reader sees four sources that agree with each other and cannot tell whether we
found four, or found forty and kept the four we liked.

You cannot fix that by promising to be fair. You fix it by publishing the search itself — what
we planned to look at before we looked, everything we actually examined, and why each thing we
left out was left out. That turns "trust us" into "check us."

Every policy area follows the same four steps, in order. The order is the point: steps 1 and 2
are committed to disk **before** any result is read, so the plan can't be quietly reshaped to
fit what we found.

---

## Step 1 — Pre-register the slots (before searching)

Before running a single query, write down the slots that must be filled for this area. The slot
list depends on the *kind* of question, not on what we expect to find:

| Slot | What fills it | Required when |
|---|---|---|
| `official` | A government scorekeeper: CBO, JCT, GAO, CRS, or California's LAO | An official body has scored it |
| `empirical` | The best-identified study available — natural experiment, RCT, or meta-analysis | Always |
| `left` | A left or center-left research organization | The question is contested |
| `right` | A right or center-right research organization | The question is contested |
| `state` | A California-specific source: LAO, PPIC, CalMatters, a state agency | The policy is state-level |
| `baseline` | Official statistics on where the area stands today | Always |

A slot that cannot be filled is a **finding**, recorded as `unfilled` with the reason. "No
official body has scored this" is real information about the state of knowledge. Quietly
dropping the slot is not.

## Step 2 — Pre-register the queries (before searching)

Write the search terms down first, and write them in **both directions**. If we only ever search
"does X work," we will find the literature of people who think X works.

Every area logs at least one query phrased to surface the *opposite* of whatever the obvious
framing is. For a policy a candidate supports, that means deliberately searching for the case
against it, and vice versa.

## Step 3 — Log every source examined, including the rejects

This is the step that does the actual work.

Every source that comes back gets a row in the area's search log, whether or not it ends up
cited, with one of these dispositions:

- `cited` — used in the corpus
- `duplicate` — same finding as a source already cited
- `not-independent` — reports someone else's study rather than producing evidence
- `advocacy-only` — asserts a position without evidence behind it
- `out-of-scope` — wrong jurisdiction, wrong policy, or too old to bear on the question
- `unverifiable` — could not confirm the claim on the cited page
- `contradicts-cited` — **disagrees with what we cited, and we kept it out anyway.** This one
  demands a written justification, and it is the row a skeptical reader should check first.

A search log where nothing was rejected is a warning sign, not a good sign. It usually means we
stopped searching as soon as we had enough to write with.

## Step 4 — Adversarial completeness pass

Before an area is marked done, one pass asks two questions and records the answers:

1. What is the strongest source we did **not** find or cite?
2. Who would say this summary is wrong, and what would they point at?

If the answer to either changes the summary, the summary changes.

---

## What gets published

The search log ships with the site, not just in the repo. Each policy area shows how many
sources were examined, how many were cited, and links to the full log with every rejection and
its reason.

`scripts/check_coverage.py` enforces all of it and fails the build on:
- a published area with no search log
- a required slot neither filled nor explicitly recorded as unfilled with a reason
- a `contradicts-cited` rejection with no written justification
- a contested area missing a source from either side
- queries that were not registered before results (log order is checked)

## What this does not fix

Being straight about the limits, since the whole point is not overclaiming:

- **Search engines have their own biases.** We use several phrasings and both directions, but
  we're still seeing what a search index chose to surface.
- **Publication bias is upstream of us.** Studies finding no effect get published less often.
  Our log can show what we found; it cannot show what was never written up.
- **Slot balance is not truth.** One source per side is a check against one-sidedness, not
  evidence that both sides are equally supported. Where the weight of evidence is lopsided —
  as with rent control — the summary says so rather than manufacturing a tie.
