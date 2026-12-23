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
timeout "${MAPPORT_MAINLOOP_TIMEOUT:-1800}" bash -c "$(declare -f mapport_docker); mapport_docker \"\$@\"" _ \
  "$MAPPORT_DOCKER_NAME" \
  ./UnrealTournament/Binaries/Linux/UnrealTournamentEditor-Cmd \
    /ue/UnrealTournament/UnrealTournament.uproject \
    -nullrhi -unattended -nopause -nosplash -stdout -NoLogTimes \
    -ExecCmds="py $SCRIPT" ${MAPPORT_EDITOR_ARGS:-} \
  > "$LOG" 2>&1
rc=$?
[ $rc -eq 124 ] && docker rm -f "$MAPPORT_DOCKER_NAME" >/dev/null 2>&1
echo "rc=$rc log=$LOG"
