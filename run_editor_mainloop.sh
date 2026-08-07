#!/usr/bin/env bash
# Run a python script inside the UE5.8 UT editor with a TICKING MAIN LOOP
# (full editor under nullrhi, NOT the pythonscript commandlet). Needed for
# anything requiring editor ticks - e.g. the async navmesh build that
# produces UT's node graph (TAB minimap + bot pathing).
# The script must save its work and call unreal.SystemLibrary.quit_editor().
# usage: run_editor_mainloop.sh SCRIPT.py [logfile] [statusfile]
set -u
UE=$HOME/workspace/ue58
E=$HOME/workspace/ut4editor/extracted/UnrealTournamentEditor/UnrealTournament/Content
SCRIPT="$1"
LOG="${2:-/mnt/vms/work-mapport/run_editor_mainloop.log}"
STATUS="${3:-${MAPPORT_STATUS:-/mnt/vms/work-mapport/mainloop_status.txt}}"
docker rm -f ut4-mapport-loop >/dev/null 2>&1
timeout 1800 docker run --rm --name ${MAPPORT_DOCKER_NAME:-ut4-mapport-loop} --network host \
  -v "$UE:/ue" -v "$E:/ue/UnrealTournament/Content" \
  -v /mnt/vms:/mnt/vms \
  -v "$HOME/workspace/ue58-home:/uehome" -w /ue -u 1000:1000 -e HOME=/uehome \
  --env-file <(env | grep "^MAPPORT_" || true) \
  -e MAPPORT_STATUS="$STATUS" \
  ue56-build:cook \
  ./UnrealTournament/Binaries/Linux/UnrealTournamentEditor-Cmd \
    /ue/UnrealTournament/UnrealTournament.uproject \
    -nullrhi -unattended -nopause -nosplash -stdout -NoLogTimes \
    -ExecCmds="py $SCRIPT" ${MAPPORT_EDITOR_ARGS:-} \
  > "$LOG" 2>&1
echo "rc=$? log=$LOG"
