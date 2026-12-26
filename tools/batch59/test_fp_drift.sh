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
# a real run of req_sums.py check on a laptop-shaped folder (top-level files, gates/, only autolib.py in auto/, the five tools flat) with the options the push job passes
R="$HERE/auto/req_sums.py"; W="$T/w"; mkdir -p "$W/gates" "$W/auto"; echo a > "$W/a.py"; echo g > "$W/gates/g.py"; echo ld > "$W/leg_drift.py"; echo al > "$W/auto/autolib.py"
sh() { shasum -a 256 "$1" | cut -c1-64; }
{ printf '#armed\n'; for x in "a.py a.py" "gates/g.py gates/g.py" "tools/batch59/leg_drift.py leg_drift.py" "tools/batch59/auto/autolib.py auto/autolib.py"; do set -- $x; printf 'c1\t%s\t%s\n' "$1" "$(sh "$W/$2")"; done
  printf 'c1\ttools/batch59/auto/bq.py\t%064d\nc1\ttools/batch59/walk_judge.py\t%064d\n' 1 2; } > "$T/sums"
chk() { python3 "$R" check --sums "$T/sums" --work "$W" --host hx --optional tools/batch59/ --required tools/batch59/leg_drift.py --required tools/batch59/reconvert_map.sh --required tools/batch59/resume_level.sh --required tools/batch59/mat_upgrade2.sh --required tools/batch59/killz_reach.py --required tools/batch59/auto/autolib.py 2>&1; }
o=$(chk); rc=$?; ok "real check, laptop layout, the other tools/batch59 files missing: same (rc $rc)" '[ "$rc" = 0 ]'
echo stale > "$W/leg_drift.py"; o=$(chk); rc=$?; ok "real check: a stale leg_drift.py is drift and named (rc $rc)" '[ "$rc" = 1 ] && echo "$o" | grep -q leg_drift.py'
echo ld > "$W/leg_drift.py"; rm "$W/auto/autolib.py"; o=$(chk); rc=$?; ok "real check: a missing required tool counts (rc $rc)" '[ "$rc" = 1 ] && echo "$o" | grep -q autolib.py'
echo al > "$W/auto/autolib.py"; echo x > "$W/a.py"; o=$(chk); rc=$?; ok "real check: a changed top-level file is drift (rc $rc)" '[ "$rc" = 1 ] && echo "$o" | grep -q "a.py"'
: > "$T/sums"; o=$(chk); rc=$?; ok "real check: empty sums are not checkable (rc $rc)" '[ "$rc" = 2 ]'
S="$HERE/auto/fp_sync.sh"
ok "fp_sync installs the tools/batch59 scripts a lent job runs (leg_drift.py, reconvert_map.sh ...) and auto/autolib.py" 'grep -q "^LAPTOP_TOOLS=.*leg_drift.py" "$S" && grep -q "reconvert_map.sh" "$S" && grep -q "auto/autolib.py" "$S"'
ok "the import check knows the auto/ folder of the set" 'grep -q "\"auto\"" "$HERE/auto/fp_import_check.py"'
ok "a build that needs writes in the shared tree goes back with not-on (refuse), no try, and is entered in matfix.tsv" 'grep -A3 "MATSTANDIN-FIX-CHECK FAIL.*2>/dev/null" "$f" | grep -q "matfix.tsv" && grep -A4 "MATSTANDIN-FIX-CHECK FAIL.*2>/dev/null" "$f" | grep -q "refuse"'
exit $fail
