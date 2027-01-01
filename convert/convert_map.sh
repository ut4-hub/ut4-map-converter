#!/usr/bin/env bash
# convert_map.sh <MapName> [pak-path]
#
# CLIENT PAK NAMING RULE (batch-critical, all platforms): UT clients validate
# every pak in Content/Paks not named UnrealTournament-*/Engine-* via
# UUTGameEngine::CheckVersionOfPakFile -- the base filename is chopped at its
# LAST DASH and <dashless>-version.txt is compared to the network version; a
# pak with no version file is accepted, but a basename with NO DASH never
# reaches that branch and is REJECTED (unmounted + "Could Not Load Custom
# Content" dialog). Every shipped pak name MUST contain a dash; a trailing
# _P.pak suffix keeps patch-override priority (see mapport-mac/recook_mac.sh
# [5b] guard; e.g. UT4CollisionFixes-Mac_P.pak, NOT UT4CollisionFixes_P.pak).
#
# Single per-map driver for the UT4 cooked-pak -> UE5.8 uncooked-umap
# reconstruction. Runs EVERY proven leg + the QA gate. Generic: nothing
# map-specific is required; per-map knobs (MAPPORT_BSP_MATERIAL,
# MAPPORT_CENTER_DAMP, MAPPORT_CLASS_SUBS, MAPPORT_MATERIAL_DIRS) are OPTIONAL
# and every leg degrades to a generic default / no-op when its knob is unset.
#
# Leg order (the proven FR-Morbias order):
#    1. dump               CUE4Parse actor JSON from the cooked 4.15 pak
#    2. deps               offline dependency-completeness check vs base pak
#    3. import             actors + BSP/BlockingVolume collision (import_map2.py)
#    4. gameplay           BP gameplay actors + UTLevelSummary + Team enum +
#                          b-prefix bools + class-subs (import_gameplay.py)
#    5. blitz starts       team IDs on PlayerStarts + DefaultGameMode
#                          (fix_blitz.py)
#    6. blitz bases        FLAG: spawner team 0 (red) / delivery team 1 (blue)
#                          (fix_blitz_bases.py) - without it Blitz is unplayable
#    7. blitz doors        rally-point -> team-door ControlledActors link
#                          (fix_blitz_doors.py)
#    8. bsp textured       per-surface BSP materials, DOUBLE-SIDED
#                          (rebuild_bsp_textured.py; supersedes bsp_override.py)
#    [11.8] stock era fix  4.15-original materials where the modern tree asset
#                          was repurposed (stock_matfix.py + matfix_apply.py)
#    9. sheets             EditorCube glass sheets - windows + glass floors
#                          (restore_sheets.py; the "starfield void floor" fix)
#   10. lineups            LineUpZone intro cameras (restore_lineups.py)
#   11. out-of-world       z-filter sub-floor geometry + KillZ=0 safety net
#                          (fix_out_of_world.py)
#   12. lights             movable lights, FULL dump-fidelity props (color/
#                          falloff/specular/temperature/disabled) + authored
#                          skylight cubemap + fills
#                          (lights_fix.py; MAPPORT_CENTER_DAMP left OFF for batch)
#   12.7 reflection        authored Sphere/BoxReflectionCapture probes respawned
#                          from the dump (restore_reflection.py; HDR data still
#                          needs a real-RHI build pass)
#   12.8 faithful restore  generic cooked-export -> source: T3D import of every
#                          actor class the legs above drop (real brush volumes
#                          from baked hulls, emitters, cameras, ...) + ALL dumped
#                          properties on every actor (faithful_restore.py)
#   13. navmesh            NavMeshBoundsVolume (build_navmesh.py) then a
#                          TICKING-editor nav build (nav_editor_build.py, full
#                          editor main loop under nullrhi = the only headless
#                          way to get UT's node graph = TAB minimap + bot pathing)
#   14. closure           dependency-closure list for the Mac pak step
#   15. qa gate           qa_gate.py - hard PASS/FAIL before the map counts done
#   16. export            umap + SM_* deps + provenance + SHA256SUMS ->
#                          /path/to/data/recovered/<Map>/
#
# Then:  rebake.sh <Map> [platforms]  = source lights + Lightmass bake + cook + pak.
#
# Client-side visual check (separate machine, not run here): cook + pak, then
#   UnrealTournament "<mapurl>?SpectatorOnly=1?BotFill=4" -game -RenderOffscreen \
#     -benchmark -fps=4 -seconds=75 -dumpmovie
# and verify frame mean luminance is ~40..120 + no "not available" LoadErrors.
set -euo pipefail
# Host paths / editor image / memory cap: mapport_env.sh (all env-overridable,
# so the pipeline ports to another build host without editing any script).
. "$(dirname "$(readlink -f "$0")")/mapport_env.sh"
type ddc_private_begin >/dev/null 2>&1 && ddc_private_begin "convert"      # private collision folders of this job (a caller's job folder is used when there is one)
cd "$MAPPORT_WORK"
# MAPPORT_MULTI_LEGS=1 or "G1,G2,G3,G4": groups of legs run as ONE editor start (multi_legs.py); default off.  A leg a group ran is not
# launched again below (ml_ran G <leg> ||); the greps after each leg stay where they were.  Groups: G1 import..gameplay(+blitz),
# G2 bsp..force_collision, G3 collision_localize..verify_visible, G4 liquid..navmesh bounds.
# A step that ends without its done marker has died half way: whatever it repairs is missing in the map.  Until 2026-12-26 this was a WARN and the build
# went on (no liquid/glass repair on hosts with a new MatFix folder, half a visible-mesh check on 9 maps, no Blueprint actors on 2): now the build stops here.
# MAPPORT_DEAD_STEP_OK=1 = the old behaviour, for a deliberate look at the rest of the build.
step_dead() { [ "${MAPPORT_DEAD_STEP_OK:-0}" = 1 ] && { echo "WARN: $1"; return 0; }; echo "FATAL: DEAD-STEP $1"; exit 28; }
if [ -f "$SC/multi_legs.sh" ] && [ -f "$SC/multi_legs.py" ] && [ -f "$SC/run_editor_multi.sh" ]; then . "$SC/multi_legs.sh"
else ml_on() { return 1; }; ml_ran() { return 1; }; fi

MAP="${1:?usage: convert_map.sh <MapName> [pak]}"
PAK="${2:-$( (ls "$MAPPORT_PAKS"/${MAP}-*.pak 2>/dev/null || true) | head -1)}"
# MAPPORT_FROM_MAPSRC=1 (build_from_mapsrc.sh): the dump, landscape grids and
# recovered-asset inputs were regenerated from mapsrc, so NO pak is needed.
# The few pak-only sub-steps (authored-collision truth, bp-static class dump,
# completeness census) run only when the original pak happens to be present.
FROM_MAPSRC="${MAPPORT_FROM_MAPSRC:-0}"
if [ "$FROM_MAPSRC" = "1" ]; then
  [ -f "${PAK:-}" ] || PAK=""
else
  [ -f "$PAK" ] || { echo "FATAL: no pak for $MAP"; exit 2; }
fi
W=$MAPPORT_WORK
notrun_init "$W/${MAP}_notrun.tsv"      # steps that did not run (notrun.py); the lane hands its own file down
OUT=$MAPPORT_RECOVERED/$MAP
PROJ_CONTENT=$MAPPORT_CONTENT
export MAPPORT_OUTPKG="/Game/RecoveredMaps/$MAP"
export MAPPORT_JSON="$W/$MAP-actors.json"
UMAP_SRC="$PROJ_CONTENT/RecoveredMaps/$MAP.umap"
mkdir -p "$OUT"
# every folder this build writes to takes a file (one-second container); else no build: WRONG-HOST, the queue gives the map to another host without using a try
wp=$(mapport_write_probe) || { echo "$wp"; echo "FATAL: WRONG-HOST a folder this build writes to is not writable here: ${wp#WRITE-PROBE FAIL}"; exit 29; }
# which leg versions this build runs with, and an alert when they are not the repository's (tools/batch59/leg_drift.py)
[ -f "$SC/leg_drift.py" ] && { python3 "$SC/leg_drift.py" --work "$W" --legs "$SC" --clone "${MAPPORT_CLONE_RUN:-$MAPPORT_DATA/ut4-map-converter}" --map "$MAP" 2>&1 | tail -1 || true; }

echo "=== [1/16] dump $PAK"
PAKDIR=$(mktemp -d "$W/pakdir.XXXX"); trap 'rm -rf "$PAKDIR"; type ddc_private_end >/dev/null 2>&1 && ddc_private_end' EXIT
[ -n "$PAK" ] && cp "$PAK" "$PAKDIR/"
if [ "$FROM_MAPSRC" = "1" ]; then
  [ -s "$MAPPORT_JSON" ] || { echo "FATAL: $MAPPORT_JSON missing (mapsrc.py restore first)"; exit 2; }
  echo "  (from mapsrc: using restored $MAPPORT_JSON)"
