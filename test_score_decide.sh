#!/usr/bin/env bash
# test_score_decide.sh: the checker's bot-match decision against canned gate lines (recorded runs of 2026-12-25).  No client.
cd "$(dirname "$0")" && . ./batch59_score_decide.sh
n=0; bad=0
t() { n=$((n+1)); if [ "$2" != "$3" ]; then bad=$((bad+1)); printf 'FAIL %s\n  got:  %s\n  want: %s\n' "$1" "$2" "$3"; fi; }
OK='SCORE-CHECK OK captures=2 team_score=6 kills=35 pickups=7 held_samples=8/23 goals=138 lost=11 path_goals=95 carrier_route=8 rounds=1,2,3 map=FR-andAction type=FR secs=240 overlaps=0 run=/x'
OKK='SCORE-CHECK OK captures=1 team_score=3 kills=11 pickups=4 held_samples=12/22 goals=128 lost=1 path_goals=80 carrier_route=11 rounds=1,2 last_game_s=220 killed=yes (client killed (memory or wall limit) at game second 220 of 240) map=FR-Chopse type=FR secs=240 overlaps=0 run=/x'
ROUTE='SCORE-CHECK OK route=yes (no capture in the time; carrier was routed to the enemy base) captures=0 team_score=0 kills=9 pickups=1 held_samples=3/23 goals=138 lost=6 path_goals=60 carrier_route=4 rounds=1 map=FR-X type=FR secs=240 overlaps=0 run=/x'
DEAD='SCORE-CHECK FAIL bots have no route (path-driven goals 0 of 138, Lost 136): navigation data unusable captures=0 team_score=0 kills=0 pickups=1 held_samples=21/23 goals=138 lost=136 path_goals=0 carrier_route=0 rounds=1 map=FR-Chopse type=FR secs=240 overlaps=67 run=/x'
DEAD0=${DEAD/overlaps=67/overlaps=0}
NOPICK='SCORE-CHECK FAIL flag never picked up captures=0 team_score=0 kills=12 pickups=0 held_samples=0/23 goals=138 lost=3 path_goals=26 carrier_route=0 rounds=1 map=FR-BrokenStreet type=FR secs=240 overlaps=0 run=/x'
NA='SCORE-CHECK NA client killed (memory or wall limit) at game second 90 of 240; cut-short match said: FAIL flag never picked up captures=0 kills=1 map=FR-Y type=FR secs=240 overlaps=0 run=/x'
NORUN='SCORE-CHECK NA client did not run the match (rc=125) map=FR-Chopse run=/x'
DM='SCORE-CHECK OK captures=0 team_score=0 kills=64 pickups=0 held_samples=0/23 goals=138 lost=0 path_goals=49 carrier_route=0 rounds=- map=DM-Outpost23 type=DM secs=240 overlaps=47 run=/x'
STUCK='SCORE-CHECK FAIL attackers never leave their start (3 of 6 bots within 400 uu of their first position, kills 0, no pickup) captures=0 team_score=0 kills=0 pickups=0 held_samples=0/23 goals=138 lost=0 path_goals=138 carrier_route=0 rounds=1 spawners=1 deliveries=1 bases=0 flags_seen=1 flags_max=1 still=3/6 last_game_s=240 map=FR-Aquarium type=FR secs=240 overlaps=0 run=/x'
NOMOVE='SCORE-CHECK FAIL nobody moves (6 of 6 bots within 400 uu of their first position, kills 0) captures=0 team_score=0 kills=0 pickups=0 held_samples=0/23 goals=138 lost=0 path_goals=20 carrier_route=0 rounds=- still=6/6 last_game_s=240 map=DM-X type=DM secs=240 overlaps=0 run=/x'
CARRIER='SCORE-CHECK FAIL flag picked up but its carrier was never routed to the enemy base captures=0 team_score=0 kills=6 pickups=2 held_samples=8/23 goals=138 lost=1 path_goals=97 carrier_route=0 rounds=1 still=0/4 last_game_s=240 map=FR-Avast type=FR secs=240 overlaps=0 run=/x'
NJ='SCORE-CHECK NOTJUDGED client-crash rc=139 at game second 146 of 240; cut-short match said: FAIL flag never picked up captures=0 kills=1 map=CTF-Y type=CTF secs=240 overlaps=0 run=/x'
T=$(printf '\t')
# the verdict as the note / results column carries it
t s-ok      "$(score_short "$OK")"      "OK captures=2"
t s-route   "$(score_short "$ROUTE")"   "OK route=yes"
t s-dm      "$(score_short "$DM")"      "OK kills=64"
t s-dead    "$(score_short "$DEAD")"    "FAIL bots have no route (path-driven goals 0 of 138, Lost 136): navigation data unusable"
t s-carrier "$(score_short "$CARRIER")" "FAIL flag picked up but its carrier was never routed to the enemy base"
t s-stuck1  "$(score_short "$STUCK")"   "FAIL attackers never leave their start"
t s-na      "$(score_short "$NA")"      "NOTJUDGED client killed (memory or wall limit) at game second 90 of 240"
t s-nj      "$(score_short "$NJ")"      "NOTJUDGED client-crash rc=139 at game second 146 of 240"
t s-empty   "$(score_short "")"         "NOTJUDGED the gate printed no line"
# REPORT-ONLY (default): always a note, never a hold
t ok        "$(score_decide "$OK" "")"      "note${T}bot match: OK captures=2 (kills=35 path=95/138)"
t ok-killed "$(score_decide "$OKK" "")"     "note${T}bot match: OK captures=1 (kills=11 path=80/128, client killed before the end)"
t route     "$(score_decide "$ROUTE" "")"   "note${T}bot match: OK route=yes (kills=9 path=60/138)"
t dm        "$(score_decide "$DM" "")"      "note${T}bot match: OK kills=64 (kills=64 path=49/138 overlaps=47)"
t dead      "$(score_decide "$DEAD0" "")"   "note${T}bot match: FAIL bots have no route (path-driven goals 0 of 138, Lost 136): navigation data unusable (kills=0 path=0/138)"
t nopick    "$(score_decide "$NOPICK" "")"  "note${T}bot match: FAIL flag never picked up (kills=12 path=26/138)"
t carrier   "$(score_decide "$CARRIER" "")" "note${T}bot match: FAIL flag picked up but its carrier was never routed to the enemy base (kills=6 path=97/138)"
t accepted  "$(score_decide "$NOPICK" "author made the map bot-less")" "note${T}bot match: FAIL flag never picked up (kills=12 path=26/138; accepted: author made the map bot-less)"
t na        "$(score_decide "$NA" "")"      "note${T}bot match: NOTJUDGED client killed (memory or wall limit) at game second 90 of 240"
t empty     "$(score_decide "" "")"         "note${T}bot match: NOTJUDGED the gate printed no line"
t norun     "$(score_decide "$NORUN" "")"   "note${T}bot match: NOTJUDGED client did not run the match (rc=125)"
# HOLDING (SCORECHECK_HOLD=1): FAIL / no verdict hold unless accepted; OK is a note
h() { SCORECHECK_HOLD=1 score_decide "$@"; }
t h-ok      "$(h "$OK" "")"       "note${T}bot match: OK captures=2 (kills=35 path=95/138)"
t h-route   "$(h "$ROUTE" "" | cut -f1)" "note"
t h-dead    "$(h "$DEAD0" "")"    "hold${T}bot match: FAIL bots have no route (path-driven goals 0 of 138, Lost 136): navigation data unusable (kills=0 path=0/138)"
t h-carrier "$(h "$CARRIER" "" | cut -f1)" "hold"
t h-acc     "$(h "$NOPICK" "author made the map bot-less")" "note${T}bot match: FAIL flag never picked up (kills=12 path=26/138; accepted: author made the map bot-less)"
t h-na      "$(h "$NA" "")"       "hold${T}bot match: NOTJUDGED client killed (memory or wall limit) at game second 90 of 240"
t h-na-acc  "$(h "$NA" "known client leak")" "note${T}bot match: NOTJUDGED client killed (memory or wall limit) at game second 90 of 240 (accepted: known client leak)"
t h-empty   "$(h "" "" | cut -f1)" "hold"
# "attackers never leave their start" / "nobody moves": one automatic re-run; a repeat is the verdict + an alert.
# seq <line>...: plays the checker's score_run loop over canned gate lines, prints "<runs> <alert|-> <short verdict>"
seq() { local t=0 sn=0 l="" x; for x in "$@"; do t=$((t+1)); l="$x"; score_stuck "$l" && sn=$((sn+1)); score_again "$t" "$sn" "$l" || break; done
  l=$(score_final "$l" "$sn"); printf '%s %s %s\n' "$t" "$(score_alert "$l" && echo alert || echo -)" "$(score_short "$l")"; }
