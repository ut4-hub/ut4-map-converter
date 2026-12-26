#!/usr/bin/env bash
# blitz_gates.sh <MapName>
#
# BLITZ MAP ACCEPTANCE-GATE SUITE driver.  Runs the in-editor static gates
# (blitz_gates_editor.py, ticking editor / live physics), the behavioural
# bot-carry harness (blitz_gate10_botmatch.py, best-effort / soft), then the
# offline aggregator (blitz_gates.py) which folds in the collision-QA verdict
# (G4/G5) and completeness (G8) and cook log (G9) and writes the per-map verdict
# + <Map>-blitz_gates.json.
#
# READ-ONLY: the editor gate loads the umap and never saves it, so this is safe
# to run against a map another session is editing.
#
# Called as a leg by convert_map.sh; can also be run standalone on any already-
# converted map.  Never aborts the batch: emits a verdict, exit code is advisory.
set -uo pipefail
W=${MAPPORT_WORKDIR:-${MAPPORT_WORK:?set MAPPORT_WORKDIR (or source mapport_env.sh)}}
GATES_DIR=${MAPPORT_GATES_DIR:-$W/gates}
MAP="${1:?usage: blitz_gates.sh <MapName>}"
export MAPPORT_OUTPKG="/Game/RecoveredMaps/$MAP"
export MAPPORT_JSON="${MAPPORT_JSON:-$W/$MAP-actors.json}"
export MAPPORT_WORKDIR="$W"

if [ "${MAPPORT_GATES_SKIP_EDITOR:-0}" = 1 ]; then
echo "=== [BG1] in-editor static gates: SKIPPED, the result file $MAP-blitz_gates_static.json is newer than the level"
else
echo "=== [BG1] in-editor static gates (G1/G2/G3/G6/G7) -- ticking editor, read-only"
MAPPORT_GATES_OUT="$W/$MAP-blitz_gates_static.json" \
MAPPORT_MAINLOOP=1 \
MAPPORT_STATUS="$W/${MAP}_blitzgates.txt" \
  bash "$W/run_editor_mainloop.sh" "$GATES_DIR/blitz_gates_editor.py" \
       "$W/${MAP}_blitzgates.log" "$W/${MAP}_blitzgates.txt"
grep -q "^done" "$W/${MAP}_blitzgates.txt" 2>/dev/null \
  || echo "  NOT-RUN: static-gate editor run produced no done marker (gates -> COULD-NOT-VERIFY); the step is recorded as not run and the build ends as TROUBLE"
fi

echo "=== [BG2] behavioural bot flag-carry (G10) -- soft, best-effort"
# Deferred to COULD-NOT-VERIFY unless MAPPORT_G10_SERVER points at a cooked-build
# headless gate-server (see blitz_gate10_botmatch.py).
MAPPORT_GATES_OUT="$W/$MAP-blitz_gate10.json" \
  python3 "$GATES_DIR/blitz_gate10_botmatch.py" "$MAP" || true

echo "=== [BG3] aggregate -> $MAP-blitz_gates.json + verdict"
python3 "$GATES_DIR/blitz_gates.py" "$MAP" --workdir "$W" \
        --recovered "${MAPPORT_RECOVERED:?set MAPPORT_RECOVERED (or source mapport_env.sh)}/$MAP" || true