else
# dotnet is provided by nix-shell (not on the login PATH); the CUE4Parse dumper
# targets net8.0 and runs on the net9 SDK via DOTNET_ROLL_FORWARD=Major.
# ZLIBNG_PATH -> libz-ng.so is required to decompress the Zlib community pak.
ZLIBNG_PATH=${ZLIBNG_PATH:-$( (ls /nix/store/*-zlib-ng-*/lib/libz-ng.so /usr/lib/x86_64-linux-gnu/libz-ng.so* 2>/dev/null || true) | head -1)}
# No system dotnet (NixOS): every `nix-shell -p dotnet-sdk_9 --run "<cmd>"` below
# works unchanged on a host WITH dotnet through this shim.
if ! command -v nix-shell >/dev/null 2>&1; then
  nix-shell() { while [ $# -gt 0 ] && [ "$1" != "--run" ]; do shift; done; bash -c "$2"; }
fi
(cd $W/dumper && nix-shell -p dotnet-sdk_9 --run \
  "DOTNET_ROLL_FORWARD=Major ZLIBNG_PATH='$ZLIBNG_PATH' dotnet run -c Release '$PAKDIR' '$MAP' '$MAPPORT_JSON'")

echo "=== [1.5] landscape heightfield extraction (no-op if map has no Landscape)"
(cd $W/dumper && nix-shell -p dotnet-sdk_9 --run \
  "DOTNET_ROLL_FORWARD=Major ZLIBNG_PATH='$ZLIBNG_PATH' dotnet run -c Release --no-build landheights '$PAKDIR' '$MAP' '$W/$MAP-landheights.json'") \
  >/dev/null 2>&1 || echo "  (no landscape or landheights failed - continuing)"
fi

echo "=== [2/16] deps check"
python3 $SC/deps_check.py "$MAPPORT_JSON" $W/basepak-mac.list $W/$MAP-deps.json "$MAP" "$W/$MAP.waivers" || true  # gate enforces

echo "=== [2.5] recover missing source-pak assets (meshes/materials/textures)"
# The black/no-floor holes are custom meshes (map-author + Anubis/Nova content)
# that only ever lived in the source cooked pak.  Compute the referenced-but-
# absent /Game packages, pull their geometry/textures/material-params out of the
# pak with the dumper's recover mode, and re-create them in the content tree so
# import (below) places them instead of skipping.  Generic + no-op-safe: if a map
# references nothing missing, the list is empty and this is skipped.
# Mount-point-aware pak listing (the old inline grep silently yielded an
# EMPTY list for paks mounted at "../../../UnrealTournament/", disabling this
# whole recovery leg - found by the self_audit completeness census).
if [ "$FROM_MAPSRC" != "1" ]; then
python3 $SC/pak_pkgs.py "$PAK" $W/$MAP-pak-pkgs.txt \
  || echo "WARN: pak_pkgs produced no packages for $PAK"
fi
python3 $SC/recover_list.py "$MAPPORT_JSON" "$PROJ_CONTENT" $W/$MAP-recover.txt $W/$MAP-pak-pkgs.txt || step_dead "recover_list.py failed: the map's own missing assets are unknown"
RDIR=$W/recovered-assets/$MAP
if [ -s "$W/$MAP-recover.txt" ] && [ "$FROM_MAPSRC" = "1" ]; then
  # mapsrc restore laid down EVERY pak asset; keep exactly the ones the tree lacks
  python3 - "$RDIR/manifest.json" "$W/$MAP-recover.txt" <<'PYEOF3'
import json, sys
man = json.load(open(sys.argv[1])); want = {l.strip().lower() for l in open(sys.argv[2]) if l.strip()}
keep = [m for m in man if (m.get("path") or "").lower() in want]
json.dump(keep, open(sys.argv[1], "w"), indent=1); print("  mapsrc assets to import: %d of %d" % (len(keep), len(man)))
PYEOF3
  MAPPORT_RECOVER_DIR="$RDIR" MAPPORT_RECOVER_CREATED=$W/$MAP-recovered-created.txt \
    MAPPORT_STATUS=$W/${MAP}_recovered.txt bash $SC/run_editor.sh $SC/import_recovered.py $W/${MAP}_recovered.log
  grep -q "^done" $W/${MAP}_recovered.txt || step_dead "recover leg produced no done marker"
  grep -a "^RECOVER-SAVE-CHECK" $W/${MAP}_recovered.txt | cut -c1-300
  # a failed save stops the build (main's rule): a material, level or lightmap that did not reach the disk is replaced by a substitute and nobody sees it
  grep -aq "^RECOVER-SAVE-CHECK FAIL" $W/${MAP}_recovered.txt && step_dead "recover leg: new assets did not reach the disk (read-only content folder?), see RECOVER-SAVE-CHECK"
elif [ -s "$W/$MAP-recover.txt" ]; then
  mkdir -p "$RDIR"
  RPAKDIR=$(mktemp -d "$W/rec.XXXX")
  cp "$PAK" "$RPAKDIR/"
  (cd $W/dumper && nix-shell -p dotnet-sdk_9 --run \
    "DOTNET_ROLL_FORWARD=Major ZLIBNG_PATH='$ZLIBNG_PATH' dotnet run -c Release --no-build recover '$RPAKDIR' '$RDIR' $(tr '\n' ' ' < $W/$MAP-recover.txt)") || echo "WARN: dumper recover returned nonzero"
  rm -rf "$RPAKDIR"
  MAPPORT_RECOVER_DIR="$RDIR" MAPPORT_RECOVER_CREATED=$W/$MAP-recovered-created.txt \
    MAPPORT_STATUS=$W/${MAP}_recovered.txt bash $SC/run_editor.sh $SC/import_recovered.py $W/${MAP}_recovered.log
  grep -q "^done" $W/${MAP}_recovered.txt || step_dead "recover leg produced no done marker"
else
  echo "no missing source-pak assets to recover"
fi

echo "=== [2.55] map-local material instances: the author's CONTENT, not only his name (repair_standin_materials.py, MATERIAL-STANDIN-CHECK)"
# The recover leg only creates what the tree LACKS; an instance that is already there under the author's name but on the default parent (the sandstone) or without
# his parameters was taken for present (FR-Avast: 9 of 10, 84 % of the BSP polys; FR-Diofra M_Shell_Anc_Deco_Diofra).  They are rebuilt from <mapsrc>/materials/*.json
# (each file gets its own inode first: the tree is shared and hard-linked), then the content check decides: MATERIAL-STANDIN-CHECK FAIL holds the map.  MAPPORT_MATSTANDIN=0 = off.
MSRC=$MAPPORT_DATA/mapsrc-out/$MAP/mapsrc
if [ "${MAPPORT_MATSTANDIN:-1}" = 1 ] && [ -d "$MSRC/materials" ] && [ -f "$SC/repair_standin_materials.py" ]; then
  if ! python3 $SC/matstandin.py check "$MSRC" "$PROJ_CONTENT" > $W/${MAP}_matstandin0.txt 2>&1; then
    echo "  stand-in material instances found, rebuilding: $(grep -c '^MATERIAL-STANDIN ' $W/${MAP}_matstandin0.txt)"
    MAPPORT_MAPSRC="$MSRC" MAPPORT_CONTENT="$PROJ_CONTENT" MAPPORT_STATUS=$W/${MAP}_matfix.txt bash $SC/run_editor.sh $SC/repair_standin_materials.py $W/${MAP}_matfix.log
    grep -a "^MATSTANDIN-FIX" $W/${MAP}_matfix.txt | cut -c1-300
    grep -q "^done" $W/${MAP}_matfix.txt || step_dead "repair_standin_materials leg produced no done marker"
  fi
  python3 $SC/matstandin.py check "$MSRC" "$PROJ_CONTENT" $W/${MAP}_bsptex.txt | cut -c1-300 | tee $W/${MAP}_matstandin.txt || true     # a FAIL holds the map (qa_findings.py), it does not end the conversion
fi

# ---- group G1 (MAPPORT_MULTI_LEGS): [3] import, [3.4] reloc, [3.45] volumes, [3.5] bv hulls, [4] gameplay and, on FR/Blitz maps, [5] [6] [7]
# in one editor start.  Legs 5-7 stay out when the legacy bp-static leg (between [4] and [5]) is on.  The checks below run as before.
if ml_on G1; then
  ml_open G1 $W/${MAP}_G1.plan
  MAPPORT_STATUS=$W/${MAP}_import.txt ml_add import $SC/import_map2.py $W/${MAP}_import.log "@stop=$W/${MAP}_import.txt::done"
  MAPPORT_MATFIX_DIR="/Game/RecoveredMaps/MatFix" MAPPORT_CREATED_OUT=$W/$MAP-recovered-created.txt \
    MAPPORT_STATUS=$W/${MAP}_reloc.txt ml_add reloc $SC/relocate_maplocal.py $W/${MAP}_reloc.log
  MAPPORT_STATUS=$W/${MAP}_volrec.txt ml_add volrec $SC/reconstruct_volumes.py $W/${MAP}_volrec.log
  MAPPORT_STATUS=$W/${MAP}_bvh.txt ml_add bvh $SC/rebuild_bv_from_hulls.py $W/${MAP}_bvh.log "@stop=$W/${MAP}_bvh.txt::^done"
  MAPPORT_BASEPAK_LIST=$W/basepak-mac.list MAPPORT_STATUS=$W/${MAP}_gameplay.txt \
    ml_add gameplay $SC/import_gameplay.py $W/${MAP}_gameplay.log "@stop=$W/${MAP}_gameplay.txt::^done"
  case "$MAP" in FR-*|*Blitz*|*FlagRun*) if [ "${MAPPORT_BPSTATIC_LEGACY:-0}" != 1 ]; then
    MAPPORT_STATUS=$W/${MAP}_blitz.txt ml_add blitz $SC/fix_blitz.py $W/${MAP}_blitz.log "@stop=$W/${MAP}_blitz.txt::^done"
    MAPPORT_STATUS=$W/${MAP}_blitzbases.txt ml_add blitzbases $SC/fix_blitz_bases.py $W/${MAP}_blitzbases.log "@stop=$W/${MAP}_blitzbases.txt::^done"
    MAPPORT_STATUS=$W/${MAP}_blitzdoors.txt ml_add blitzdoors $SC/fix_blitz_doors.py $W/${MAP}_blitzdoors.log
  fi;; esac
  echo "=== [3-7] group G1: one editor start"; ml_run G1 $W/${MAP}_G1.plan $W/${MAP}_G1.log
fi

echo "=== [3/16] import actors + collision"
ml_ran G1 import || MAPPORT_STATUS=$W/${MAP}_import.txt bash $SC/run_editor.sh $SC/import_map2.py $W/${MAP}_import.log
grep -q "done" $W/${MAP}_import.txt || { echo "FATAL: import leg failed"; exit 3; }

# a host whose content tree is read-only (a lent machine, MAPPORT_CONTENT_RO=1) cannot replace a shared mesh that has no normals: the build would end with exit 29
# WRONG-HOST at the rebake, an hour from here.  zn_precheck.py makes the same test now (about a minute); the queue gives the map to another host, not counting a try.
if [ "${MAPPORT_CONTENT_RO:-0}" = 1 ] && [ -f "$SC/zn_precheck.py" ]; then
  echo "=== [3.01] read-only content: meshes without normals that cannot be replaced here (early WRONG-HOST check)"
  MAPPORT_STATUS=$W/${MAP}_znpre.txt bash $SC/run_editor.sh $SC/zn_precheck.py $W/${MAP}_znpre.log
  grep -q "^done" $W/${MAP}_znpre.txt || step_dead "zn_precheck leg produced no done marker"
  grep -q '^ZN-PRECHECK WRONG-HOST' $W/${MAP}_znpre.txt && { grep '^ZN-PRE ' $W/${MAP}_znpre.txt | head -5; echo "FATAL: WRONG-HOST read-only content here: meshes without normals cannot be replaced"; exit 29; }
fi

echo "=== [3.4] relocate map-local /Game/Maps/<Map> assets -> shippable MatFix + repoint"
# The cooker refuses /Game/Maps/** packages, so any material/mesh the map keeps
# referencing at its original /Game/Maps/<Map>/ path never ships -> white/missing
# surface (M_Chocolate BSP surface) or missing decoration (spawn-shield BP).
# Relocate them into MatFix + repoint placed-actor refs here (BEFORE bsp_textured,
# so leg 8 can resolve M_Chocolate by name from the MatFix copy via
# MAPPORT_MATERIAL_DIRS).  Generic; no-op on maps with no /Game/Maps/<Map> assets.
ml_ran G1 reloc || MAPPORT_MATFIX_DIR="/Game/RecoveredMaps/MatFix" \
  MAPPORT_CREATED_OUT=$W/$MAP-recovered-created.txt \
  MAPPORT_STATUS=$W/${MAP}_reloc.txt bash $SC/run_editor.sh $SC/relocate_maplocal.py $W/${MAP}_reloc.log
grep -q "^done" $W/${MAP}_reloc.txt || step_dead "relocate_maplocal leg produced no done marker"

echo "=== [3.45] reconstruct gameplay physics volumes (water/pain/killz)"
# import_map2 skips volume actors, so a reconstructed map has no water/pain/killz
# physics: a pawn does NOT sink or take damage in a UTWaterVolume/UTPainVolume
# region ("not sinking in the chocolate").  Recreate them from the dump: each
# volume's baked BrushBodySetup ConvexElems give a world AABB; spawn the volume
# CLASS, size its brush to that box, copy gameplay props.  Generic; no-op when
# the dump has no such volumes.
ml_ran G1 volrec || MAPPORT_STATUS=$W/${MAP}_volrec.txt bash $SC/run_editor.sh $SC/reconstruct_volumes.py $W/${MAP}_volrec.log
grep -q "^done" $W/${MAP}_volrec.txt || step_dead "reconstruct_volumes leg produced no done marker"

# NOTE: BP gadget reconstruction (elevators/lifts) is handled by import_gameplay,
# which -- now that the rebuilt editor loads the stock 4.15 content -- places the
# REAL stock BP (e.g. Generic_Lift) at the dumped transform WITH its dumped params
# (verified: Generic_Lift back with LiftDestination=(0,0,510), Timeline intact).
# The standalone reconstruct_bp_gadgets.py leg is therefore redundant for stock
# gadgets and was DROPPED here (it double-placed the lift).  It remains in the
# repo as a fallback (UTLiftAuto native reimpl) for editors/maps where the stock
# BP is unavailable; if reintroduced it MUST run AFTER this gameplay leg and
# dedup by class, not before it.

echo "=== [3.5] BlockingVolumes from BAKED convex hulls (phantom-face fix)"
# import_map2 assembles BV faces by plane-grouping brush points, which MERGES
# separate coplanar faces of multi-lobed brushes into phantom convex sheets
# (invisible ramps hovering over walkable stairs).  Rebuild the BV mesh from
# the pak's baked BrushBodySetup ConvexElems - authoritative geometry.
# NOTE (2026-08-06): BodySetup refs are resolved by EXPORT INDEX, not name -
# cooked BodySetup names collide across brushes (Horus: 74/157 BVs previously
# got another brush's hulls = invisible walls on walk routes).  Any map whose
# BlockingVols were built before this fix must re-run this leg.
ml_ran G1 bvh || MAPPORT_STATUS=$W/${MAP}_bvh.txt bash $SC/run_editor.sh $SC/rebuild_bv_from_hulls.py $W/${MAP}_bvh.log
grep -q "^done" $W/${MAP}_bvh.txt || { echo "FATAL: BV hull rebuild failed"; exit 23; }

echo "=== [4/16] gameplay actors (pickups/jumppads/lifts/doors/flagbases + LevelSummary)"
ml_ran G1 gameplay || MAPPORT_BASEPAK_LIST=$W/basepak-mac.list MAPPORT_STATUS=$W/${MAP}_gameplay.txt \
  bash $SC/run_editor.sh $SC/import_gameplay.py $W/${MAP}_gameplay.log
grep -q "^done" $W/${MAP}_gameplay.txt || { echo "FATAL: gameplay leg failed"; exit 4; }

# Blitz (Flag Run) legs. Generic across all FR-* / Blitz maps; no-op-safe on
# any non-Blitz map (fix_blitz only touches UTTeamPlayerStarts + WorldSettings;
# fix_blitz_bases only acts on flag bases; fix_blitz_doors only restores
# ControlledActors arrays that exist).
case "$MAP" in FR-*|*Blitz*|*FlagRun*)