t q-ok          "$(seq "$OK" "$OK" "$OK")"            "1 - OK captures=2"
t q-carrier     "$(seq "$CARRIER" "$OK")"             "1 - FAIL flag picked up but its carrier was never routed to the enemy base"
t q-stuck-ok    "$(seq "$STUCK" "$OK" "$OK")"         "2 - OK captures=2"
t q-stuck-route "$(seq "$STUCK" "$ROUTE" "$OK")"      "2 - OK route=yes"
t q-stuck-fail  "$(seq "$STUCK" "$NOPICK" "$OK")"     "2 - FAIL flag never picked up"
t q-stuck-rep   "$(seq "$STUCK" "$STUCK" "$OK")"      "2 alert FAIL attackers never leave their start (repeated)"
t q-nomove-rep  "$(seq "$NOMOVE" "$NOMOVE" "$OK")"    "2 alert FAIL nobody moves (repeated)"
t q-stuck-na-st "$(seq "$STUCK" "$NA" "$STUCK")"      "3 alert FAIL attackers never leave their start (repeated)"
t q-stuck-na-ok "$(seq "$STUCK" "$NA" "$OK")"         "3 - OK captures=2"
t q-stuck-na-na "$(seq "$STUCK" "$NA" "$NA")"         "3 - NOTJUDGED client killed (memory or wall limit) at game second 90 of 240"
t q-na-stuck-st "$(seq "$NA" "$STUCK" "$STUCK")"      "3 alert FAIL attackers never leave their start (repeated)"
t q-na-stuck-ok "$(seq "$NA" "$STUCK" "$OK")"         "3 - OK captures=2"
t q-na-na       "$(seq "$NA" "$NA" "$OK")"            "2 - NOTJUDGED client killed (memory or wall limit) at game second 90 of 240"
t q-na-ok       "$(seq "$NA" "$OK" "$STUCK")"         "2 - OK captures=2"
t q-dead-ovl    "$(seq "$DEAD" "$DEAD0" "$OK")"       "2 - FAIL bots have no route (path-driven goals 0 of 138, Lost 136): navigation data unusable"
t q-dead-clean  "$(seq "$DEAD0" "$OK")"               "1 - FAIL bots have no route (path-driven goals 0 of 138, Lost 136): navigation data unusable"
LATE='SCORE-CHECK NOTJUDGED flag-late: no flag until game second 20 (flag spawner InitialSpawnDelay), squads have no flag in round 1 captures=0 team_score=0 kills=9 pickups=3 held_samples=11/23 goals=138 lost=4 path_goals=70 carrier_route=0 rounds=1 flag_from_s=20 last_game_s=240 map=FR-Avast type=FR secs=240 overlaps=0 run=/x'
LATE2=${LATE/secs=240/secs=540}; OKLONG=${OK/secs=240/secs=540}
t q-late-ok     "$(seq "$LATE" "$OKLONG" "$OK")"      "2 - OK captures=2"
t q-late-late   "$(seq "$LATE" "$LATE2" "$OK")"       "2 - NOTJUDGED flag-late: no flag until game second 20 (flag spawner InitialSpawnDelay), squads have no flag in round 1"
t q-na-late-ok  "$(seq "$NA" "$LATE" "$OKLONG")"      "3 - OK captures=2"
t q-late-fail   "$(seq "$LATE" "${CARRIER/secs=240/secs=540}" "$OK")" "2 - FAIL flag picked up but its carrier was never routed to the enemy base"
t env-late      "$(score_env "$LATE")"  "SCORE_SECS=540 SCORE_STEP=600"
t env-ok        "$(score_env "$OK")$(score_env "$STUCK")$(score_env "$NA")$(score_env "")" ""
t rep-note      "$(score_decide "$(score_final "$STUCK" 2)" "")" "note${T}bot match: FAIL attackers never leave their start (repeated) (kills=0 path=138/138)"
t rep-hold      "$(SCORECHECK_HOLD=1 score_decide "$(score_final "$STUCK" 2)" "" | cut -f1)" "hold"
t one-stuck     "$(score_final "$STUCK" 1)" "$STUCK"
# retry: no verdict, or a FAIL under overlap; never an OK, never a clean FAIL
r() { score_retry "$1" && echo retry || echo keep; }
t r-ok "$(r "$OK")" keep; t r-dm-overlap "$(r "$DM")" keep; t r-dead-overlap "$(r "$DEAD")" retry; t r-dead-clean "$(r "$DEAD0")" keep
t r-na "$(r "$NA")" retry; t r-empty "$(r "")" retry; t r-norun "$(r "$NORUN")" retry
# which maps get a bot match
w() { score_wanted "$1" && echo yes || echo no; }
t w-fr "$(w FR-Chopse)" yes; t w-ctf "$(w CTF-Face2-UT99_metal-4)" yes; t w-dm "$(w DM-Mik14b__utcc123)" yes; t w-bt "$(w BT-Maverick)" no; t w-as "$(w AS-Convoy)" no
t w-off "$(SCORECHECK=0 w FR-Chopse)" no; t w-all "$(SCORECHECK=all w BT-Maverick)" yes
d() { score_deferred "$1" && echo yes || echo no; }
t w-defer "$(SCORECHECK=defer w FR-Chopse)" no; t d-defer "$(SCORECHECK=defer d FR-Chopse)" yes; t d-defer-bt "$(SCORECHECK=defer d BT-Maverick)" no
t queued "$(score_queued_note)" "bot match: queued (runs on another check host)"
t d-on "$(d FR-Chopse)" no; t d-off "$(SCORECHECK=0 d FR-Chopse)" no
echo "test_score_decide: $((n-bad)) of $n ok"; [ $bad = 0 ]
