#!/usr/bin/env bash
# Run a python script inside the UE5.8 UT editor headless (one-shot
# -run=pythonscript commandlet) in the editor docker image.
# usage: run_editor.sh SCRIPT.py [logfile]
# Host paths / image / memory cap come from mapport_env.sh (env-overridable).
set -u
. "$(dirname "$(readlink -f "$0")")/mapport_env.sh"
SCRIPT="$1"
LOG="${2:-$MAPPORT_WORK/run_editor.log}"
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
  cp "$LOG" "$LOG.killed" 2>/dev/null; MAPPORT_MEM="${FINISH_BAKE_MEM:-${MAPPORT_BAKE_MEM:-$MAPPORT_MEM}}"; echo "  second try with $MAPPORT_MEM" >&2; launch; rc=$?
  [ $rc -eq 143 ] || [ $rc -eq 137 ] && echo "KILLED-LOWMEM again rc=$rc: $SCRIPT" >&2
fi
echo "rc=$rc log=$LOG"
