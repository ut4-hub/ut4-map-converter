# batch59_score_decide.sh: source it.  Decision logic of the bot-match finding in batch59_check.sh (pure shell, no client;
# `bash test_score_decide.sh`).  The gate itself is batch59_score_check.sh (one line "SCORE-CHECK OK|FAIL|NA ...").
#
# score_wanted <Map>            exit 0 when the map gets a bot match.  SCORECHECK=1 (default): Flag Run, CTF and DM maps
#                               (name prefix FR- / CTF- / DM-, as the gate itself types a map); SCORECHECK=0: none;
#                               SCORECHECK=all: every map (the gate plays anything else as DM); SCORECHECK=defer: none
#                               here (see score_deferred).
# score_retry <gate line>       exit 0 when the run should be repeated once: it gave no verdict (NA / no line), or a FAIL
#                               while another client ran on the GPU (overlaps=N, N > 0: slow frames cost captures).
# score_decide <gate line> <accept reason>
#                               prints "<hold|note|none>\t<text>":
#     OK                        note  "bot match OK (captures=N kills=N ...)"            -> goes into the ready note
#     FAIL, no acceptance       hold  "bot match FAIL: <why> (...)"                      -> the map stays pending
#     FAIL, accepted            note  "bot match FAIL accepted: <reason> (<why>)"        claims/<Map>/acceptscore, first line
#     NA / NOTJUDGED / nothing  hold  "bot match not judged: <why>"                      silence is not a pass
#     NA / nothing, accepted    note  "bot match not judged, accepted: <reason>"
score_wanted() {
  case "${SCORECHECK:-1}" in 0|defer) return 1;; all) return 0;; esac
  case "$1" in FR-*|CTF-*|DM-*) return 0;; *) return 1;; esac
}
# score_deferred <Map>          exit 0 when THIS loop must not run the map's bot match but another loop must
#                               (SCORECHECK=defer: a loop on a GPU where the bot-match client is killed for memory -
#                               node3's UHD 630): after a passed check the map stays pending "awaiting the bot match"
#                               and gets an entry in batch59/scoreq, which the loops with SCORECHECK=1|all drain.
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
score_decide() {
  local l="$1" acc="$2" why sum
  sum="captures=$(_score_kv "$l" captures) kills=$(_score_kv "$l" kills) path_goals=$(_score_kv "$l" path_goals)/$(_score_kv "$l" goals) overlaps=$(_score_kv "$l" overlaps)"
  case "$l" in
    "SCORE-CHECK OK"*)
      case "$l" in *"killed=yes"*) sum="$sum, client killed before the end";; esac
      printf 'note\tbot match OK (%s)\n' "$sum";;
    "SCORE-CHECK FAIL"*)
      why=$(printf '%s\n' "${l#SCORE-CHECK FAIL }" | sed 's/ captures=.*//; s/ map=.*//' | cut -c1-160)
      if [ -n "$acc" ]; then printf 'note\tbot match FAIL accepted: %s (%s)\n' "$acc" "$why"
      else printf 'hold\tbot match FAIL: %s (%s)\n' "$why" "$sum"; fi;;
    *)
      why=${l#SCORE-CHECK NA }; why=${why#SCORE-CHECK NOTJUDGED }; why=$(printf '%s\n' "$why" | sed 's/; cut-short match said:.*//; s/ map=.*//' | cut -c1-160); why=${why:-the gate printed no line}
      if [ -n "$acc" ]; then printf 'note\tbot match not judged, accepted: %s\n' "$acc"
      else printf 'hold\tbot match not judged: %s\n' "$why"; fi;;
  esac
}
