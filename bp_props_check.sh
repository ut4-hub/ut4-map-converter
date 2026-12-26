#!/bin/bash
# Read-only check of the author's per-placement Blueprint settings on a built level (bp_props_check.py), optionally with the repair leg.
# usage: bp_props_check.sh <Map> [level.umap]   (default: $MAPPORT_RECOVERED/<Map>/<Map>.umap, else the content copy)
# The level is copied to a scratch name under RecoveredMaps/_Regress, opened in one editor (niced, waits for free memory, 6 GB cap
# by default), the scratch copy is removed at the end.  Without BPP_REPAIR nothing is saved.  Result: $BPP_OUT/<Map>.bpp.txt
# (last line: BP-PROPS-CHECK OK|FAIL).
#   BPP_GAMEPLAY_ONLY=Name,..  with BPP_REPAIR: run import_gameplay.py on the copy for these classes first (twin / repair proof)
#   BPP_BPACTORS=1  with BPP_REPAIR: run restore_bp_actors.py on the copy first (rebuild of plain stand-ins on their stock class)
#   BPP_REPAIR=1  first run restore_bp_props.py on the scratch copy (saves the COPY only; needs $MAPPORT_WORK/<Map>-actors.json),
#                 check, run the leg a second time (idempotence: it must set nothing), check again -> <Map>.bpp2.txt;
#                 BPP_NOSECOND=1 skips that second run; BPP_BEFORE=1 also checks once before the repair -> <Map>.bpp0.txt
H=$(cd "$(dirname "$(readlink -f "$0")")" && pwd)
cd "${MAPPORT_DATA:-/mnt/nvme/ut4/mapport}" || exit 1
. ./mapport_host.env; . work-mapport/mapport_env.sh
M=${1:?map}
OUT=${BPP_OUT:-$MAPPORT_DATA/bpprops-scratch}; mkdir -p "$OUT"
SRCUMAP=${2:-$MAPPORT_RECOVERED/$M/$M.umap}; [ -f "$SRCUMAP" ] || SRCUMAP=$MAPPORT_CONTENT/RecoveredMaps/$M.umap
CFDIR=$MAPPORT_CONTENT/RecoveredMaps/CollFix; CFSTAMP=$OUT/.cfstamp.$$; touch "$CFSTAMP"
DEST=$MAPPORT_CONTENT/RecoveredMaps/_Regress/${M}_bpp.umap; mkdir -p "$(dirname "$DEST")"
cp "$SRCUMAP" "$DEST" || exit 1
[ "$H" = "$OUT" ] || cp "$H"/bp_props_check.py "$H"/restore_bp_props.py "$H"/bp_props.py "$H"/faithful_restore.py "$H"/import_gameplay.py "$H"/collfix.py "$H"/restore_bp_actors.py "$H"/bp_templates.py "$H"/bp_ignore.py "$OUT/" 2>/dev/null
for f in ue_compat.py hull_geom.py xform_chain.py; do [ -f "$H/$f" ] && cp "$H/$f" "$OUT/" || cp "$MAPPORT_WORK/$f" "$OUT/"; done   # the helpers the scripts import (the scratch dir replaces the work dir on the path)
ed() { # script status log [env...]
  s=$1; st=$2; lg=$3; shift 3
  env MAPPORT_MEM=${BPP_MEM:-6g} MAPPORT_DOCKER_NAME=ut4-bpprops-$M MAPPORT_OUTPKG=/Game/RecoveredMaps/_Regress/${M}_bpp \
    MAPPORT_SRC=$MAPPORT_DATA/mapsrc-out/$M/mapsrc/map.json MAPPORT_JSON=${BPP_JSON:-$MAPPORT_WORK/$M-actors.json} MAPPORT_STATUS=$st MAPPORT_SCRIPTS=$OUT "$@" \
    nice -n 15 bash $MAPPORT_WORK/run_editor.sh $OUT/$s $lg
}
if [ "${BPP_REPAIR:-0}" = 1 ]; then
  [ "${BPP_BEFORE:-0}" = 1 ] && ed bp_props_check.py $OUT/$M.bpp0.txt $OUT/$M.bpp0.log
  [ -n "${BPP_GAMEPLAY_ONLY:-}" ] && ed import_gameplay.py $OUT/$M.gp.txt $OUT/$M.gp.log MAPPORT_GAMEPLAY_ONLY="$BPP_GAMEPLAY_ONLY"   # repair of named classes by the gameplay leg first
  [ "${BPP_BPACTORS:-0}" = 1 ] && ed restore_bp_actors.py $OUT/$M.bpa.txt $OUT/$M.bpa.log MAPPORT_BPCLASS_DIRS="$MAPPORT_DATA/mapsrc-out/$M/bundle/other" MAPPORT_BASEPAK_LIST=$MAPPORT_WORK/basepak-mac.list MAPPORT_BPACTORS_JSON=$OUT/$M-bpactors.json MAPPORT_BPACTORS_T3D=$OUT/$M-bpactors.t3d
  ed restore_bp_props.py $OUT/$M.fix1.txt $OUT/$M.fix1.log
  ed bp_props_check.py $OUT/$M.bpp.txt $OUT/$M.bpp.log
  if [ "${BPP_NOSECOND:-0}" != 1 ]; then
    ed restore_bp_props.py $OUT/$M.fix2.txt $OUT/$M.fix2.log
    ed bp_props_check.py $OUT/$M.bpp2.txt $OUT/$M.bpp2.log
  fi