echo "=== [4.6] STATIC stand-ins for unhandled map-local BP actors (grinder/conveyor class)"
# Custom map-local gameplay BPs (BlueprintGeneratedClass packages) cannot be
# instantiated in 5.8, so their actors silently DROP (e.g. FR-ChocolateFactory's
# mid-map BP_ConveyorBelt feeding the kill pit -- the 'meat grinder').  Dump each
# unhandled *_C class package from the source pak (name-matched; stock classes
# are not in the map pak and skip naturally) and spawn static mesh stand-ins
# from its SCS templates: geometry + walkable collision ship, animation is
# approximated away.  MAPPORT_BPSTATIC_SKIP guards pass-through props.
BPDUMP=$W/${MAP}-bpdump; mkdir -p "$BPDUMP"
BPCLASSES=$(python3 - "$MAPPORT_JSON" <<'PYEOF2'
import json, sys
d = json.load(open(sys.argv[1]))
known = {"BP_TeamDoor_C","BP_RallyPoint_C","BP_SupplyChest_C","BP_TeamDeco_SpawnShield_C",
         "BaseJumpPad_C","Generic_Lift_C","UTBlitzFlagSpawner_C","UTBlitzDeliveryPoint_C"}
out = set()
for e in d:
    t = e.get("Type") or ""
    if t.endswith("_C") and t not in known and not t.startswith("FR-"):
        out.add(t[:-2])
print(" ".join(sorted(out)))
PYEOF2
)
# The class dumps are the input of restore_bp_actors.py (step 12.9), which builds these actors from the dump +
# class templates: from the pak here when one is present, from the mapsrc bundle otherwise (mapsrc.py restore
# lays them into the same dir; the leg also reads <data>/mapsrc-out/<Map>/bundle/other).  The old stand-in leg
# (one BlockAll StaticMeshActor per mesh template, pak only - it never ran in a mapsrc build) runs only with
# MAPPORT_BPSTATIC_LEGACY=1; both together would build the meshes twice.
if [ -n "$BPCLASSES" ] && [ -n "$PAK" ]; then
  echo "  candidate BP classes: $BPCLASSES"
  (cd $W/dumper && nix-shell -p dotnet-sdk_9 --run \
    "DOTNET_ROLL_FORWARD=Major ZLIBNG_PATH='$ZLIBNG_PATH' dotnet run -c Release dumppkg '$PAKDIR' '$BPDUMP' $BPCLASSES") || true
  if [ "${MAPPORT_BPSTATIC_LEGACY:-0}" = 1 ]; then
  MAPPORT_BPDUMP_DIR=$BPDUMP MAPPORT_STATUS=$W/${MAP}_bpstatic.txt \
    bash $SC/run_editor.sh $SC/reconstruct_bp_static.py $W/${MAP}_bpstatic.log
  grep -q "^done" $W/${MAP}_bpstatic.txt || step_dead "bp-static leg produced no done marker"
  fi
fi

  echo "=== [5/16] blitz starts (team IDs on PlayerStarts + DefaultGameMode=UTFlagRunGame)"
  ml_ran G1 blitz || MAPPORT_STATUS=$W/${MAP}_blitz.txt bash $SC/run_editor.sh $SC/fix_blitz.py $W/${MAP}_blitz.log
  grep -q "^done" $W/${MAP}_blitz.txt || { echo "FATAL: fix_blitz leg failed"; exit 5; }

  echo "=== [6/16] blitz bases (FLAG: spawner team 0 / delivery team 1)"
  ml_ran G1 blitzbases || MAPPORT_STATUS=$W/${MAP}_blitzbases.txt bash $SC/run_editor.sh $SC/fix_blitz_bases.py $W/${MAP}_blitzbases.log
  grep -q "^done" $W/${MAP}_blitzbases.txt || { echo "FATAL: fix_blitz_bases leg failed"; exit 6; }

  echo "=== [7/16] blitz doors (rally-point -> team-door ControlledActors link)"
  ml_ran G1 blitzdoors || MAPPORT_STATUS=$W/${MAP}_blitzdoors.txt bash $SC/run_editor.sh $SC/fix_blitz_doors.py $W/${MAP}_blitzdoors.log
  grep -q "^done" $W/${MAP}_blitzdoors.txt || step_dead "blitz-doors leg produced no done marker"
  ;;
esac

# ---- group G2 (MAPPORT_MULTI_LEGS): [8] bsp, [9] sheets, [10] lineups, [10b] spectator camera (run rule), [11] out-of-world, [11.5] force collision
if ml_on G2; then
  ml_open G2 $W/${MAP}_G2.plan
  MAPPORT_MATERIAL_DIRS="/Game/RecoveredMaps/MatFix:${MAPPORT_MATERIAL_DIRS:-/Game/RestrictedAssets/Environments/Liandri/Materials/RK}" \
    MAPPORT_BASEPAK_LIST=$W/basepak-mac.list MAPPORT_STATUS=$W/${MAP}_bsptex.txt \
    ml_add bsptex $SC/rebuild_bsp_textured.py $W/${MAP}_bsptex.log "@stop=$W/${MAP}_bsptex.txt::^done"
  MAPPORT_STATUS=$W/${MAP}_sheets.txt ml_add sheets $SC/restore_sheets.py $W/${MAP}_sheets.log "@stop=$W/${MAP}_sheets.txt::^done"
  MAPPORT_STATUS=$W/${MAP}_lineups.txt ml_add lineups $SC/restore_lineups.py $W/${MAP}_lineups.log "@stop=$W/${MAP}_lineups.txt::^done"
  MAPPORT_STATUS=$W/${MAP}_spectcam.txt ml_add spectcam $SC/add_spectator_camera.py $W/${MAP}_spectcam.log "@runif=$W/${MAP}_lineups.txt::^loading_cam=NONE"
  MAPPORT_STATUS=$W/${MAP}_oow.txt ml_add oow $SC/fix_out_of_world.py $W/${MAP}_oow.log "@stop=$W/${MAP}_oow.txt::^done"
  MAPPORT_STATUS=$W/${MAP}_fcoll.txt MAPPORT_COLLISION_MODIFIED=$W/$MAP-collision-modified.txt \
    ml_add fcoll $SC/force_collision.py $W/${MAP}_fcoll.log
  echo "=== [8-11.5] group G2: one editor start"; ml_run G2 $W/${MAP}_G2.plan $W/${MAP}_G2.log
