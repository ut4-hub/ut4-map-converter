#!/usr/bin/env bash
# test_notrun_groups.sh: legs that run as a GROUP in one editor start (multi_legs.sh ml_add / ml_run) are covered by the "step not run" rule as well:
# a member that never ran, or ran without a done marker in this group start, leaves a line (notrun.py); a member skipped by its run rule does not;
# the member's own later start (the fallback launch line) clears it again.
#   bash tools/batch59/test_notrun_groups.sh
set -u
R="$(cd "$(dirname "$0")/../.." && pwd)"; fail=0; T=$(mktemp -d); trap 'rm -rf "$T"' EXIT
ok() { if [ "$1" = 0 ]; then echo "ok   $2"; else echo "FAIL $2"; fail=$((fail+1)); fi; }
mkdir -p "$T/bin" "$T/w" "$T/sc"
cp "$R/multi_legs.py" "$R/multi_legs.sh" "$R/notrun.py" "$T/sc/"
# the editor start of the group is faked: it writes the result lines named in $FAKE_RES ("name result") and the status files named in $FAKE_STAT ("file=text")
cat > "$T/sc/run_editor_multi.sh" <<'D'
#!/usr/bin/env bash
PLAN="$1"; : > "$PLAN.result"
for kv in ${FAKE_RES:-}; do printf '{"name": "%s", "script": "x", "result": "%s", "sec": 1.0}\n' "${kv%%=*}" "${kv#*=}" >> "$PLAN.result"; done
for kv in ${FAKE_STAT:-}; do echo "${kv#*=}" > "${kv%%=*}"; done
echo "MULTI-LEG-GROUP fake"
D
cat > "$T/bin/docker" <<'D'
#!/bin/sh
case "$1" in run) echo done > "$FAKE_OWN_STATUS";; esac
exit 0
D
printf '#!/bin/sh\nshift; exec "$@"\n' > "$T/bin/timeout"; chmod +x "$T/bin/docker" "$T/bin/timeout"
: > "$T/leg_a.py"; : > "$T/leg_b.py"; : > "$T/leg_c.py"; : > "$T/leg_d.py"
export PATH="$T/bin:$PATH" MAPPORT_UE=/x MAPPORT_CONTENT=/x MAPPORT_DATA=/x MAPPORT_UEHOME=/x MAPPORT_EDITOR_IMAGE=img MAPPORT_WORK="$T/w" MAPPORT_CPUS=2 MAPPORT_MEM=8g
export MAPPORT_MEMGATE=0 MAPPORT_MIN_AVAIL_MB=0 MAPPORT_MEM_WAIT_S=0 MAPPORT_NOTRUN_PY="$T/sc/notrun.py" MAPPORT_NOTRUN_FILE="$T/job.notrun" FAKE_OWN_STATUS="$T/w/own.txt"
: > "$MAPPORT_NOTRUN_FILE"; NR="python3 $T/sc/notrun.py"
. "$R/mapport_env.sh"; SC="$T/sc"; . "$T/sc/multi_legs.sh"
S=$T/w
build() { ml_open G1 "$T/G1.plan"
  MAPPORT_STATUS=$S/a.txt ml_add a "$T/leg_a.py" "$S/a.log"
  MAPPORT_STATUS=$S/b.txt ml_add b "$T/leg_b.py" "$S/b.log"
  MAPPORT_STATUS=$S/c.txt ml_add c "$T/leg_c.py" "$S/c.log" "@runif=$S/gate.txt::^yes"
  MAPPORT_STATUS=$S/d.txt ml_add d "$T/leg_d.py" "$S/d.log"; }
echo no > "$S/gate.txt"; rm -f "$S"/[abcd].txt; build
# a ran and wrote done; b ran and wrote only a progress line; c skipped by its run rule; d never reached (the group ended at b)
FAKE_RES="a=ok b=ok c=skipped d=not-run" FAKE_STAT="$S/a.txt=done $S/b.txt=working" ml_run G1 "$T/G1.plan" "$S/G1.log" >/dev/null 2>&1
$NR check >"$T/chk" 2>&1; rc=$?
[ $rc = 1 ] && grep -q "leg_b (ended without its done marker" "$T/chk"; ok $? "a member that ran without a done marker leaves a line"
grep -q "leg_d (not run in the group start" "$T/chk"; ok $? "a member that never ran in the group leaves a line"
! grep -q "leg_a\|leg_c" "$T/chk"; ok $? "a good member and a member skipped by its run rule leave none"
! grep -q "multi_legs" "$T/chk"; ok $? "the group start's own line is not left behind once its members are accounted for"
# the fallback launch line of the member that never ran: its own start clears the line
FAKE_OWN_STATUS="$S/d.txt" MAPPORT_STATUS="$S/d.txt" bash "$R/run_editor.sh" "$T/leg_d.py" "$S/d.log" >/dev/null 2>&1
$NR check 2>&1 | grep -q "leg_d"; [ $? != 0 ]; ok $? "the member's own later start clears its line (leg_b stays)"
$NR check 2>&1 | grep -q "leg_b"; ok $? "leg_b is still left: the build ends as TROUBLE"
# stale status file (an earlier run's done) and a group start that gave no result at all
: > "$MAPPORT_NOTRUN_FILE"; build; echo done > "$S/a.txt"; touch -t 202601010000 "$S/a.txt"; rm -f "$S"/[bcd].txt
FAKE_RES="a=ok c=skipped" FAKE_STAT="$S/b.txt=done $S/d.txt=done" ml_run G1 "$T/G1.plan" "$S/G1.log" >/dev/null 2>&1
$NR names | grep -q "leg_a"; ok $? "a done marker left by an EARLIER run does not count for a member"
$NR names --kind step | grep -q "leg_b"; ok $? "a member without a result line in the group's result file counts as not run"
: > "$MAPPORT_NOTRUN_FILE"; build; rm -f "$S"/[abcd].txt
FAKE_RES="a=ok b=ok c=skipped d=ok" FAKE_STAT="$S/a.txt=done $S/b.txt=quitting $S/d.txt=done" ml_run G1 "$T/G1.plan" "$S/G1.log" >/dev/null 2>&1
$NR check >/dev/null; ok $? "all members good (or skipped): nothing left"
echo "$fail failed"; [ "$fail" = 0 ]
