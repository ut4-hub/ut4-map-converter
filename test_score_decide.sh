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
T=$(printf '\t')
t ok        "$(score_decide "$OK" "")"      "note${T}bot match OK (captures=2 kills=35 path_goals=95/138 overlaps=0)"
t ok-killed "$(score_decide "$OKK" "")"     "note${T}bot match OK (captures=1 kills=11 path_goals=80/128 overlaps=0, client killed before the end)"
t route     "$(score_decide "$ROUTE" "")"   "note${T}bot match OK (captures=0 kills=9 path_goals=60/138 overlaps=0)"
t dm        "$(score_decide "$DM" "")"      "note${T}bot match OK (captures=0 kills=64 path_goals=49/138 overlaps=47)"
t dead      "$(score_decide "$DEAD0" "")"   "hold${T}bot match FAIL: bots have no route (path-driven goals 0 of 138, Lost 136): navigation data unusable (captures=0 kills=0 path_goals=0/138 overlaps=0)"
t nopick    "$(score_decide "$NOPICK" "")"  "hold${T}bot match FAIL: flag never picked up (captures=0 kills=12 path_goals=26/138 overlaps=0)"
t accepted  "$(score_decide "$NOPICK" "author made the map bot-less")" "note${T}bot match FAIL accepted: author made the map bot-less (flag never picked up)"
t na        "$(score_decide "$NA" "")"      "hold${T}bot match not judged: client killed (memory or wall limit) at game second 90 of 240"
t na-acc    "$(score_decide "$NA" "known client leak")" "note${T}bot match not judged, accepted: known client leak"
t empty     "$(score_decide "" "")"         "hold${T}bot match not judged: the gate printed no line"
t norun     "$(score_decide "$NORUN" "" | cut -f1)" "hold"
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
t d-on "$(d FR-Chopse)" no; t d-off "$(SCORECHECK=0 d FR-Chopse)" no
echo "test_score_decide: $((n-bad)) of $n ok"; [ $bad = 0 ]
