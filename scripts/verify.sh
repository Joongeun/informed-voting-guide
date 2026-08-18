#!/usr/bin/env bash
# The one command. Everything that must be true before anything ships.
#
#   ./scripts/verify.sh              full run (includes network citation check)
#   ./scripts/verify.sh --offline    skip the network check — for fast local loops
#   ./scripts/verify.sh --refresh    re-fetch every citation, ignoring the cache
#
# Gates, in order of how badly a failure would hurt:
#   1. citation integrity  — a cited page that doesn't say what we claim it says
#   2. schema + balance    — unsourced assertions, one-sided contested primitives
#   3. mapping eval        — claim -> primitive accuracy (Phase 2; skipped until it exists)

set -uo pipefail
cd "$(dirname "$0")/.."

OFFLINE=0
CITE_ARGS=()
for arg in "$@"; do
  case "$arg" in
    --offline) OFFLINE=1 ;;
    *)         CITE_ARGS+=("$arg") ;;
  esac
done

FAILED=0
run() {
  local name="$1"; shift
  printf '\n\033[1m── %s\033[0m\n' "$name"
  if "$@"; then
    printf '\033[32m   pass\033[0m\n'
  else
    printf '\033[31m   FAIL\033[0m\n'
    FAILED=1
  fi
}

run "gate tests (prove each rule actually rejects what it should)" \
    python3 tests/test_gates.py

run "corpus schema, sourcing, and balance rules" \
    python3 scripts/validate_primitives.py

run "search-log coverage (slots, balance, rejections, adversarial pass)" \
    python3 scripts/check_coverage.py

run "site numbers match the logs (audit counts, verified-quote total)" \
    python3 scripts/check_site_numbers.py

if command -v node >/dev/null 2>&1; then
  run "site scoring (Your call: alignment math, weights, power lens, link encoding)" \
      node tests/test_site_scoring.mjs
else
  printf '\n\033[33m── site scoring: SKIPPED (node not installed)\033[0m\n'
fi

if [[ $OFFLINE -eq 1 ]]; then
  printf '\n\033[33m── citation integrity: SKIPPED (--offline)\033[0m\n'
  printf '   Do not report work as verified on an --offline run.\n'
else
  run "citation integrity (URLs resolve, quoted findings supported)" \
      python3 scripts/check_citations.py ${CITE_ARGS[@]+"${CITE_ARGS[@]}"}

  run "research-log quote verification (refetch every cited page)" \
      python3 scripts/verify_logs.py
fi

if [[ -f scripts/eval_mapping.py && -f evals/claim_mapping.yaml ]]; then
  run "claim -> primitive mapping eval (3 runs, spread reported)" \
      python3 scripts/eval_mapping.py --runs 3
else
  printf '\n\033[33m── claim -> primitive mapping eval: NOT BUILT YET (Phase 2)\033[0m\n'
fi

printf '\n'
if [[ $FAILED -eq 0 ]]; then
  printf '\033[32m✓ verify passed\033[0m\n'
else
  printf '\033[31m✗ verify failed\033[0m\n'
fi
exit $FAILED
