#!/usr/bin/env bash
# test_push_early_fail.sh: push_job_fp.sh reports a build that failed before it made any result as a failure (253 for a refused preflight, else the build's rc), not as "host away" (254)
HERE="$(cd "$(dirname "$0")" && pwd)"; f="$HERE/auto/push_job_fp.sh"; fail=0
ok() { if eval "$2"; then echo "PASS $1"; else echo "FAIL $1"; fail=1; fi; }
n_early=$(grep -n 'failed before it made any result' "$f" | head -1 | cut -d: -f1); n_fetch=$(grep -n 'results could not be fetched' "$f" | head -1 | cut -d: -f1)
ok "the early-failure branch stands before the results fetch" '[ -n "$n_early" ] && [ -n "$n_fetch" ] && [ "$n_early" -lt "$n_fetch" ]'
ok "a refused preflight exits 253" 'grep -q "PREFLIGHT \$M: the laptop refused to start the job" "$f" && grep -A1 "refused to start the job" "$f" | grep -q "exit 253"'
ok "any other early failure exits with the build rc" 'grep -q "exit \"\$rc\"" "$f"'
ok "the results fetch tries nine times before it says away" 'grep -q "for try in 1 2 3 4 5 6 7 8 9; do" "$f"'
exit $fail
