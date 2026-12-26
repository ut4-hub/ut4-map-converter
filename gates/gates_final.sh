#!/usr/bin/env bash
# gates_final.sh <Map>   the Blitz gates on the FINISHED level and pak: the last step of a build or repair job (rebake.sh) and the one-off catch-up (gates_catchup.sh).
#   - the in-editor static gate (G1/G2/G3/G6/G7) runs when its result file is missing or older than the level in the content tree; a newer result is kept
#   - G8: the census is built again when it is older than the accounting (blitz_gates.py does that itself)
#   - G9: reads the cook log of this map (<Map>_cook_Linux.log); G10 stays a note without a headless server
#   - the aggregate <Map>-blitz_gates.json carries the checksum of the level and of the pak (the release check compares both)
# Exit 0 = the gates ran (their verdict may be HELD: that blocks the release, not the build), 3 = a step did not run (the caller records it: TROUBLE "step not run: blitz-gates").
# Never changes the level, the pak or any release record.
set -uo pipefail
MAP="${1:?usage: gates_final.sh <Map>}"
W=${MAPPORT_WORKDIR:-${MAPPORT_WORK:?set MAPPORT_WORKDIR}}
SCD="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
LV="${MAPPORT_CONTENT:?set MAPPORT_CONTENT}/RecoveredMaps/$MAP.umap"
ST="$W/$MAP-blitz_gates_static.json"
[ -f "$LV" ] || { echo "GATES-FINAL NOT-RUN no level $LV"; exit 3; }
if [ -s "$ST" ] && [ "$ST" -nt "$LV" ] && [ "${MAPPORT_GATES_FORCE:-0}" != 1 ]; then export MAPPORT_GATES_SKIP_EDITOR=1; else unset MAPPORT_GATES_SKIP_EDITOR; fi
export MAPPORT_GATES_DIR="${MAPPORT_GATES_DIR:-$SCD}" MAPPORT_JSON="${MAPPORT_JSON:-$W/$MAP-actors.json}" MAPPORT_NOTRUN_STEP=blitz-gates
OUT=$(bash "$SCD/blitz_gates.sh" "$MAP" 2>&1); echo "$OUT" | sed 's/^/  /'
if [ "${MAPPORT_GATES_SKIP_EDITOR:-0}" != 1 ] && ! grep -aq "^done" "$W/${MAP}_blitzgates.txt" 2>/dev/null; then echo "GATES-FINAL NOT-RUN the static gate editor run ended without its done marker"; exit 3; fi
[ -s "$W/$MAP-blitz_gates.json" ] && [ "$W/$MAP-blitz_gates.json" -nt "$LV" ] || { echo "GATES-FINAL NOT-RUN no fresh $MAP-blitz_gates.json"; exit 3; }
echo "GATES-FINAL $(python3 -c 'import json,sys; r=json.load(open(sys.argv[1])); print(r["verdict"], r["gate_summary"], "level", r.get("level_sha256","none")[:12], "pak", (r.get("pak_sha256") or "none")[:12])' "$W/$MAP-blitz_gates.json")"
exit 0
