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
launch() {
  mapport_wait_mem || true
  timeout "${MAPPORT_MAINLOOP_TIMEOUT:-1800}" bash -c "$(declare -f mapport_docker); mapport_docker \"\$@\"" _ \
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
  cp "$LOG" "$LOG.killed" 2>/dev/null; launch; rc=$?
  killed_lowmem $rc && echo "KILLED-LOWMEM again rc=$rc: $SCRIPT" >&2
fi
# the container runs under the per-worker name (mapport_docker appends -w<id>); without the suffix a timed-out editor that
# hangs in its exit stayed up for hours at 200% CPU (FR-CanyonWIP4's nav leg, twice)
[ $rc -eq 124 ] && docker rm -f "$MAPPORT_DOCKER_NAME${MAPPORT_WORKER_ID:+-w$MAPPORT_WORKER_ID}" >/dev/null 2>&1
echo "rc=$rc log=$LOG"
