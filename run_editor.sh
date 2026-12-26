#!/usr/bin/env bash
# Run a python script inside the UE5.8 UT editor headless (one-shot
# -run=pythonscript commandlet) in the editor docker image.
# usage: run_editor.sh SCRIPT.py [logfile]
# Host paths / image / memory cap come from mapport_env.sh (env-overridable).
set -u
. "$(dirname "$(readlink -f "$0")")/mapport_env.sh"
SCRIPT="$1"
LOG="${2:-$MAPPORT_WORK/run_editor.log}"
# a step that did not run is never DONE: the start is recorded (notrun.py); a refusal or a missing done marker leaves a line, a successful run removes it
STEP=$(basename "$SCRIPT" .py); export MAPPORT_NOTRUN_STEP="$STEP"; notrun_clear "$STEP"
_m0=""; [ -n "${MAPPORT_STATUS:-}" ] && _m0=$(stat -c %y "$MAPPORT_STATUS" 2>/dev/null || true)
launch() {
  mapport_wait_mem || true
  mapport_docker "${MAPPORT_DOCKER_NAME:-ut4-mapport}" \
    ./UnrealTournament/Binaries/Linux/UnrealTournamentEditor-Cmd \
      /ue/UnrealTournament/UnrealTournament.uproject -run=pythonscript -script="$SCRIPT" \
      -nullrhi -unattended -nopause -nosplash -stdout -NoLogTimes ${MAPPORT_EDITOR_ARGS:-} \
    > "$LOG" 2>&1
}
launch; rc=$?
if [ $rc -eq 143 ] || [ $rc -eq 137 ]; then
  echo "KILLED-LOWMEM rc=$rc (host OOM killer) - retrying once: $SCRIPT" >&2
  # the same cap would kill it again (FR-TheObservatory: a landscape of 297 components at 8 GB): the second try gets the light bake's cap
  # An out-of-memory kill is never "infra, try again with the same cap": the second try gets at least twice the cap that was killed (landscape
  # leg: at least 24 g, FR-TheObservatory needed about 18 g with 12 blocks), or the lane's big cap when that is higher.
  cp "$LOG" "$LOG.killed" 2>/dev/null
  _gb() { local v="${1%[gG]}"; case "$v" in ''|*[!0-9]*) echo 0;; *) echo "$v";; esac; }
  _was=$(_gb "$MAPPORT_MEM"); _big=$(_gb "${FINISH_BAKE_MEM:-${MAPPORT_BAKE_MEM:-}}"); _next=$(( _was * 2 ))
  case "$SCRIPT" in *landscape*) [ $_next -lt 24 ] && _next=24;; esac
  [ $_big -gt $_next ] && _next=$_big
  [ $_next -le $_was ] && _next=$(( _was + 8 ))
  # never more than the host has free now (6 GB stay for the rest); a try that cannot get more than the killed one is still made, at that cap, and fails for the lane to judge
  _av=$(( $(awk '/^MemAvailable/{print $2}' "${MAPPORT_MEMINFO:-/proc/meminfo}" 2>/dev/null || echo 0) / 1048576 - 6 ))
  [ $_av -gt 0 ] && [ $_next -gt $_av ] && _next=$(( _av > _was ? _av : _was ))
  MAPPORT_MEM="${_next}g"; echo "  second try with $MAPPORT_MEM (was ${_was}g killed by the host's out-of-memory killer: not infra, a bigger cap)" >&2; launch; rc=$?
  [ $rc -eq 143 ] || [ $rc -eq 137 ] && echo "KILLED-LOWMEM again rc=$rc: $SCRIPT" >&2
fi
notrun_finish "$STEP" "${MAPPORT_STATUS:-}" "$_m0" "$rc"
echo "rc=$rc log=$LOG"