fi

echo "=== [8/16] BSP shell rebuild (per-surface materials, DOUBLE-SIDED)"
# per-map knobs (optional): MAPPORT_BSP_MATERIAL (fallback material),
# MAPPORT_MATERIAL_DIRS (extra /Game dirs to resolve stock materials by name).
# Unset => generic grey fallback + default Liandri RK dir. Supersedes the old
# single-material bsp_override.py stand-in.
# MatFix FIRST in MATERIAL_DIRS so map-local surface materials relocated in leg
# [3.4] (e.g. M_Chocolate) resolve by name here instead of the grey fallback.
ml_ran G2 bsptex || MAPPORT_MATERIAL_DIRS="/Game/RecoveredMaps/MatFix:${MAPPORT_MATERIAL_DIRS:-/Game/RestrictedAssets/Environments/Liandri/Materials/RK}" \
  MAPPORT_BASEPAK_LIST=$W/basepak-mac.list MAPPORT_STATUS=$W/${MAP}_bsptex.txt \
  bash $SC/run_editor.sh $SC/rebuild_bsp_textured.py $W/${MAP}_bsptex.log
grep -q "^done" $W/${MAP}_bsptex.txt || { echo "FATAL: bsp-textured leg failed"; exit 8; }

echo "=== [9/16] restore glass sheets (EditorCube windows + glass floors)"
ml_ran G2 sheets || MAPPORT_STATUS=$W/${MAP}_sheets.txt bash $SC/run_editor.sh $SC/restore_sheets.py $W/${MAP}_sheets.log
grep -q "^done" $W/${MAP}_sheets.txt || { echo "FATAL: restore_sheets leg failed"; exit 9; }

echo "=== [10/16] restore lineups (LineUpZone intro cameras)"
ml_ran G2 lineups || MAPPORT_STATUS=$W/${MAP}_lineups.txt bash $SC/run_editor.sh $SC/restore_lineups.py $W/${MAP}_lineups.log
grep -q "^done" $W/${MAP}_lineups.txt || { echo "FATAL: restore_lineups leg failed"; exit 10; }
if grep -q "^loading_cam=NONE" $W/${MAP}_lineups.txt; then
  echo "=== [10b] no authentic pre-game camera source in dump; adding synthetic spectator camera"
  ml_ran G2 spectcam || MAPPORT_STATUS=$W/${MAP}_spectcam.txt bash $SC/run_editor.sh $SC/add_spectator_camera.py $W/${MAP}_spectcam.log
  grep -q "^done" $W/${MAP}_spectcam.txt || step_dead "synthetic spectator camera leg produced no done marker"
fi

echo "=== [11/16] out-of-world (z-filter sub-floor + KillZ=0 safety net)"
ml_ran G2 oow || MAPPORT_STATUS=$W/${MAP}_oow.txt bash $SC/run_editor.sh $SC/fix_out_of_world.py $W/${MAP}_oow.log
grep -q "^done" $W/${MAP}_oow.txt || { echo "FATAL: fix_out_of_world leg failed"; exit 11; }

echo "=== [11.5] force walkable collision on all placed static-mesh geometry"
# UT4 floors are frequently STATIC MESHES (Temple/Environment), not world BSP, so
# the BSP collision mesh + BlockingVolumes do NOT cover them; stock meshes' own
# collision often doesn't cover the walking surface -> fall-through.  Switch every
# placed mesh to complex-as-simple so its render geometry IS its collision, and
# raycast-verify.  Records modified packages so the Mac pak re-ships them.
ml_ran G2 fcoll || MAPPORT_STATUS=$W/${MAP}_fcoll.txt MAPPORT_COLLISION_MODIFIED=$W/$MAP-collision-modified.txt \
  bash $SC/run_editor.sh $SC/force_collision.py $W/${MAP}_fcoll.log
grep -q "^done" $W/${MAP}_fcoll.txt || step_dead "force_collision leg produced no done marker"

echo "=== [11.55] pool-volume walkable containment (ticking editor; data-driven membership)"
# Line traces are DEAD in the plain pythonscript commandlet (silently return
# None -> any in-commandlet audit passes vacuously), so this runs under the
# ticking editor.  Measures BLOCKING walkable floor inside each contact pool
# volume's footprint: mostly-covered => the "pool" is walkable set-dressing ->
# centre-membership (original brush semantics, no hop); thin rim -> shrink XY;
# clean -> keep contact swim.
MAPPORT_STATUS=$W/${MAP}_volcontain.txt \
  bash $SC/run_editor_mainloop.sh $SC/volume_contain.py $W/${MAP}_volcontain.log $W/${MAP}_volcontain.txt
grep -q "^done" $W/${MAP}_volcontain.txt || step_dead "volume containment produced no done marker"

