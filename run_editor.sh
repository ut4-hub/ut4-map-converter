#!/usr/bin/env bash
# Run a python script inside the UE5.8 UT editor headless (nixtop, ue56-build:cook).
# usage: run_editor.sh /mnt/vms/work-mapport/SCRIPT.py  [logfile]
set -u
UE=$HOME/workspace/ue58
E=$HOME/workspace/ut4editor/extracted/UnrealTournamentEditor/UnrealTournament/Content
SCRIPT="$1"
LOG="${2:-/mnt/vms/work-mapport/run_editor.log}"
docker rm -f ut4-mapport >/dev/null 2>&1
docker run --rm --name ${MAPPORT_DOCKER_NAME:-ut4-mapport} --network host \
  -v "$UE:/ue" -v "$E:/ue/UnrealTournament/Content" \
  -v /mnt/vms:/mnt/vms \
  -v "$HOME/workspace/ue58-home:/uehome" -w /ue -u 1000:1000 -e HOME=/uehome \
  --env-file <(env | grep "^MAPPORT_" || true) \
  ue56-build:cook \
  ./UnrealTournament/Binaries/Linux/UnrealTournamentEditor-Cmd \
    /ue/UnrealTournament/UnrealTournament.uproject -run=pythonscript -script="$SCRIPT" \
    -nullrhi -unattended -nopause -nosplash -stdout -NoLogTimes \
  > "$LOG" 2>&1
echo "rc=$? log=$LOG"
