#!/usr/bin/env bash
# bash test_notjudged.sh   (canned inputs; no client)
cd "$(dirname "$0")" && . ./batch59_notjudged.sh && . ./batch59_score_decide.sh
T=$'\t'; n=0; bad=0; D=$(mktemp -d); trap 'rm -rf "$D"' EXIT
t() { n=$((n+1)); [ "$2" = "$3" ] || { bad=$((bad+1)); echo "FAIL $1: got [$2] want [$3]"; }; }
lg() { printf '%s\n' "$@" > "$D/view.log"; echo "$D/view.log"; }
t oom        "$(notjudged_kind "$(lg '[ut4view] FR-X mode=FlagRun' '[ut4view] client rc=137 oom=true wall=171s')" 1)" client-oom
t oom-unl    "$(notjudged_kind "$(lg '[ut4view] client rc=137 oom=true wall=40s')" 0)" client-oom
t crash      "$(notjudged_kind "$(lg '[ut4view] client rc=139 oom=false wall=12s')" 0)" client-crash
t crash-old  "$(notjudged_kind "$(lg '[ut4view] client rc=139 wall=12s')" 0)" client-crash
t loaded139  "$(notjudged_kind "$(lg '[ut4view] client rc=139 oom=false wall=95s')" 1)" ""
t good       "$(notjudged_kind "$(lg '[ut4view] client rc=0 oom=false wall=96s')" 1)" ""
t notloaded0 "$(notjudged_kind "$(lg '[ut4view] client rc=0 oom=false wall=96s')" 0)" ""
t wall137    "$(notjudged_kind "$(lg '[ut4view] client rc=137 oom=false wall=900s')" 1)" ""
t lasttry    "$(notjudged_kind "$(lg '[ut4view] client rc=137 oom=true wall=60s' '[ut4view] client rc=0 oom=false wall=96s')" 1)" ""
t nolog      "$(notjudged_kind "$D/none" 0)" ""
printf 'x\nAssertion failed: !bPostEvaluatingAnimation [File:./SkeletalMeshComponent.cpp] [Line: 3195]\n' > "$D/bug.log"; echo fine > "$D/ok.log"
t bug-loaded "$(notjudged_kind "$(lg '[ut4view] client rc=139 oom=false wall=95s')" 1 "$D/bug.log")" client-bug
t bug-unl    "$(notjudged_kind "$(lg '[ut4view] client rc=139 oom=false wall=9s')" 0 "$D/bug.log")" client-bug
t bug-other  "$(notjudged_kind "$(lg '[ut4view] client rc=139 oom=false wall=95s')" 1 "$D/ok.log")" ""
t bug-rc0    "$(notjudged_kind "$(lg '[ut4view] client rc=0 oom=false wall=95s')" 1 "$D/bug.log")" ""
GB='SCORE-CHECK NOTJUDGED client-bug issue9 rc=139 at game second 235 of 240; cut-short match said: FAIL flag never picked up captures=0 kills=0 map=CTF-X type=CTF secs=240 overlaps=0 run=/x'
t g-bug   "$(score_decide "$GB" "")" "note${T}bot match: NOTJUDGED client-bug issue9 rc=139 at game second 235 of 240"
t g-bugr  "$(score_retry "$GB" && echo retry || echo no)" retry
t d1 "$(notjudged_decide client-oom 0)" "retry${T}1"; t d2 "$(notjudged_decide client-oom 1)" "retry${T}2"
t d3 "$(notjudged_decide client-oom 2)" "pending${T}client killed for memory during the check, 3 times in a row (not a map verdict)"
t d3c "$(notjudged_decide client-crash 2)" "pending${T}client crashed before the map loaded, 3 times in a row (not a map verdict)"
t dmax "$(notjudged_decide client-oom 1 2)" "pending${T}client killed for memory during the check, 2 times in a row (not a map verdict)"
t dbad "$(notjudged_decide client-oom "")" "retry${T}1"
# the gate's lines for the same events are "not judged" for the checker's bot-match decision too, and retried
GO='SCORE-CHECK NOTJUDGED client-oom at game second 50 of 240; cut-short match said: FAIL flag never picked up captures=0 kills=1 map=CTF-X type=CTF secs=240 overlaps=0 run=/x'
GC='SCORE-CHECK NOTJUDGED client-crash rc=139 at game second 30 of 240; cut-short match said: FAIL flag never picked up captures=0 kills=0 map=CTF-X type=CTF secs=240 overlaps=13 run=/x'
t g-oom   "$(score_decide "$GO" "")" "note${T}bot match: NOTJUDGED client-oom at game second 50 of 240"
t g-crash "$(score_decide "$GC" "")" "note${T}bot match: NOTJUDGED client-crash rc=139 at game second 30 of 240"
t g-retry "$(score_retry "$GO" && echo retry || echo no)" retry
echo "test_notjudged: $((n-bad)) of $n ok"; [ $bad = 0 ]
