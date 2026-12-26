# batch59_score_decide.sh: source it.  Decision logic of the bot-match finding in batch59_check.sh (pure shell, no client;
# `bash test_score_decide.sh`).  The gate itself is batch59_score_check.sh (one line "SCORE-CHECK OK|FAIL|NA ...").
#
# score_wanted <Map>            exit 0 when the map gets a bot match.  SCORECHECK=1 (default): Flag Run, CTF and DM maps
#                               (name prefix FR- / CTF- / DM-, as the gate itself types a map); SCORECHECK=0: none;
#                               SCORECHECK=all: every map (the gate plays anything else as DM); SCORECHECK=defer: none
#                               here (see score_deferred).
# score_retry <gate line>       exit 0 when the run should be repeated once: it gave no verdict (NA / no line), or a FAIL
#                               while another client ran on the GPU (overlaps=N, N > 0: slow frames cost captures).
# score_again / score_final / score_alert / score_short / score_decide: see the comments at the functions below.
# SCORECHECK_HOLD=0 (default) = report-only: the verdict is a note, never a hold; SCORECHECK_HOLD=1 = holding.
# score_judged <pak sha256> <verdict> [<waiting>]   exit 0 when the client need not play the match: the headless server has judged exactly this pak PASS, WEAK or DOOR (batch59/auto/phase3.list:
#                               pass|weak|door), or has none yet but this exact checksum is in the test queue / was pushed to the test runner (<waiting> = 1: its judged match comes, and the
#                               release gate demands it).  Unknown (no verdict, not waiting) and fail verdicts: the client plays.  The client's match is report-only and held the one client slot for about 9 min per map.  One pak in ten (by its checksum, so it
#                               is the same one on every host and every repeat) is played all the same: only crashes and errors of its log count there, which no server sees.
score_judged() {
  case "$2" in pass|weak|door) ;; "") [ "${3:-0}" = 1 ] || return 1;; *) return 1;; esac
  [[ "$1" =~ ^[0-9a-f]{64}$ ]] || return 1
  [ $(( 16#${1:0:6} % 10 )) -ne 0 ]
}
score_wanted() {
  case "${SCORECHECK:-1}" in 0|defer) return 1;; all) return 0;; esac
  case "$1" in FR-*|CTF-*|DM-*) return 0;; *) return 1;; esac
}
# score_deferred <Map>          exit 0 when THIS loop must not run the map's bot match but another loop must
#                               (SCORECHECK=defer: a loop on a GPU where the bot-match client is killed for memory -
#                               host-a's UHD 630): the map gets an entry in batch59/scoreq, which the loops with
#                               SCORECHECK=1|all drain.  Report-only (SCORECHECK_HOLD=0): the map goes READY on its check
#                               verdict (note "bot match: queued ...") and the other loop adds the bot-match result to
#                               the record afterwards (score_note.py: note only).  Holding (SCORECHECK_HOLD=1): the map
#                               stays pending "awaiting the bot match" until the other loop has checked it again.
score_deferred() {
  [ "${SCORECHECK:-1}" = defer ] || return 1
  case "$1" in FR-*|CTF-*|DM-*) return 0;; *) return 1;; esac
}
_score_kv() { printf '%s\n' "$1" | sed -n "s/.*[ ]$2=\\([^ ]*\\).*/\\1/p" | head -1; }
score_retry() {
  case "$1" in
    "SCORE-CHECK OK"*) return 1;;
    "SCORE-CHECK FAIL"*) ov=$(_score_kv "$1" overlaps); [ "${ov:-0}" -gt 0 ] 2>/dev/null;;
    *) return 0;;
  esac
}
score_stuck() { case "$1" in "SCORE-CHECK FAIL attackers never leave their start"*|"SCORE-CHECK FAIL nobody moves"*) return 0;; *) return 1;; esac; }
# score_lateflag <gate line>    exit 0 for "SCORE-CHECK NOTJUDGED flag-late ..." (Flag Run: the flag spawner's
#                               InitialSpawnDelay let the match start without a flag; squads get it from round 2 on)
# score_env <gate line>         prints the environment of the NEXT run: after a flag-late line the match is played over
#                               two rounds ("SCORE_SECS=540 SCORE_STEP=600": same command-string length as 240 / 300);
#                               nothing otherwise.  A flag-late line of such a long run is final (no third round).
score_lateflag() { case "$1" in "SCORE-CHECK NOTJUDGED flag-late"*) return 0;; *) return 1;; esac; }
score_env() { score_lateflag "$1" && echo "SCORE_SECS=540 SCORE_STEP=600"; return 0; }
# score_again <try number> <stuck runs so far, this one included> <gate line>
#                               exit 0 when the match is run once more.  A "stuck" run (attackers never leave their
#                               start / nobody moves: FR-Aquarium did that in 2 of 7 matches, old and new pak alike) is
#                               repeated once; a run without a verdict or a FAIL under GPU overlap is repeated once
#                               (score_retry), and once more when a stuck run still waits for its repeat.  Never more
#                               than 3 runs.
score_again() {
  local try="$1" stuckn="$2" l="$3"
  [ "$try" -lt 3 ] || return 1
  if score_lateflag "$l"; then [ "$(_score_kv "$l" secs)" -lt 500 ] 2>/dev/null; return; fi
  if score_stuck "$l"; then [ "$stuckn" -lt 2 ]; return; fi
  score_retry "$l" && { [ "$try" -lt 2 ] || [ "$stuckn" -gt 0 ]; }
}
# score_final <last gate line> <stuck runs>
#                               prints the gate line the decision is taken on: the last one; when the stuck run REPEATED
#                               (2 stuck runs, the last among them) its reason becomes "attackers never leave their start
#                               (repeated)" / "nobody moves (repeated)" - the checker then also writes a line to
#                               batch59/score_alerts.tsv (score_alert exits 0).
score_final() {
  local l="$1" stuckn="$2"
  if score_stuck "$l" && [ "$stuckn" -ge 2 ]; then printf '%s\n' "$l" | sed -E 's/^(SCORE-CHECK FAIL (attackers never leave their start|nobody moves)) \(/\1 (repeated) (/'
  else printf '%s\n' "$l"; fi
}
score_alert() { case "$1" in "SCORE-CHECK FAIL attackers never leave their start (repeated)"*|"SCORE-CHECK FAIL nobody moves (repeated)"*) return 0;; *) return 1;; esac; }
# score_short <gate line>       the verdict in the form the record note and the results column carry:
#                               "OK captures=N" | "OK route=yes" | "OK kills=N" (DM) | "FAIL <reason>" | "NOTJUDGED <why>"
score_short() {
  local l="$1" why
  case "$l" in
    "SCORE-CHECK OK route=yes"*) echo "OK route=yes";;
    "SCORE-CHECK OK"*) case "$(_score_kv "$l" type)" in DM) echo "OK kills=$(_score_kv "$l" kills)";; *) echo "OK captures=$(_score_kv "$l" captures)";; esac;;
    "SCORE-CHECK FAIL"*) printf 'FAIL %s\n' "$(printf '%s\n' "${l#SCORE-CHECK FAIL }" | sed -E 's/ captures=.*//; s/ map=.*//; s/^((attackers never leave their start|nobody moves)( \(repeated\))?) \(.*/\1/' | cut -c1-160)";;
    *) why=${l#SCORE-CHECK NA }; why=${why#SCORE-CHECK NOTJUDGED }; why=$(printf '%s\n' "$why" | sed 's/; cut-short match said:.*//; s/ captures=.*//; s/ map=.*//' | cut -c1-160); printf 'NOTJUDGED %s\n' "${why:-the gate printed no line}";;
  esac
}
# score_decide <gate line> <accept reason>      prints "<hold|note>\t<text>"
#   SCORECHECK_HOLD=0 (default, REPORT-ONLY: coordinator 2026-12-25 - the verdict is shown, nav / objective repairs keep
#   shipping; to become holding once "carrier never routed" is understood and fixed):
#     always  note  "bot match: <score_short> (kills=N path=P/G[ overlaps=N][; accepted: <reason>])"   never a hold
#   SCORECHECK_HOLD=1 (HOLDING):
#     OK                        note  "bot match: OK ... (...)"                          -> goes into the ready note
#     FAIL, no acceptance       hold  "bot match: FAIL <why> (...)"                      -> the map stays pending
#     FAIL, accepted            note  "bot match: FAIL <why> (...; accepted: <reason>)"  claims/<Map>/acceptscore, first line
#     NA / NOTJUDGED / nothing  hold  "bot match: NOTJUDGED <why>"                       silence is not a pass
#     NA / nothing, accepted    note  "bot match: NOTJUDGED <why> (accepted: <reason>)"
score_decide() {
  local l="$1" acc="$2" sh sum ov k=note
  sh=$(score_short "$l")
  case "$sh" in
    NOTJUDGED*) sum="";;
    *) sum="kills=$(_score_kv "$l" kills) path=$(_score_kv "$l" path_goals)/$(_score_kv "$l" goals)"; ov=$(_score_kv "$l" overlaps); [ "${ov:-0}" -gt 0 ] 2>/dev/null && sum="$sum overlaps=$ov"
       case "$l" in *"killed=yes"*) sum="$sum, client killed before the end";; esac;;
  esac
  case "$sh" in OK*) ;; *) if [ -n "$acc" ]; then sum="${sum:+$sum; }accepted: $acc"; elif [ "${SCORECHECK_HOLD:-0}" = 1 ]; then k=hold; fi;; esac
  printf '%s\tbot match: %s%s\n' "$k" "$sh" "${sum:+ ($sum)}"
}
# score_queued_note             the note of a map that went ready on a loop with SCORECHECK=defer in report-only mode
score_queued_note() { echo "bot match: queued (runs on another check host)"; }
