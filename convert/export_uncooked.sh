#!/usr/bin/env bash
# export_uncooked.sh <MapName> </Game/package/path> [source umap file] [-- mapsrc.py export args]
# Real UNCOOKED source -> mapsrc v1.  The editor is only a READER here:
#   editor_export_t3d.py  load the umap headless, export T3D (actors, components,
#                         non-default properties, BSP source brushes + polygons)
#   t3d_to_dump.py        T3D -> dump-shaped export list        (pure python)
#   mapsrc.py export      -> $MAPPORT_DATA/mapsrc-src/<Map>/     origin=uncooked-source
# The package must be loadable from the editor content tree ($MAPPORT_CONTENT).
set -euo pipefail
HERE="$(cd "$(dirname "$(readlink -f "$0")")" && pwd)"
. "$HERE/mapport_env.sh"
MAP="${1:?usage: export_uncooked.sh <MapName> </Game/pkg> [umap]}"; PKG="${2:?package path}"; UMAP="${3:-}"
shift $(( $# < 3 ? $# : 3 )); [ "${1:-}" = "--" ] && shift
W=$MAPPORT_WORK; U=$MAPPORT_DATA/uncooked; X=$MAPPORT_DATA/extract-src/$MAP; O=$MAPPORT_DATA/mapsrc-src
mkdir -p "$U" "$O"
MAPPORT_ORACLE_MAP="$PKG" MAPPORT_T3D_OUT="$U/$MAP.t3d" MAPPORT_STATUS="$U/$MAP.t3d.status" \
  MAPPORT_DOCKER_NAME="ut4-t3dexp-$$" bash "$W/run_editor.sh" "$W/editor_export_t3d.py" "$U/$MAP.t3dexp.log" >/dev/null
grep -q "^done" "$U/$MAP.t3d.status" && [ -s "$U/$MAP.t3d" ] || { echo "FAIL $MAP: T3D export (see $U/$MAP.t3dexp.log)"; exit 3; }
python3 "$HERE/t3d_to_dump.py" "$U/$MAP.t3d" "$X" ${UMAP:+--source-umap "$UMAP"}
python3 "$HERE/mapsrc.py" export "$X" "$O" --name "$MAP" --origin uncooked-source "$@"
python3 "$HERE/mapsrc.py" verify "$X/actors.json" "$O/$MAP" "$O/$MAP/bundle" --record
