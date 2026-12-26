#!/bin/bash
# probe_lifts.sh <Map>: print the lifts of a built level (scratch copy, read only) -> $OUT/<Map>.lifts.txt
H=$(cd "$(dirname "$(readlink -f "$0")")" && pwd)
cd "${MAPPORT_DATA:-/mnt/nvme/ut4/mapport}" || exit 1
. ./mapport_host.env; . work-mapport/mapport_env.sh
M=${1:?map}; OUT=${BPP_OUT:-$MAPPORT_DATA/bpprops-scratch}
SRCUMAP=$MAPPORT_RECOVERED/$M/$M.umap; DEST=$MAPPORT_CONTENT/RecoveredMaps/_Regress/${M}_bpp.umap; mkdir -p "$(dirname "$DEST")"
cp "$SRCUMAP" "$DEST" || exit 1
for f in ue_compat.py hull_geom.py xform_chain.py; do [ -f "$OUT/$f" ] || cp "$MAPPORT_WORK/$f" "$OUT/"; done
env MAPPORT_MEM=${BPP_MEM:-6g} MAPPORT_DOCKER_NAME=ut4-bpprops-$M MAPPORT_OUTPKG=/Game/RecoveredMaps/_Regress/${M}_bpp MAPPORT_STATUS=$OUT/$M.lifts.st MAPPORT_SCRIPTS=$OUT \
  nice -n 15 bash $MAPPORT_WORK/run_editor.sh $OUT/probe_lifts.py $OUT/$M.lifts.log
grep "LIFTPROBE" $OUT/$M.lifts.log > $OUT/$M.lifts.txt; rm -f "$DEST"; cat $OUT/$M.lifts.txt
