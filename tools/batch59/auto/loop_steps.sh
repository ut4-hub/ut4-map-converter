#!/usr/bin/env bash
# loop_steps.sh <Map> <build host ssh target> <build host mapport dir> <BH_LOCAL 0|1>
# Called by batch59_check.sh (detached, once per claimed pak; the check loop does not wait for it): the two loop steps for the CURRENT pak of the map, with no agent alive.
#   1. cc_admit.sh   the player-collision row (and, for an FR- map, the WAIT-build-cache hold and the phase 3 rows);  a CTF/DM map: the row only (CCA_ROW_ONLY=1)
#   2. gate_rerun.py the gates of the pak, the result file only (no hold is ever changed by it)
# Safe by construction: one run at a time on this host (flock); each step has a time limit; any failure, timeout or unreachable host = ONE "TROUBLE" line in the log, then exit 0;
# a pak (map + sha256) that was handled is noted in <work-mapport>/batch59/loop_steps.tsv on the build host and is not handled again, also after a restart; "later" (the hand-off of
# the pak's level is not visible yet) is not noted and is tried again at the next claim.  Blitz paks come first because the check loop's queue order already puts CTF/DM last.
# Env: LOOP_STEPS_LOCK (default /tmp/loop_steps.lock), LOOP_CC_S (600), LOOP_GATE_S (2400), LOOP_GATE_WAIT (120), LOOP_GATE_ENV (extra VAR=value words for the gate step on the build host, tests); nothing here kills a process by name.
M="${1:?map}"; BH="${2:?build host}"; BD="${3:?build dir}"; LOC="${4:-0}"
HERE="$(cd "$(dirname "$0")" && pwd)"; CHK="$(cd "$HERE/.." && pwd)"; W="$BD/work-mapport"; ST="$W/batch59/loop_steps.tsv"
say() { echo "$(date -u +%FT%TZ) loop_steps $M $*"; }
if [ "$LOC" = 1 ]; then bh() { bash -c "$1" < /dev/null; }; else bh() { ssh -n -o BatchMode=yes -o ConnectTimeout=20 "$BH" "$1"; }; fi
TMO=""; command -v timeout >/dev/null 2>&1 && TMO="timeout"
command -v flock >/dev/null 2>&1 && { exec 9> "${LOOP_STEPS_LOCK:-/tmp/loop_steps.lock}"; flock 9; }      # one at a time: later calls wait here, the check loop does not
F=$(bh "sha256sum '$BD/recovered/$M/paks/$M-Recovered-LinuxNoEditor.pak' 2>/dev/null" | cut -c1-64)
[ -n "$F" ] || { say "TROUBLE no pak of this map on the build host (or the host is not reachable): nothing done"; exit 0; }
LV=$(bh "head -c 12 '$BD/recovered/$M/paks/$M-Recovered-LinuxNoEditor.pak.level_sha256' 2>/dev/null")
bh "awk -F'\\t' -v m='$M' -v f='${F:0:12}' -v l='$LV' '\$1==m && \$2==f && \$3==l{h=1} END{exit !h}' '$ST' 2>/dev/null" && { say "already handled for pak ${F:0:12} level ${LV:-none}: nothing to do"; exit 0; }
case "$M" in FR-*) ROWONLY=0;; *) ROWONLY=1;; esac
export CCA_ROW_ONLY=$ROWONLY CCA_CHECK_DIR="$CHK" CCA_TMP="${CCA_TMP:-/tmp/cc_admit_loop}" CCA_REC="$BD/recovered" CCA_W="$W"
if [ "$LOC" = 1 ]; then export CCA_LOCAL=1; else export CCA_CHECK_LOCAL=1 SSH_BATCH="$BH"; fi
out1=$(${TMO:+$TMO ${LOOP_CC_S:-600}} bash "$HERE/cc_admit.sh" "$M" "${F:0:12}" 2>&1); rc1=$?
say "collision step rc=$rc1: $(echo "$out1" | tail -n 3 | tr '\n' '|' | cut -c1-400)"
[ $rc1 = 0 ] || [ $rc1 = 3 ] || say "TROUBLE the collision step failed or timed out (rc $rc1): the pak stays as it is, next pak"
GRC="${LOOP_GATE_ENV:-} GR_TIMEOUT=$(( ${LOOP_GATE_S:-2400} * 9 / 10 )) GR_REC='$BD/recovered' GR_W='$W' GR_ROWS='$W/batch59/gate_rerun.tsv' python3 '$W/auto/gate_rerun.py' '$M' --wait ${LOOP_GATE_WAIT:-120}"
out2=$(if [ "$LOC" = 1 ]; then ${TMO:+$TMO ${LOOP_GATE_S:-2400}} bash -c "$GRC" < /dev/null 2>&1; else ${TMO:+$TMO ${LOOP_GATE_S:-2400}} ssh -n -o BatchMode=yes -o ConnectTimeout=20 "$BH" "$GRC" 2>&1; fi); rc2=$?
say "gate step rc=$rc2: $(echo "$out2" | grep -E '^(RESULT|INSTALLED|NOT INSTALLED|REFUSED|LATER|ALREADY|SAME|TROUBLE)' | tr '\n' '|' | cut -c1-500)"
[ $rc2 = 0 ] || [ $rc2 = 4 ] || [ $rc2 = 1 ] || [ $rc2 = 79 ] || [ $rc2 = 2 ] || say "TROUBLE the gate step failed or timed out (rc $rc2)"
[ $rc2 = 2 ] && say "TROUBLE the gates driver failed, timed out or left no result: not noted, tried again at the next claim"
{ [ $rc2 = 79 ] || [ $rc2 = 2 ]; } && { say "later: the hand-off of this pak's level is not visible yet, tried again at the next claim"; exit 0; }
bh "mkdir -p '$W/batch59'; printf '%s\\t%s\\t%s\\tcc=%s\\tgates=%s\\t%s\\n' '$M' '${F:0:12}' '${LV:-none}' $rc1 $rc2 \"\$(date -u +%FT%TZ)\" >> '$ST'" || say "TROUBLE could not note the pak as handled"
exit 0