else
  ed bp_props_check.py $OUT/$M.bpp.txt $OUT/$M.bpp.log
fi
if [ "${BPP_COOK:-0}" = 1 ]; then
  # the cook of the repaired scratch copy (what the pak would carry) against the cook the build kept: export counts per class
  # (cooked_pkg.py), plus whether the names of the added components / meshes are in the cooked file.  Output under $OUT, removed afterwards.
  COOKDIR=$OUT/cook-$M; rm -rf "$COOKDIR"; mkdir -p "$COOKDIR"
  mapport_wait_mem || true
  MAPPORT_DOCKER_ARGS="" mapport_docker "ut4-bpprops-cook-${M//[^A-Za-z0-9_.-]/_}" \
    ./UnrealTournament/Binaries/Linux/UnrealTournamentEditor-Cmd /ue/UnrealTournament/UnrealTournament.uproject \
    -run=Cook "-Map=/Game/RecoveredMaps/_Regress/${M}_bpp" -TargetPlatform=Linux -unversioned -noiostore -OutputDir="$COOKDIR" \
    -IgnoreCookErrors -unattended -stdout -NoLogTimes -filemapcachesize=0 \
    "-ini:Engine:[CookSettings]:MemoryMaxUsedPhysical=${MAPPORT_COOK_MAXMB:-4500}" "-ini:Engine:[CookSettings]:MemoryMinFreePhysical=${MAPPORT_COOK_MINFREEMB:-1800}" \
    "-ini:Engine:[CookSettings]:CookProcessCount=1" $MAPPORT_DDC_ARGS > "$OUT/$M.cook.log" 2>&1
  CU=$(find "$COOKDIR" -name "${M}_bpp.umap" | head -1); KU=$(find "$MAPPORT_RECOVERED/$M/cooked" -name "$M.umap" 2>/dev/null | head -1)
  { echo "COOK scratch=$CU kept=$KU"; python3 "$H/cooked_pkg.py" "$CU" > "$OUT/$M.cook.new.txt" 2>&1; [ -n "$KU" ] && python3 "$H/cooked_pkg.py" "$KU" > "$OUT/$M.cook.kept.txt" 2>&1
    diff "$OUT/$M.cook.kept.txt" "$OUT/$M.cook.new.txt"; } > "$OUT/$M.cook.diff.txt" 2>&1
  rm -rf "$COOKDIR"
fi
rm -f "$DEST"
# the repair legs make copies of stock meshes under RecoveredMaps/CollFix of the shared editor tree (collfix.copy_for): the ones THIS run made go again
if [ -n "${CFSTAMP:-}" ] && [ -d "$CFDIR" ]; then find "$CFDIR" -maxdepth 1 -type f -newer "$CFSTAMP" -name "*.uasset" -links 1 -delete 2>/dev/null; rm -f "$CFSTAMP"; fi
tail -3 "$OUT/$M.bpp.txt"
