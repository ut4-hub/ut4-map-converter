#!/usr/bin/env bash
# Run a python script inside the UE5.8 UT editor headless (one-shot
# -run=pythonscript commandlet) in the editor docker image.
# usage: run_editor.sh SCRIPT.py [logfile]
# Host paths / image / memory cap come from mapport_env.sh (env-overridable).
set -u
. "$(dirname "$(readlink -f "$0")")/mapport_env.sh"
SCRIPT="$1"
LOG="${2:-$MAPPORT_WORK/run_editor.log}"
mapport_docker "${MAPPORT_DOCKER_NAME:-ut4-mapport}" \
  ./UnrealTournament/Binaries/Linux/UnrealTournamentEditor-Cmd \
    /ue/UnrealTournament/UnrealTournament.uproject -run=pythonscript -script="$SCRIPT" \
    -nullrhi -unattended -nopause -nosplash -stdout -NoLogTimes ${MAPPORT_EDITOR_ARGS:-} \
  > "$LOG" 2>&1
echo "rc=$? log=$LOG"
