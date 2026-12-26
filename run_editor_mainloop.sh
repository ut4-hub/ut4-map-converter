#!/usr/bin/env bash
# Run a python script inside the UE5.8 UT editor with a TICKING MAIN LOOP
# (full editor under nullrhi, NOT the pythonscript commandlet). Needed for
# anything requiring editor ticks - e.g. the async navmesh build that
# produces UT's node graph (TAB minimap + bot pathing).
# The script must save its work and call unreal.SystemLibrary.quit_editor().
# usage: run_editor_mainloop.sh SCRIPT.py [logfile] [statusfile]
# Host paths / image / memory cap come from mapport_env.sh (env-overridable).
set -u
. "$(dirname "$(readlink -f "$0")")/mapport_env.sh"
SCRIPT="$1"
LOG="${2:-$MAPPORT_WORK/run_editor_mainloop.log}"
export MAPPORT_STATUS="${3:-${MAPPORT_STATUS:-$MAPPORT_WORK/mainloop_status.txt}}"
MAPPORT_DOCKER_NAME="${MAPPORT_DOCKER_NAME:-ut4-mapport-loop}"
# a map with a big landscape needs more than the lane cap for the nav build (the caller sets MAPPORT_NAV_MEM from the landscape leg's triangle counts)
if [ -n "${MAPPORT_NAV_MEM:-}" ]; then
  # never more than the host has free now (6 GB stay), and never below the lane's own cap
  _nm="${MAPPORT_NAV_MEM%[gG]}"; _lm="${MAPPORT_MEM%[gG]}"
  _av0=$(( $(awk '/^MemAvailable/{print $2}' "${MAPPORT_MEMINFO:-/proc/meminfo}" 2>/dev/null || echo 0) / 1048576 - 6 ))
  case "$_nm$_lm" in *[!0-9]*|'') ;; *) [ "$_av0" -gt 0 ] && [ "$_nm" -gt "$_av0" ] && _nm=$_av0; [ "$_nm" -lt "$_lm" ] && _nm=$_lm; MAPPORT_MEM="${_nm}g";; esac
fi
# the child shell gets ALL functions (mapport_docker calls others of mapport_env.sh; with only itself handed over the memory gate refused every start, 2026-12-26)
# and the gate script by path (BASH_SOURCE is empty there)
STEP=$(basename "$SCRIPT" .py); export MAPPORT_NOTRUN_STEP="$STEP"; notrun_clear "$STEP"
_m0=$(stat -c %y "$MAPPORT_STATUS" 2>/dev/null || true)
export MAPPORT_MEMGATE_PY="${MAPPORT_MEMGATE_PY:-$(dirname "$(readlink -f "$0")")/mem_gate.py}"
launch() {
  mapport_wait_mem || true
  timeout "${MAPPORT_MAINLOOP_TIMEOUT:-1800}" bash -c "$(declare -f); mapport_docker \"\$@\"" _ \
    "$MAPPORT_DOCKER_NAME" \
    ./UnrealTournament/Binaries/Linux/UnrealTournamentEditor-Cmd \
      /ue/UnrealTournament/UnrealTournament.uproject \
      -nullrhi -unattended -nopause -nosplash -stdout -NoLogTimes \
      -ExecCmds="py $SCRIPT" ${MAPPORT_EDITOR_ARGS:-} \
    > "$LOG" 2>&1
}
# A script that finishes calls quit_editor(), which ALSO exits 143 here, so a
# kill is told apart by the host OOM killer's own journal line, not the code.
killed_lowmem() {
  grep -aqE "quitting|^done" "$MAPPORT_STATUS" 2>/dev/null && return 1
  [ "$1" -eq 143 ] || [ "$1" -eq 137 ]
}
launch; rc=$?
if killed_lowmem $rc; then
  echo "KILLED-LOWMEM rc=$rc (no quit marker in $MAPPORT_STATUS) - retrying once: $SCRIPT" >&2
  cp "$LOG" "$LOG.killed" 2>/dev/null
  # an out-of-memory kill is never "infra, try again with the same cap" (FR-U-Party / Decimatus-Beta005W: the nav build killed at 8 GB five times): the second try
  # gets at least twice the killed cap, or the lane's big cap when that is higher, never more than the host has free (6 GB stay); same rule as run_editor.sh
  _gb() { local v="${1%[gG]}"; case "$v" in ''|*[!0-9]*) echo 0;; *) echo "$v";; esac; }
  _was=$(_gb "$MAPPORT_MEM"); _big=$(_gb "${FINISH_BAKE_MEM:-${MAPPORT_BAKE_MEM:-}}"); _next=$(( _was * 2 ))
  [ $_next -lt 16 ] && _next=16
  [ $_big -gt $_next ] && _next=$_big
  [ $_next -le $_was ] && _next=$(( _was + 8 ))
  _av=$(( $(awk '/^MemAvailable/{print $2}' "${MAPPORT_MEMINFO:-/proc/meminfo}" 2>/dev/null || echo 0) / 1048576 - 6 ))
  [ $_av -gt 0 ] && [ $_next -gt $_av ] && _next=$(( _av > _was ? _av : _was ))
  MAPPORT_MEM="${_next}g"; echo "  second try with $MAPPORT_MEM (was ${_was}g killed: a bigger cap, not infra)" >&2
  launch; rc=$?
  if killed_lowmem $rc; then
    echo "KILLED-LOWMEM again rc=$rc: $SCRIPT" >&2
    # said as what it is: the step was cut off by the memory cap, nothing is known about the result (never "the map has no path nodes")
    echo "NOT-CHECKED memory: $(basename "$SCRIPT") killed at ${_was}g and again at ${_next}g" >> "$MAPPORT_STATUS"
  fi
fi
# the container runs under the per-worker name (mapport_docker appends -w<id>); without the suffix a timed-out editor that
# hangs in its exit stayed up for hours at 200% CPU (FR-CanyonWIP4's nav leg, twice)
[ $rc -eq 124 ] && docker rm -f "$MAPPORT_DOCKER_NAME${MAPPORT_WORKER_ID:+-w$MAPPORT_WORKER_ID}" >/dev/null 2>&1
notrun_finish "$STEP" "$MAPPORT_STATUS" "$_m0" "$rc"
echo "rc=$rc log=$LOG"
