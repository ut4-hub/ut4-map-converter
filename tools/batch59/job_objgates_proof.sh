#!/usr/bin/env bash
# job_objgates_proof.sh <Map>...      (ONE rerun-slot job, READ-ONLY: every map's .umap md5 is logged before/after)
# Runs the objective gates and the rebake-time objective check of an UNINSTALLED copy (dir OGP_DIR, default this script's:
# gates/blitz_gates_editor.py, gates/blitz_gates.py, blitz_objectives.py, fix_blitz_bases.py, objective_check.py) on built
# maps; nothing is written under a live name: outputs in <OGP_DIR>/gp/ (static json, status, aggregate), one line per map in
# <OGP_DIR>/objgates.log:  <utc> <Map> type=<FR|CTF|OTHER> umap=<md5>-><md5> gates: G1:.. G2:.. G3:.. [C1:.. C2:..] | <OBJECTIVE-CHECK line>
set -uo pipefail
HERE="$(cd "$(dirname "$(readlink -f "$0")")" && pwd)"; B=${OGP_DIR:-$HERE}
D=${MAPPORT_DATA_DIR:-$([ "${NAVPASS_REMOTE:-0}" = 1 ] && echo /mnt/nvme/ut4/mapport-w || echo /mnt/nvme/ut4/mapport)}
cd "$D" && . ./mapport_host.env && . ut4-map-converter/mapport_env.sh
export MAPPORT_WORKER_ID=${FINISH_ID:-$([ "${NAVPASS_REMOTE:-0}" = 1 ] && echo 25 || echo 4)}
W=$MAPPORT_WORK; U=$MAPPORT_CONTENT/RecoveredMaps; G=$B/gp; mkdir -p "$G"
for M in "$@"; do
  [ -s "$U/$M.umap" ] || { echo "$(date -u +%FT%TZ) $M no umap on this host" >> "$B/objgates.log"; continue; }
  b=$(md5sum "$U/$M.umap" | cut -c1-12); T=$(python3 "$B/blitz_objectives.py" type "$M" "${OGP_GAMETYPE:-}")
  export MAPPORT_OUTPKG=/Game/RecoveredMaps/$M MAPPORT_JSON=$W/$M-actors.json
  rm -f "$G/$M-blitz_gates_static.json"
  MAPPORT_GATES_OUT=$G/$M-blitz_gates_static.json MAPPORT_MAINLOOP=1 MAPPORT_STATUS=$G/${M}_blitzgates.txt \
    bash "$W/run_editor_mainloop.sh" "$B/gates/blitz_gates_editor.py" "$G/${M}_blitzgates.log" "$G/${M}_blitzgates.txt" > /dev/null 2>&1 < /dev/null
  cp -p "$W/${M}_cqa.txt" "$G/" 2>/dev/null
  python3 "$B/gates/blitz_gates.py" "$M" --workdir "$G" --recovered "$MAPPORT_RECOVERED/$M" > "$G/$M-aggregate.txt" 2>&1
  GS=$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["gate_summary"])' "$G/$M-blitz_gates.json" 2>/dev/null)
  case "$T" in
    FR) MAPPORT_OBJECTIVES_CHECK=1 MAPPORT_STATUS=$G/${M}_objcheck.txt bash "$W/run_editor.sh" "$B/fix_blitz_bases.py" "$G/${M}_objcheck.log" > /dev/null 2>&1 < /dev/null
        OC=$(grep -a '^OBJECTIVE-CHECK' "$G/${M}_objcheck.txt" 2>/dev/null | tail -1);;
    CTF) MAPPORT_STATUS=$G/${M}_objcheck.txt bash "$W/run_editor.sh" "$B/objective_check.py" "$G/${M}_objcheck.log" > /dev/null 2>&1 < /dev/null
        OC=$(grep -a '^OBJECTIVE-CHECK' "$G/${M}_objcheck.txt" 2>/dev/null | tail -1);;
    *) OC="OBJECTIVE-CHECK N/A (not Flag Run)";;
  esac
  echo "$(date -u +%FT%TZ) $M type=$T umap=$b->$(md5sum "$U/$M.umap" | cut -c1-12) gates: ${GS:-none} | ${OC:-no verdict}" >> "$B/objgates.log"
done
echo "$(date -u +%FT%TZ) END $*" >> "$B/objgates.log"