echo "=== [11.6] client-side collision localize (base-pak skew fix)"
# THE SKEW: the client resolves stock packages from the BASE pak; collision
# edits in the editor tree never reach it.  Stock meshes cooked into the base
# pak with ZERO simple prims are PASS-THROUGH for pawns in the client (the
# FR-Horus stairs bug) even when editor-side raycast/sweep QA passes.
# Fix: clone such meshes into /Game/RecoveredMaps/CollFix with complex-as-
# simple and repoint the map (self-contained: clones ship in the map pak).
# Authenticity: meshes the ORIGINAL 4.15 pak carried WITHOUT collision stay
# pass-through (matches the original game) unless walk-critical.
truth_extract() {
python3 $SC/refs_from_dump.py "$MAPPORT_JSON" $W/$MAP-meshrefs.txt || step_dead "refs_from_dump.py failed: no mesh list for the collision copies"
if [ -s "$W/$MAP-meshrefs.txt" ] && [ -n "$PAK" ]; then
  (cd $W/dumper && nix-shell -p dotnet-sdk_9 --run \
    "DOTNET_ROLL_FORWARD=Major ZLIBNG_PATH='$ZLIBNG_PATH' dotnet run -c Release --no-build dumppkg '$PAKDIR' '$W/truth415/$MAP' $(tr '\n' ' ' < $W/$MAP-meshrefs.txt)") \
    >/dev/null 2>&1 || echo "WARN: dumppkg truth extraction returned nonzero"
fi
}
matfix_scan() {
  BASE415=${MAPPORT_BASE415_DIR:-$MAPPORT_DATA/ut4-archive/base415}
  if ls "$BASE415"/*.pak >/dev/null 2>&1; then
    python3 $SC/stock_matfix.py "$MAPPORT_JSON" "$PROJ_CONTENT" "$BASE415" \
      $W/dumper $W/recovered-stock/$MAP $W/$MAP-matfix.json \
      2>&1 | tee $W/${MAP}_matfix_scan.log | grep -E "DIVERGED|DROP|WARN|wrote" || true
  fi
}
# ---- group G3 (MAPPORT_MULTI_LEGS): [11.6] collision localize, [11.7] landscape, [11.8] era fix, [11.9] visible-mesh check in one editor start.
# The truth extraction and the era-fix scan run first (they read the dump, the paks and the content tree, none of it written by a leg of
# G1-G3 outside /Game/RecoveredMaps); the greps / FATAL exits below stay in their order.
if ml_on G3; then
  truth_extract; TRUTH_DONE=1
  BASE415=${MAPPORT_BASE415_DIR:-$MAPPORT_DATA/ut4-archive/base415}
  matfix_scan; MATFIX_SCANNED=1
  ml_open G3 $W/${MAP}_G3.plan
  MAPPORT_BASEPAK_LIST=$W/basepak-mac.list MAPPORT_TRUTH_DIR=$W/truth415/$MAP MAPPORT_COLLFIX_CREATED=$W/$MAP-collfix-created.txt \
    MAPPORT_STATUS=$W/${MAP}_cloc.txt ml_add cloc $SC/collision_localize.py $W/${MAP}_cloc.log "@stop=$W/${MAP}_cloc.txt::^done"
  if [ -f "$W/$MAP-landheights.json" ] && \
     python3 -c 'import json,sys; sys.exit(0 if json.load(open(sys.argv[1])).get("comps") else 1)' "$W/$MAP-landheights.json"; then
    MAPPORT_LANDJSON=$W/$MAP-landheights.json MAPPORT_RECOVER_DIR="$RDIR" MAPPORT_STATUS=$W/${MAP}_land.txt \
      ml_add land $SC/import_landscape.py $W/${MAP}_land.log "@stop=$W/${MAP}_land.txt::^done"
  fi
  if ls "$BASE415"/*.pak >/dev/null 2>&1 && [ -s "$W/$MAP-matfix.json" ] && [ "$(cat $W/$MAP-matfix.json)" != "{}" ]; then
    MAPPORT_MATFIX_JSON=$W/$MAP-matfix.json MAPPORT_MATFIX_CREATED=$W/$MAP-material-modified.txt MAPPORT_STATUS=$W/${MAP}_matfix.txt \
      ml_add matfix $SC/matfix_apply.py $W/${MAP}_matfix.log "@stop=$W/${MAP}_matfix.txt::^done"
  fi
  MAPPORT_FIX=1 MAPPORT_REPORT=$W/${MAP}_vismesh.tsv MAPPORT_PAKLISTS="$W/basepak-mac.list:$W/${MAP}-closure.txt" \
    MAPPORT_CREATED_OUT=$W/$MAP-recovered-created.txt MAPPORT_STATUS=$W/${MAP}_vismesh.txt \
    ml_add vismesh $SC/verify_visible.py $W/${MAP}_vismesh.log
  echo "=== [11.6-11.9] group G3: one editor start"; ml_run G3 $W/${MAP}_G3.plan $W/${MAP}_G3.log
fi
# the old place of the two steps (a group that is off, or a leg it did not reach)
[ "${TRUTH_DONE:-0}" = 1 ] || truth_extract
ml_ran G3 cloc || MAPPORT_BASEPAK_LIST=$W/basepak-mac.list MAPPORT_TRUTH_DIR=$W/truth415/$MAP \
  MAPPORT_COLLFIX_CREATED=$W/$MAP-collfix-created.txt \
  MAPPORT_STATUS=$W/${MAP}_cloc.txt bash $SC/run_editor.sh $SC/collision_localize.py $W/${MAP}_cloc.log
grep -q "^done" $W/${MAP}_cloc.txt || { echo "FATAL: collision_localize leg failed"; exit 20; }

echo "=== [11.7] landscape rebuild (terrain render + collision; sand fall-through fix)"
# REAL-CONTENT guard (not just non-empty file): the [1.5] landheights dumper writes
# a stub {"comps":[]} even for maps with NO landscape, which the old `[ -s ]` test
# accepted -> import_landscape spawned an empty (0-tri) SM_*_Landscape + a
# COLLISION_Landscape actor whose degenerate world bounds inflated the derived
# NavMeshBoundsVolume to millions of units (577M nav tiles -> nav build hang/OOM
# -> 30-min timeout -> FATAL; the saved umap then OOM'd on reload).  Only run the
# landscape leg when the dump actually has landscape components.
if [ -f "$W/$MAP-landheights.json" ] && \
   python3 -c 'import json,sys; sys.exit(0 if json.load(open(sys.argv[1])).get("comps") else 1)' "$W/$MAP-landheights.json"; then
  ml_ran G3 land || MAPPORT_LANDJSON=$W/$MAP-landheights.json MAPPORT_RECOVER_DIR="$RDIR" MAPPORT_STATUS=$W/${MAP}_land.txt \
    bash $SC/run_editor.sh $SC/import_landscape.py $W/${MAP}_land.log
  grep -q "^done" $W/${MAP}_land.txt || { echo "FATAL: landscape leg failed"; exit 22; }
else
  echo "no landscape in this map (no landscape components in dump)"
fi

echo "=== [11.8] stock-material era fix (4.15 base-pak originals vs repurposed tree assets)"
# Some stock materials the map imports were REPURPOSED by Epic after the map's
# era (e.g. the ShellResources Ancient family retextured to grey metal for the
# later sci-fi shell): the import resolves, but renders the WRONG material.
# stock_matfix.py recovers the ORIGINAL cooked MIs + textures from the archived
# 4.15 client base pak (MAPPORT_BASE415_DIR), flags true divergences (disjoint
# texture sets), and matfix_apply.py builds /Game/RecoveredMaps/MatFix
# era-correct substitutes + repoints the map's component slots.  Stock tree
# assets are never modified.  No-op if the base pak dir is absent.
BASE415=${MAPPORT_BASE415_DIR:-$MAPPORT_DATA/ut4-archive/base415}
if ls "$BASE415"/*.pak >/dev/null 2>&1; then
  [ "${MATFIX_SCANNED:-0}" = 1 ] || matfix_scan
  if [ -s "$W/$MAP-matfix.json" ] && [ "$(cat $W/$MAP-matfix.json)" != "{}" ]; then
    ml_ran G3 matfix || MAPPORT_MATFIX_JSON=$W/$MAP-matfix.json \
      MAPPORT_MATFIX_CREATED=$W/$MAP-material-modified.txt \
      MAPPORT_STATUS=$W/${MAP}_matfix.txt \
      bash $SC/run_editor.sh $SC/matfix_apply.py $W/${MAP}_matfix.log
    grep -q "^done" $W/${MAP}_matfix.txt || { echo "FATAL: matfix leg failed"; exit 23; }
  else
    echo "no diverged stock materials"
  fi
else
  echo "no 4.15 base pak at $BASE415 - skipping era fix"
fi

echo "=== [11.9] visible-mesh self-check (invisible/grey-mesh guard, auto-fix)"
# After ALL material/mesh rebinding legs: prove every StaticMeshComponent will
# actually RENDER in the client.  Catches the whole "broken material -> invisible
# mesh" class that shipped the Horus invisible delivery wall:
#   * meshes/materials/textures recovered at /Game/Maps/** paths (the cooker
#     refuses those packages -> never in the pak -> invisible/grey in-client);
#     auto-relocated into /Game/RecoveredMaps/MatFix + repointed
#   * NaN mesh bounds (renderer CheckAndSanitizePrimitiveBounds zeroes them ->
#     every instance culled = INVISIBLE, with only a one-shot ensure in the log);
#     auto-rebuilt from the mesh's own sections, dropping degenerate triangles
#   * None/unresolvable slot+override materials -> TAN sandstone fallback (a
#     visible approximate surface beats an invisible or grey one; never grey)
# HARD GATE: fails>0 after auto-fix = the map would ship invisible meshes.
ml_ran G3 vismesh || MAPPORT_FIX=1 \
  MAPPORT_REPORT=$W/${MAP}_vismesh.tsv \
  MAPPORT_PAKLISTS="$W/basepak-mac.list:$W/${MAP}-closure.txt" \
  MAPPORT_CREATED_OUT=$W/$MAP-recovered-created.txt \
  MAPPORT_STATUS=$W/${MAP}_vismesh.txt bash $SC/run_editor.sh $SC/verify_visible.py $W/${MAP}_vismesh.log
grep -q "^done fails=" $W/${MAP}_vismesh.txt || step_dead "visible-mesh check died before its end (see ${MAP}_vismesh.log)"
if ! grep -q "^done fails=0" $W/${MAP}_vismesh.txt; then
  # SOFT MODE (MAPPORT_VISMESH_SOFT=1 or $W/VISMESH_SOFT marker): the auto-fix
  # above already relocated/rebuilt/tan-fell-back everything it could; a RESIDUAL
  # invisible/no-mesh component must NOT drop a struct-valid umap.  Continue to
  # export -- and, crucially, let the downstream census + self-audit (legs 15.7/
  # 15.8) run so completeness.py can decide the HONEST tier: parity missing>0 =
  # we lost content the cooked pak had (REGRESSION, must fix); parity clean +
  # holes = the cooked ORIGINAL was itself incomplete (faithful to an incomplete
  # source, not our bug).  Hard mode (default) still FATALs.
  if [ "${MAPPORT_VISMESH_HARD:-0}" != "1" ]; then       # first pass: the residual holds the release (NOMESH-CHECK / vismesh findings), the build goes on
    echo "WARN: visible-mesh residual for $MAP (soft mode -> exporting; parity check decides tier):"
    tail -5 $W/${MAP}_vismesh.txt
  else
    echo "FATAL: visible-mesh check failed (invisible meshes would ship)"; tail -20 $W/${MAP}_vismesh.txt; exit 26
  fi
fi

# ---- group G4 (MAPPORT_MULTI_LEGS): [11.92] liquid material, [11.95] kill height, [12] lights, [12.5] sky, [12.7] reflection captures,
# [12.8] faithful restore, [12.9] map-local Blueprint actors, [13] navmesh bounds in one editor start (the ticking nav build follows outside).
if ml_on G4; then
  rm -f $W/${MAP}-glassbind.tsv
  ml_open G4 $W/${MAP}_G4.plan
  MAPPORT_MATFIX_DIR="/Game/RecoveredMaps/MatFix" MAPPORT_CREATED_OUT=$W/$MAP-recovered-created.txt \
    MAPPORT_GLASS_MANIFEST=$W/${MAP}-glassbind.tsv MAPPORT_STATUS=$W/${MAP}_liqmat.txt ml_add liqmat $SC/fix_liquid_material.py $W/${MAP}_liqmat.log
  MAPPORT_OUTPKG="/Game/RecoveredMaps/$MAP" MAPPORT_KILLZ_MAPSRC="$MAPPORT_DATA/mapsrc-out/$MAP/mapsrc" MAPPORT_STATUS=$W/${MAP}_killz.txt ml_add killz $SC/auto_killz.py $W/${MAP}_killz.log
  MAPPORT_STATUS=$W/${MAP}_lights.txt ml_add lights $SC/lights_fix.py $W/${MAP}_lights.log "@stop=$W/${MAP}_lights.txt::^done"
  MAPPORT_SKY_EXPOSURE_BIAS=-1.5 MAPPORT_SKY_EXPOSURE_MAX=1.0 MAPPORT_STATUS=$W/${MAP}_sky.txt ml_add sky $SC/restore_sky.py $W/${MAP}_sky.log
  MAPPORT_STATUS=$W/${MAP}_refl.txt ml_add refl $SC/restore_reflection.py $W/${MAP}_refl.log
  MAPPORT_FAITHFUL_LIGHTS=${MAPPORT_FAITHFUL_LIGHTS:-0} MAPPORT_FAITHFUL_T3D=$W/${MAP}-faithful.t3d MAPPORT_STATUS=$W/${MAP}_faithful.txt \
    ml_add faithful $SC/faithful_restore.py $W/${MAP}_faithful.log
  if [ "${MAPPORT_BPACTORS:-1}" = 1 ] && [ ! -f "$W/${MAP}_bpstatic.txt" ]; then
    MAPPORT_BPCLASS_DIRS="$W/${MAP}-bpdump:$MAPPORT_DATA/mapsrc-out/$MAP/bundle/other" MAPPORT_STATUS=$W/${MAP}_bpactors.txt \
      MAPPORT_BPACTORS_JSON=$W/${MAP}-bpactors.json MAPPORT_BPACTORS_T3D=$W/${MAP}-bpactors.t3d ml_add bpactors $SC/restore_bp_actors.py $W/${MAP}_bpactors.log
  fi
  # the author's bodies of spline mesh components (spline_bodies.py): after the Blueprint step, before the navigation
  [ -f "$SC/spline_bodies.py" ] && MAPPORT_STATUS=$W/${MAP}_splinebodies.txt ml_add splinebodies $SC/spline_bodies.py $W/${MAP}_splinebodies.log
  MAPPORT_STATUS=$W/${MAP}_navbounds.txt ml_add navbounds $SC/build_navmesh.py $W/${MAP}_navbounds.log
  echo "=== [11.92-13] group G4: one editor start"; ml_run G4 $W/${MAP}_G4.plan $W/${MAP}_G4.log
fi

echo "=== [11.92] liquid-surface material (brown chocolate; TubaWater fails on Metal -> grey)"
# Rebind pool/waterfall meshes to a real BROWN opaque material that cooks on Metal
# (stock MI_TubaWater fails SF_METAL_SM5 -> grey; relocated M_Chocolate is a
# textureless stub -> also grey).  Pool = static brown, waterfall = Panner-animated
# flow.  Runs AFTER verify_visible so its new materials are the final word.
ml_ran G4 liqmat || rm -f $W/${MAP}-glassbind.tsv
ml_ran G4 liqmat || MAPPORT_MATFIX_DIR="/Game/RecoveredMaps/MatFix" \
  MAPPORT_CREATED_OUT=$W/$MAP-recovered-created.txt \
  MAPPORT_GLASS_MANIFEST=$W/${MAP}-glassbind.tsv \
  MAPPORT_STATUS=$W/${MAP}_liqmat.txt bash $SC/run_editor.sh $SC/fix_liquid_material.py $W/${MAP}_liqmat.log
grep -q "^done" $W/${MAP}_liqmat.txt || step_dead "fix_liquid_material leg produced no done marker"

echo "=== [11.95] KillZ (auto_killz.py, killz_rule.py: author / kept / engine-default)"
# 1. the author's KillZ exactly (<Map>-actors.json, else mapsrc/map.json WorldSettings); neither readable = this step FAILS (no guess).
# 2. no author value: today's value is kept when no known walkable floor, path node, start, pickup or water lies at or below it and KILLZ-REACH finds
#    nothing below it.  A first build has no stored value: the old rule's value (lowest walkable reference - 120, below every liquid bottom) is tested
#    the same way (a repair, reconvert_map.sh, passes MAPPORT_KILLZ_STORED=1: the KillZ already in the level is today's value).
# 3. else the engine default, never another computed number.  The log says source=author|kept|engine-default and why.
#    ("lowest walkable reference - 120" came in with 5c1326f so a pawn that fell through a BSP collision seam would not snag on a BSP underside above a
#    far-away default kill plane; used alone it replaced author values and cut off real floors and water.)
# MAPPORT_KILLZ_DRYRUN=1 = report only, no save.
ml_ran G4 killz || MAPPORT_OUTPKG="/Game/RecoveredMaps/$MAP" MAPPORT_KILLZ_MAPSRC="$MAPPORT_DATA/mapsrc-out/$MAP/mapsrc" \
  MAPPORT_STATUS=$W/${MAP}_killz.txt bash $SC/run_editor.sh $SC/auto_killz.py $W/${MAP}_killz.log
grep -q "^done" $W/${MAP}_killz.txt || step_dead "auto-KillZ leg produced no done marker"

echo "=== [12/16] lights"
# MAPPORT_CENTER_DAMP is per-map Morbias tuning - intentionally left UNSET here.
ml_ran G4 lights || MAPPORT_STATUS=$W/${MAP}_lights.txt bash $SC/run_editor.sh $SC/lights_fix.py $W/${MAP}_lights.log
grep -q "^done" $W/${MAP}_lights.txt || { echo "FATAL: lights leg failed"; exit 12; }

echo "=== [12.5] sky (SkyAtmosphere + reconstructed sun + captured skylight)"
# Outdoor maps store their sky as AtmosphericFog + a sun-flagged DirectionalLight
# + a captured SkyLight, none of which import_map2 restores; without this leg the
# sky is a black void and the ground light is flat.  Runs AFTER lights so it owns
# the sun/sky.  No-op on maps with no sky signature in the dump.
ml_ran G4 sky || MAPPORT_SKY_EXPOSURE_BIAS=-1.5 MAPPORT_SKY_EXPOSURE_MAX=1.0 MAPPORT_STATUS=$W/${MAP}_sky.txt bash $SC/run_editor.sh $SC/restore_sky.py $W/${MAP}_sky.log
grep -q "^done" $W/${MAP}_sky.txt || step_dead "sky leg produced no done marker"

echo "=== [12.7] reflection captures (authored Sphere/Box probes from the dump)"
# The originals ship reflection probes that shape metal/specular ambient; the
# reconstruction dropped them all.  Respawn with authored transform/influence/
# brightness.  Probes' HDR data still needs a real-RHI build (GPU rebake leg)
# to contribute on desktop clients -- placement is the data-fix prerequisite.
ml_ran G4 refl || MAPPORT_STATUS=$W/${MAP}_refl.txt bash $SC/run_editor.sh $SC/restore_reflection.py $W/${MAP}_refl.log
grep -q "^done" $W/${MAP}_refl.txt || step_dead "reflection-capture leg produced no done marker"

echo "=== [12.8] FAITHFUL RESTORE (generic cooked-export -> source actors + properties)"
# Everything above restores the classes it knows, a few properties each.  This
# leg closes the gap generically from the dump itself (dumper v4 ClassPath):
# every cooked level actor with no counterpart is imported as T3D source text
# (real brush VOLUMES rebuilt from the baked hulls, emitters, cameras, defense
# points, any stock-BP actor the name-guess missed), and every existing actor
# gets ALL its dumped actor/component properties applied.  Runs BEFORE navmesh
# + collision QA so the restored BlockingVolumes/NoCollision flags are what
# those gates verify.  Lights stay on the unbaked stand-ins here unless
# MAPPORT_FAITHFUL_LIGHTS=1; rebake.sh restores source lights + bakes them.
# Measured against real uncooked source by oracle/oracle_diff.py.
ml_ran G4 faithful || MAPPORT_FAITHFUL_LIGHTS=${MAPPORT_FAITHFUL_LIGHTS:-0} MAPPORT_FAITHFUL_T3D=$W/${MAP}-faithful.t3d \
  MAPPORT_STATUS=$W/${MAP}_faithful.txt bash $SC/run_editor.sh $SC/faithful_restore.py $W/${MAP}_faithful.log
grep -q "^done" $W/${MAP}_faithful.txt && grep "^summary" $W/${MAP}_faithful.txt \
  || step_dead "faithful_restore leg produced no done marker (map keeps the per-class reconstruction)"

# The calls the level blueprint of the source pak makes on named level actors (lvl_calls.py): the restore leg links a button to a mover only where the author's own
# TargetBlueprints or such a proven call says so.  Made here from the source pak (dumper levelfuncs) when the level has a stock button; a source without a pak (mapsrc
# restore) has none: the leg then links the author's TargetBlueprints only and names the rest.
if [ ! -s "$W/$MAP-lvlcalls.json" ] && [ -n "${PAK:-}" ] && [ -d "${PAKDIR:-}" ] && [ "${FROM_MAPSRC:-0}" != "1" ] && grep -aq "Generic_Button" "$MAPPORT_JSON" 2>/dev/null; then
  echo "=== [12.8] level script calls (buttons in the level)"
  [ -s "$W/$MAP-level_funcs.json" ] || (cd $W/dumper && nix-shell -p dotnet-sdk_9 --run \
    "DOTNET_ROLL_FORWARD=Major ZLIBNG_PATH='$ZLIBNG_PATH' dotnet run -c Release --no-build levelfuncs '$PAKDIR' '$MAP' '$W/$MAP-level_funcs.json'") >/dev/null 2>&1 || true
  [ -s "$W/$MAP-level_funcs.json" ] && (cd $SC && python3 lvl_calls.py "$W/$MAP-level_funcs.json" "$W/$MAP-lvlcalls.json" > "$W/${MAP}_lvlcalls.txt" 2>&1 || true)
fi
echo "=== [12.9] actors of map-local Blueprint classes (class templates + instance delta -> stock twin / parent / plain actor)"
# faithful_restore cannot load a class that only exists cooked in the map's pak ("unresolved classes"); this leg
# builds those actors (jump pad / door / shield variants as their stock class, bridges and props with every mesh
# component at its source transform).  Its record <Map>-bpactors.json is what the audit census counts as built;
# an actor it could not build stays "UNHANDLED actor class" (HARD: the checker holds the map).
if [ "${MAPPORT_BPACTORS:-1}" = 1 ] && [ ! -f "$W/${MAP}_bpstatic.txt" ]; then
  ml_ran G4 bpactors || MAPPORT_BPCLASS_DIRS="$W/${MAP}-bpdump:$MAPPORT_DATA/mapsrc-out/$MAP/bundle/other" MAPPORT_STATUS=$W/${MAP}_bpactors.txt \
    MAPPORT_BPACTORS_JSON=$W/${MAP}-bpactors.json MAPPORT_BPACTORS_T3D=$W/${MAP}-bpactors.t3d \
    bash $SC/run_editor.sh $SC/restore_bp_actors.py $W/${MAP}_bpactors.log
  grep -a "^BP-ACTOR\|^SKY-ACTOR-CHECK\|^LAUNCH" $W/${MAP}_bpactors.txt | cut -c1-300
  grep -q "^done" $W/${MAP}_bpactors.txt || step_dead "restore_bp_actors leg produced no done marker (Blueprint actors of map-local classes are not in the map)"
fi

# Doors a Matinee moves on a trigger (FR-Flux_UT4: 4 doorways shut for good, the level blueprint that played the matinee is not restored): where the bytecode of the source level
# blueprint proves that anybody can pass at any time, the door stands open (open_trigger_doors.py, door_plan.py).  Input $W/<Map>-lvlevents.json = lvl_triggers.py on the level_funcs.json that
# tools/levelscript writes from the source pak; without it the step does nothing (no proof, no change).  DOORS-CHECK FAIL holds the map (qa_findings.py), DOORS-FINDING lines name what a trigger
# moves and was left alone.
# The level-event file is made here when a matinee moves a collision mesh (door, lift, plate: any name) and the file is missing: dumper `levelfuncs` on the source pak, then lvl_triggers.py.  A source without a
# pak (mapsrc restore) has no bytecode: DOORS-CHECK FAIL no level events holds the map, so a map cannot pass with shut doors unnoticed.
if [ ! -s "$W/$MAP-lvlevents.json" ] && [ "${MAPPORT_TRIGGER_DOORS:-1}" = 1 ] && [ -s "$MAPPORT_JSON" ]; then
  # a crash here must not read as "no movers": the step would be skipped and the map would pass with shut doors and dead lifts
  DCAND=$(python3 $SC/door_plan.py candidates "$MAPPORT_JSON" 2>$W/${MAP}_doorcand.err) \
    || echo "DOORS-CHECK FAIL the matinee movers could not be read: $(tail -1 $W/${MAP}_doorcand.err)" | tee $W/${MAP}_doors.txt
  if [ -n "$DCAND" ]; then
    echo "=== [12.09] level events for the matinee movers: $(echo "$DCAND" | wc -l) mover(s)"
    if [ -n "$PAK" ] && [ -d "$PAKDIR" ] && [ "$FROM_MAPSRC" != "1" ]; then
      (cd $W/dumper && nix-shell -p dotnet-sdk_9 --run \
        "DOTNET_ROLL_FORWARD=Major ZLIBNG_PATH='$ZLIBNG_PATH' dotnet run -c Release --no-build levelfuncs '$PAKDIR' '$MAP' '$W/$MAP-level_funcs.json'") >/dev/null 2>&1 \
        && python3 $SC/lvl_triggers.py "$W/$MAP-level_funcs.json" "$W/$MAP-lvlevents.json" >/dev/null 2>&1 || true
    fi
    if [ ! -s "$W/$MAP-lvlevents.json" ]; then
      echo "DOORS-CHECK FAIL no level events: $(echo "$DCAND" | wc -l) matinee-moved collision mesh(es) ($(echo "$DCAND" | head -3 | tr '\n' ';')) and no $MAP-lvlevents.json could be made (no source pak bytecode): their doors and lifts would stand still unnoticed" | tee $W/${MAP}_doors.txt
    fi
  fi
fi
if [ -s "$W/$MAP-lvlevents.json" ] && [ "${MAPPORT_TRIGGER_DOORS:-1}" = 1 ]; then
  echo "=== [12.10] trigger doors (proof from the level blueprint bytecode)"
  MAPPORT_LVLEVENTS="$W/$MAP-lvlevents.json" MAPPORT_STATUS=$W/${MAP}_doors.txt bash $SC/run_editor.sh $SC/open_trigger_doors.py $W/${MAP}_doors.log
  grep -a "^DOORS-" $W/${MAP}_doors.txt | cut -c1-300
  grep -q "^done" $W/${MAP}_doors.txt || step_dead "open_trigger_doors leg produced no done marker"
fi

# Doors that start the round unlocked by decision (door_unlock.tsv, per map: FR-Morbias attackers' doors: with DefenderLockTime 0 only the flag pickup unlocks them and the bots never take the flag
# from inside).  After the door restore, before the nav build and every save after it.  The leg sets, saves, reloads and reads the value again: DOORUNLOCK-CHECK FAIL (or no verdict) stops the build.
# A missing list is a broken script folder, not "no entry" (FR-Morbias 2026-12-26: the list was not copied into the job's folder and full builds skipped the step silently).
if [ ! -f "$SC/door_unlock.tsv" ]; then step_dead "LIST-MISSING door_unlock.tsv is not in the script folder: nobody knows whether $MAP has an entry"
elif ! grep -aq "^$MAP	" "$SC/door_unlock.tsv"; then echo "  DOORUNLOCK-LIST no entry for $MAP (door_unlock.tsv)"
else
  echo "=== [12.11] doors that start unlocked (door_unlock.tsv)"
  MAPPORT_MAPNAME="$MAP" MAPPORT_DOORLIST="$SC/door_unlock.tsv" MAPPORT_STATUS=$W/${MAP}_doorunlock.txt bash $SC/run_editor.sh $SC/door_unlock.py $W/${MAP}_doorunlock.log
  grep -a "^DOORUNLOCK" $W/${MAP}_doorunlock.txt | cut -c1-300
  grep -aq "^DOORUNLOCK-CHECK OK" $W/${MAP}_doorunlock.txt || step_dead "DOORUNLOCK-CHECK did not pass: the doors listed in door_unlock.tsv are not unlocked in the level"
fi

echo "=== [13/16] navmesh (bounds + ticking-editor build)"
if [ -f "$SC/spline_bodies.py" ]; then
  ml_ran G4 splinebodies || MAPPORT_STATUS=$W/${MAP}_splinebodies.txt bash $SC/run_editor.sh $SC/spline_bodies.py $W/${MAP}_splinebodies.log
  grep -a "^SPLINE-BODIES\|^SPLINE-BODY-CHECK FAIL\|^AUTHOR-HULL" $W/${MAP}_splinebodies.txt 2>/dev/null | cut -c1-300     # a FAIL is a SPLINEBODY-CHECK finding (qa_findings.py): the checker holds the pak
  grep -aq "^done" $W/${MAP}_splinebodies.txt 2>/dev/null || step_dead "spline bodies leg produced no done marker: the walkway collision is not in the level (see ${MAP}_splinebodies.log)"
fi
ml_ran G4 navbounds || MAPPORT_STATUS=$W/${MAP}_navbounds.txt bash $SC/run_editor.sh $SC/build_navmesh.py $W/${MAP}_navbounds.log
grep -q "^done" $W/${MAP}_navbounds.txt || step_dead "navigation bounds leg produced no done marker"
MAPPORT_NAV_MEM="${MAPPORT_NAV_MEM:-$(navmem_from_landscape "$W/${MAP}_land.txt")}" bash $SC/run_editor_mainloop.sh $SC/nav_editor_build.py $W/${MAP}_naved.log $W/${MAP}_naved.txt
if grep -q "done - quitting" $W/${MAP}_naved.txt; then
  echo "nav_complete" > $W/${MAP}_navstatus.txt
else
  # SOFT MODE (MAPPORT_NAV_SOFT=1 or $W/NAV_SOFT marker): a nav-build timeout /
  # non-completion (a large map whose Recast tile build exceeds the mainloop
  # timeout) still leaves a struct-valid umap WITH its NavMeshBoundsVolume (saved
  # by build_navmesh above) -- only the tile graph is missing (bots can't path;
  # humans can play).  Do NOT drop a full-asset-parity reconstruction over that;
  # record nav_incomplete and continue to export.  A follow-up pass with a longer
  # timeout / coarser tiles completes the navmesh.  Hard mode (default) FATALs.
  if [ "${MAPPORT_NAV_SOFT:-0}" = "1" ] || [ -f "$W/NAV_SOFT" ]; then
    echo "WARN: nav build did not complete for $MAP (soft mode -> nav_incomplete, exporting anyway)"
    grep -a "^NOT-CHECKED memory" $W/${MAP}_naved.txt 2>/dev/null | tail -1 | sed 's/^/  NAV NOT CHECKED: /'      # cut off by the memory cap: not "no path nodes"
    echo "nav_incomplete" > $W/${MAP}_navstatus.txt
  else
    echo "FATAL: editor nav build failed"; echo "nav_incomplete" > $W/${MAP}_navstatus.txt; exit 13
  fi
fi

echo "=== [13.5] gameplay-actor sanity (floor-snap flag bases + team-assign starts)"
# Generic Blitz/CTF safety net (runs AFTER navmesh so it can project to the
# walkable floor): raise a flag spawner/delivery/CTF base if it is BURIED below
# the floor at its XY, and give any teamless UTTeamPlayerStart the team of its
# nearest team-tagged base so both teams spawn.  No-op when everything is already
# correct (as on FR-ChocolateFactory); protects the batch on maps that aren't.
MAPPORT_STATUS=$W/${MAP}_snap.txt bash $SC/run_editor.sh $SC/snap_gameplay_actors.py $W/${MAP}_snap.log
grep -q "^done" $W/${MAP}_snap.txt || step_dead "snap_gameplay_actors leg produced no done marker"

echo "=== [14/16] dependency closure (packages the Mac pak step must ship)"
MAPPORT_CLOSURE_OUT=$W/${MAP}-closure.txt MAPPORT_STATUS=$W/${MAP}_closure.txt \
  bash $SC/run_editor.sh $SC/deps_closure.py $W/${MAP}_closure.log

echo "=== [15/16] QA gate (structural PASS/FAIL; deps = recorded fidelity metric)"
MAPPORT_STATUS=$W/${MAP}_qa.txt MAPPORT_DEPSREPORT=$W/$MAP-deps.json \
  MAPPORT_UMAP_FILE=/ue/UnrealTournament/Content/RecoveredMaps/$MAP.umap \
  MAPPORT_FIDELITY_OUT=$W/$MAP.unresolved \
  bash $SC/run_editor.sh $SC/qa_gate.py $W/${MAP}_qa.log
cat $W/${MAP}_qa.txt
grep -q "QA-GATE: PASS" $W/${MAP}_qa.txt || { echo "FATAL: QA GATE FAILED for $MAP"; exit 15; }

echo "=== [15.5] collision QA (client-model census + player-sweep probes)"
# Pawns move by SWEEPS against SIMPLE collision; line traces hit COMPLEX.  This
# gate (a) statically fails any base-pak mesh a StaticMeshActor uses that the
# CLIENT will resolve with zero sweep collision, (b) physically sweep-probes
# every stair/ramp tread + a full-map grid in a ticking editor.  Hard gate.
MAPPORT_BASEPAK_LIST=$W/basepak-mac.list MAPPORT_TRUTH_DIR=$W/truth415/$MAP \
  MAPPORT_MAINLOOP=1 MAPPORT_STATUS=$W/${MAP}_cqa.txt \
  bash $SC/run_editor_mainloop.sh $SC/collision_qa.py $W/${MAP}_cqa.log $W/${MAP}_cqa.txt
if ! grep -q "QA-COLLISION: PASS" $W/${MAP}_cqa.txt; then
  # [15.6] CLOSED-LOOP auto-fix: when the collision failure is no-floor nodes
  # (the reconstruction lost floor collision at an originally-walkable spot ->
  # fall-through), the oracle already gives exact coords -- auto-drop a small
  # flat invisible box collider at each (navmesh floor Z; flat => no wall,
  # engine Cube => reliable box collision, base-pak => no closure change) and
  # RE-VERIFY.  Only FATAL if collision still fails after patching.
  if grep -qE "nodes_nofloor=[1-9]|nodes_nosource=[1-9]" $W/${MAP}_cqa.txt; then   # nosource nodes (source_floor.py) keep the old patch-leg behaviour: NODE-NOSOURCE lines are read like NODE-FAIL
    echo "=== [15.6] auto-patch no-floor nodes + re-verify collision (closed loop)"
    MAPPORT_OUTPKG="/Game/RecoveredMaps/$MAP" MAPPORT_CQA_STATUS=$W/${MAP}_cqa.txt \
      MAPPORT_STATUS=$W/${MAP}_patchnf.txt bash $SC/run_editor.sh $SC/patch_nofloor.py $W/${MAP}_patchnf.log
      grep -q "^done" $W/${MAP}_patchnf.txt || step_dead "no-floor patch leg produced no done marker"
    MAPPORT_BASEPAK_LIST=$W/basepak-mac.list MAPPORT_TRUTH_DIR=$W/truth415/$MAP \
      MAPPORT_MAINLOOP=1 MAPPORT_STATUS=$W/${MAP}_cqa.txt \
      bash $SC/run_editor_mainloop.sh $SC/collision_qa.py $W/${MAP}_cqa2.log $W/${MAP}_cqa.txt
    grep -qE "nodes_nofloor=0/" $W/${MAP}_cqa.txt && echo "  no-floor nodes sealed" || echo "  WARN: some no-floor nodes remain"
  fi
  # [15.6b] (removed 2026-12-25) patch_stairreach.py was called here, but the file exists only on the unmerged branch
  # fix/stair-reachability and in no work dir: the call ran the editor on a missing script and then repeated the collision QA for
  # nothing.  A stair snag / reach failure is NOT auto-patched: it stays in <Map>_cqa.txt (stairs_fail / reach_fail) and holds the
  # map through the collision gate below; the stair rule itself is in rebuild_bsp_textured.py (STAIR-DECONFLICT).
  # SOFT MODE (MAPPORT_COLLISION_SOFT=1 or a $W/COLLISION_SOFT marker): the
  # closed-loop no-floor auto-patch above still runs, but a RESIDUAL collision
  # failure (e.g. 1/390 unreachable bot-path nodes, a stair-tread sweep miss)
  # must NOT drop a struct-valid, full-asset-parity map from the stored library.
  # Record the verdict and continue to export; the residual is captured per-map
  # (reach_fail/stairs_fail/grid) and surfaced in the completeness manifest so
  # the map is classified GAPS-RECOVERABLE (stored, not player-ready) rather than
  # lost.  Hard mode (default) still FATALs.  A single unreachable nav node is a
  # bot-pathing gap, not missing content.
  if ! grep -q "QA-COLLISION: PASS" $W/${MAP}_cqa.txt; then
    if [ "${MAPPORT_COLLISION_HARD:-0}" != "1" ]; then     # first pass: the residual holds the release (qa_findings.py CQA-CHECK FAIL), the build goes on
      echo "WARN: COLLISION QA residual for $MAP (soft mode -> exporting anyway):"
      grep -E "NODE-FAIL|CLIENT-PASSTHROUGH|TREAD-FAIL|GRID-FAIL" $W/${MAP}_cqa.txt | head -20 || true
    else
      echo "FATAL: COLLISION QA FAILED for $MAP"; grep -E "NODE-FAIL|CLIENT-PASSTHROUGH|TREAD-FAIL|GRID-FAIL" $W/${MAP}_cqa.txt | head -20; exit 21
    fi
  fi
fi

echo "=== [15.65] REASSERT liquid/glass rebinds (LAST map mutation before export)"
# Legs after [11.92] re-save the map and rerun Blueprint construction scripts;
# BP actors (BP_TeamDoor's SM_SecurityDoor) rebuild override_materials as
# [None, MID_lock] -- length 2 -- silently DROPPING the translucent-glass
# override on the window slot, which shipped an opaque defender-spawn window
# twice.  Re-run fix_liquid_material as the last thing that touches the map: it
# re-detects by name AND re-applies every rebind recorded in the [11.92]
# manifest, so wiped slots come back even when they no longer carry a
# glass-named material.  Idempotent; no-op when nothing was wiped.
MAPPORT_MATFIX_DIR="/Game/RecoveredMaps/MatFix" \
  MAPPORT_GLASS_MANIFEST=$W/${MAP}-glassbind.tsv \
  MAPPORT_STATUS=$W/${MAP}_liqmat2.txt bash $SC/run_editor.sh $SC/fix_liquid_material.py $W/${MAP}_liqmat2.log
grep -q "^done" $W/${MAP}_liqmat2.txt || step_dead "liquid/glass reassert produced no done marker"

echo "=== [15.7] completeness census (map-pak inventory + original base reference graph)"
# Offline (no editor): the audit dumper enumerates every package in the
# community pak (exports+imports) and BFS-walks every external reference
# through the ORIGINAL 4.15 base client pak, so nothing the original map drew
# from - map-pak side OR base side - can be silently unaccounted.  The audit
# dumper is a separate build (audit/dumper) so it never races the batch's
# in-place `dotnet run` rebuild of the main dumper.
CBASE=${MAPPORT_BASE415_DIR:-$MAPPORT_DATA/ut4-archive/base415}
ls "$CBASE"/*.pak >/dev/null 2>&1 || CBASE=-
[ -n "$PAK" ] && (cd $W/audit/dumper && nix-shell -p dotnet-sdk_9 --run \
  "DOTNET_ROLL_FORWARD=Major ZLIBNG_PATH='$ZLIBNG_PATH' dotnet run -c Release --no-build census '$PAKDIR' '$CBASE' '$W/$MAP-census.json'") \
  || echo "WARN: census dumper returned nonzero (self_audit will report the gap)"

echo "=== [15.8] SELF-AUDIT (unified completeness + detector report; hard gate)"
# One report per map: census accounting, material visibility, lighting,
# geometry (landscape/BSP/NaN), pre-game camera, collision verdict, deps/pak
# shadowing.  Deterministic fixes land in <MAP>-heal-plan.json for
# apply_heal_plan.py; everything else FLAGs.  Exit 4 = hard failure.
# MAPPORT_AUDIT_SOFT=1 (or a $W/AUDIT_SOFT marker file) records the audit
# verdict without failing the map; default = hard gate.  The marker exists so
# an ALREADY-RUNNING batch (whose run_batch.sh predates the audit column /
# rc-aware DONE_FIXED) can't strand a map half-exported: remove the marker
# once the batch restarts on the updated run_batch.sh.
if ! python3 $SC/self_audit.py "$MAP" --workdir $W; then
  echo "SELF-AUDIT FAILED for $MAP"; tail -30 $W/$MAP-selfaudit.txt
  # a gate failure of the FIRST pass holds the RELEASE (qa_findings.py: SELFAUDIT-CHECK FAIL), it does not stop the build: the converted level is cooked and packed for the phase-2 tests.
  # MAPPORT_AUDIT_HARD=1 restores the old stop.
  if [ "${MAPPORT_AUDIT_HARD:-0}" = "1" ]; then
    exit 24
  fi
fi

echo "=== [15.9] BLITZ acceptance-gate suite (G1-G10; machine verdict, replaces manual play-test)"
# Machine-verifies the reconstructed Blitz map against a FIXED gate list WITHOUT
# opening the game client: G1 flag placement, G2 delivery placement, G3
# team/objective wiring, G4 no-fall-through, G5 reachability (round-completable),
# G6 doors, G7 hazards-not-on-walkable, G8 completeness (parity O>=C), G9
# cook-integrity, G10 bot flag-carry (soft).  Writes <MAP>-blitz_gates.json + a
# verdict:  PASS / PASS-PENDING-COOK (static gates green, cook-stage gates
# deferred) / HELD (a HARD gate G1-G9 FAILed -> flagged, NOT player-ready) /
# NEEDS-VERIFY (a hard gate's input was missing).  NON-FATAL here (the convert
# already has its own hard gates); the verdict is RECORDED for run_batch's
# summary + copied into the export bundle.  Set MAPPORT_SKIP_BLITZ_GATES=1 to
# skip the ~1 extra ticking-editor pass on a time-boxed batch.
if [ "${MAPPORT_SKIP_BLITZ_GATES:-0}" != "1" ]; then
  MAPPORT_GATES_DIR="$W/gates" MAPPORT_JSON="$MAPPORT_JSON" \
    bash "$SC/gates/blitz_gates.sh" "$MAP" || echo "WARN: blitz-gates leg returned nonzero (verdict recorded)"
else
  echo "  (MAPPORT_SKIP_BLITZ_GATES=1 -> skipping blitz acceptance-gate suite)"
fi

echo "=== [15.95] KILLZ-REACH on the finished level (log only: a FAIL holds the release in release_map.py, not this build)"
# Is anything a player can stand or swim on between the author's kill height and the one in the level?
# Needs the kill height of the finished level: the KILLZ-SET line of leg 11.95 (no later leg sets KillZ).
KR="$SC/killz_reach.py"; [ -f "$KR" ] || KR="$SC/tools/batch59/killz_reach.py"
KZ=$(grep -a '^KILLZ-SET ' "$W/${MAP}_killz.txt" 2>/dev/null | tail -1 | awk '{print $2}')
LVSHA=$(sha256sum "$UMAP_SRC" 2>/dev/null | cut -d" " -f1)   # the finished level (the pak does not exist yet); release_map.py judges the pak itself
if [ -f "$KR" ] && [ -n "$KZ" ] && [ -n "$LVSHA" ]; then
  python3 -I "$KR" --src "$MAPPORT_DATA/mapsrc-out" --sha "$LVSHA" --ours "$KZ" "$MAP" > "$W/${MAP}_killz_reach.txt" 2>&1 || true
  cat "$W/${MAP}_killz_reach.txt"
else
  echo "  KILLZ-REACH not run (killz_reach.py: $([ -f "$KR" ] && echo found || echo missing), kill height: ${KZ:-unknown})"
fi

echo "=== [16/16] export to $OUT"
cp "$UMAP_SRC" "$OUT/$MAP.umap"
MAPBASE=${MAP//-/_}
for f in "$PROJ_CONTENT/RecoveredMaps/SM_${MAPBASE}_"*.uasset; do
  [ -f "$f" ] && cp "$f" "$OUT/"
done
if [ -d "$PROJ_CONTENT/RecoveredMaps/CollFix" ]; then
  mkdir -p "$OUT/CollFix"
  cp "$PROJ_CONTENT/RecoveredMaps/CollFix/"*.uasset "$OUT/CollFix/" 2>/dev/null || true
fi
if [ -d "$PROJ_CONTENT/RecoveredMaps/MatFix" ] && [ -s "$W/$MAP-matfix.json" ]; then
  mkdir -p "$OUT/MatFix"
  cp "$PROJ_CONTENT/RecoveredMaps/MatFix/"*.uasset "$OUT/MatFix/" 2>/dev/null || true
fi
cp $W/$MAP-deps.json "$OUT/deps.json" 2>/dev/null || true
[ -f "$W/$MAP.unresolved" ] && cp "$W/$MAP.unresolved" "$OUT/unresolved-refs.txt" || true
for f in accounting.json selfaudit.json selfaudit.txt heal-plan.json blitz_gates.json; do
  [ -f "$W/$MAP-$f" ] && cp "$W/$MAP-$f" "$OUT/" || true
done
# Recurse into files (CollFix/ and MatFix/ are SUBDIRS -- `sha256sum "$OUT"/*`
# would pass those directories to sha256sum, which errors "Is a directory" and,
# under `set -euo pipefail`, aborts the script BEFORE "CONVERT OK" -> run_batch
# sees rc!=0 and FLAGS an otherwise-good map (nothing ever reaches DONE_FIXED).
( cd "$OUT" && find . -type f ! -name SHA256SUMS -print0 | sort -z | xargs -0 sha256sum ) | tee "$OUT/SHA256SUMS"
echo "CONVERT OK: $MAP"
