#!/usr/bin/env bash
# test_fp_drift.sh: the hand-over to the laptop compares the frozen script copy with the release in force (req_sums.py check, exit 0 same / 1 different / 2 not checkable)
HERE="$(cd "$(dirname "$0")" && pwd)"; f="$HERE/auto/push_job_fp.sh"; fail=0; T=$(mktemp -d); trap 'rm -rf "$T"' EXIT
ok() { if eval "$2"; then echo "PASS $1"; else echo "FAIL $1"; fail=1; fi; }
. "$HERE/auto/fp_drift.sh"
ok "same (0): hand over" '[ "$(drift_verdict 0 1)" = go ] && [ "$(drift_verdict 0 0)" = go ]'
ok "different (1): no hand-over" '[ "$(drift_verdict 1 1)" = back ] && [ "$(drift_verdict 1 0)" = back ]'
ok "not checkable (2/3), required.sums never written: hand over" '[ "$(drift_verdict 2 0)" = go ] && [ "$(drift_verdict 3 0)" = go ]'
ok "not checkable (2/3) after required.sums was written (#armed): no hand-over" '[ "$(drift_verdict 2 1)" = back ] && [ "$(drift_verdict 3 1)" = back ]'
ok "the job reads the #armed first line of bq req-sums" 'grep -q "#armed" "$f"'
ok "the job runs req_sums.py check on the laptop with the sums of bq req-sums" 'grep -q "req_sums.py check --sums state/req.sums --work" "$f" && grep -q "req-sums" "$f"'
ok "a different copy exits 254 (the row goes back without a try) after ONE event" 'grep -A4 "drift_verdict \"\$drc\"" "$f" | grep -q "event" && grep -A5 "drift_verdict \"\$drc\"" "$f" | grep -q "exit 254"'
ok "the event is written once per message (message file)" 'grep -q "RMSG" "$f"'
ok "the comparison stands before the laptop is touched (source transfer, cleanup)" 'a=$(grep -n "^\. .*fp_drift.sh" "$f" | head -1 | cut -d: -f1); b=$(grep -n "^# ---- leftovers of an earlier lost job" "$f" | head -1 | cut -d: -f1); [ -n "$a" ] && [ "$a" -lt "$b" ]'
S="$HERE/auto/fp_sync.sh"
ok "fp_sync installs the tools/batch59 scripts a lent job runs (leg_drift.py, reconvert_map.sh ...) and auto/autolib.py" 'grep -q "^LAPTOP_TOOLS=.*leg_drift.py" "$S" && grep -q "reconvert_map.sh" "$S" && grep -q "auto/autolib.py" "$S"'
ok "the import check knows the auto/ folder of the set" 'grep -q "\"auto\"" "$HERE/auto/fp_import_check.py"'
ok "a build that needs writes in the shared tree goes back with not-on (refuse), no try, and is entered in matfix.tsv" 'grep -A3 "MATSTANDIN-FIX-CHECK FAIL.*2>/dev/null" "$f" | grep -q "matfix.tsv" && grep -A4 "MATSTANDIN-FIX-CHECK FAIL.*2>/dev/null" "$f" | grep -q "refuse"'
exit $fail
