#!/usr/bin/env bash
# Isolated validation of the stair/reach collision auto-patch (fix/stair-reachability).
#
# Runs, for one already-recovered map, the exact 15.5 -> 15.6b -> re-verify loop
# against the SHARED editor project, printing before/after collision-QA counts.
#
# SAFETY: this loads the shared UE project, so run it ONLY when the 124-map batch
# is NOT using the editor (batch finished, or a coordinated pause) - a second
# nullrhi editor needs ~5-8 GB and nixtop has no swap.  It uses a UNIQUE docker
# container name so it can never `docker rm -f` the batch's container.  It reads
# support files (basepak list, truth415, actors dump) read-only from $W.
#
# usage: MAPPORT_COLLISION_SOFT=1 ./validate_stairfix.sh FR-Aquarium
set -u
MAP="${1:?usage: validate_stairfix.sh <MapName>}"
W="${MAPPORT_WORKDIR:-/mnt/vms/work-mapport}"          # support data (read-only)
C="$(cd "$(dirname "$0")" && pwd)"                     # this branch clone (scripts)
OUT="${VALIDATE_OUT:-/mnt/vms/stairfix-validate}"
mkdir -p "$OUT"
export MAPPORT_DOCKER_NAME="ut4-stairfix-$$"           # never collide with the batch
PKG="/Game/RecoveredMaps/$MAP"

qa () { # $1=tag
  MAPPORT_OUTPKG="$PKG" \
  MAPPORT_JSON="$W/$MAP-actors.json" \
  MAPPORT_BASEPAK_LIST="$W/basepak-mac.list" \
  MAPPORT_TRUTH_DIR="$W/truth415/$MAP" \
  MAPPORT_MAINLOOP=1 MAPPORT_STATUS="$OUT/${MAP}_cqa_$1.txt" \
    bash "$C/run_editor_mainloop.sh" "$C/collision_qa.py" \
      "$OUT/${MAP}_cqa_$1.log" "$OUT/${MAP}_cqa_$1.txt"
}

echo "### [$MAP] collision QA BEFORE"
qa before
grep -E "QA-COLLISION:" "$OUT/${MAP}_cqa_before.txt" || echo "(no verdict - check log)"

echo "### [$MAP] patch stairs + reach"
MAPPORT_OUTPKG="$PKG" MAPPORT_CQA_STATUS="$OUT/${MAP}_cqa_before.txt" \
  MAPPORT_STATUS="$OUT/${MAP}_patchsr.txt" \
  bash "$C/run_editor.sh" "$C/patch_stairreach.py" "$OUT/${MAP}_patchsr.log"
echo "--- patch summary:"; grep -E "STAIR-RAMP|STAIR .*cap|REACH-RAMP|REACH-WALL|stairs:|reach:|parsed" "$OUT/${MAP}_patchsr.txt" || true

echo "### [$MAP] collision QA AFTER"
qa after
grep -E "QA-COLLISION:" "$OUT/${MAP}_cqa_after.txt" || echo "(no verdict - check log)"

echo
echo "==================== BEFORE / AFTER ===================="
echo "BEFORE: $(grep -E 'QA-COLLISION:' "$OUT/${MAP}_cqa_before.txt")"
echo "AFTER : $(grep -E 'QA-COLLISION:' "$OUT/${MAP}_cqa_after.txt")"
