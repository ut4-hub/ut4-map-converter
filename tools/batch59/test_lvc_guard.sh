#!/usr/bin/env bash
# test_lvc_guard.sh: a LIGHT-VALUES-CHECK that FAILED, or has no line at all, leaves a line "light_values_check" in the job's notrun file (the build ends as TROUBLE with
# the step's name); an OK line clears it; a later OK run of the same step removes an earlier FAIL.  rebake.sh calls lvc_guard right after the check.
#   bash tools/batch59/test_lvc_guard.sh
set -u
R="$(cd "$(dirname "$0")/../.." && pwd)"; fail=0; T=$(mktemp -d); trap 'rm -rf "$T"' EXIT
ok() { if [ "$1" = 0 ]; then echo "ok   $2"; else echo "FAIL $2"; fail=$((fail+1)); fi; }
export MAPPORT_NOTRUN_PY="$R/notrun.py" MAPPORT_NOTRUN_FILE="$T/job.notrun"; : > "$MAPPORT_NOTRUN_FILE"
. "$R/mapport_env.sh"; NR="python3 $R/notrun.py"
lvc_guard "LIGHT-VALUES-CHECK OK level_sha=n/a lights=176 matched=176 differ=0 dynamic=0 missing=0"
$NR check >/dev/null 2>&1; ok $? "OK line: nothing left, the build may be DONE"
lvc_guard "LIGHT-VALUES-CHECK FAIL level_sha=n/a lights=176 matched=170 differ=6 dynamic=0 missing=0 first: PointLight3"
$NR check >"$T/c" 2>&1; rc=$?; [ $rc = 1 ] && grep -q "light_values_check (LIGHT-VALUES-CHECK FAIL" "$T/c"; ok $? "FAIL line: TROUBLE naming light_values_check"
lvc_guard "LIGHT-VALUES-CHECK OK lights=176 matched=176 differ=0"
$NR check >/dev/null 2>&1; ok $? "a later OK run of the same step removes the FAIL line"
lvc_guard ""
$NR check >"$T/c" 2>&1; rc=$?; [ $rc = 1 ] && grep -q "light_values_check (no LIGHT-VALUES-CHECK line" "$T/c"; ok $? "missing line: TROUBLE naming light_values_check"
: > "$MAPPORT_NOTRUN_FILE"; lvc_guard "LIGHT-VALUES-CHECK FAIL the leg did not finish (see x_lvc.log)"
$NR check >"$T/c" 2>&1; [ $? = 1 ]; ok $? "the 'leg did not finish' FAIL text of rebake.sh is a FAIL too"
grep -q 'lvc_guard "\$LVC"' "$R/rebake.sh" && grep -q 'lvc_guard ""' "$R/rebake.sh"; ok $? "rebake.sh calls the guard after the check and when the script is missing"
[ $fail = 0 ] && echo "all ok" || { echo "$fail failed"; exit 1; }
