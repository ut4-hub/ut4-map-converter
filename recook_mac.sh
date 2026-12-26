#!/usr/bin/env bash
# recook_mac.sh <MapName>
#
# Repeatable per-map Mac recook for the UT4 UE5.8 map-reconstruction pipeline.
# Replaces the old hand-listed pak: this syncs the reconstructed umap AND the
# recovered source-pak assets (the custom meshes/materials that fill the black
# holes) from host-d into the Mac content tree, iteratively cooks, builds the pak
# from the FULL recursive dependency closure (every closure package not already
# in the shipped base pak), swaps it into the staged client, and re-signs
# unsandboxed.  Idempotent; safe to re-run.
#
# Prereqs (produced by host-d `convert_map.sh <Map>`):
#   host-d:/path/to/data/recovered/<Map>/            umap + SM_<Map>_* meshes
#   host-d:/path/to/data/work-mapport/<Map>-closure.txt          recursive closure
#   host-d:/path/to/data/work-mapport/<Map>-recovered-created.txt recovered pkg list
set -euo pipefail
MAP="${1:?usage: recook_mac.sh <MapName>}"

_HD="$(cd "$(dirname "${BASH_SOURCE[0]:-$0}")" && pwd)"; for _p in "$_HD" "$_HD/.." "$_HD/../.." "$_HD/../../.."; do [ -f "$_p/hostenv.sh" ] && { . "$_p/hostenv.sh"; break; }; done; type hostenv_need >/dev/null 2>&1 || { echo "$0: hostenv.sh not found next to the scripts" >&2; exit 78; }
hostenv_need SSH_ROOTLESS DATA_ROOT_DEFAULT NIX_CONTENT_DEFAULT
NIX=$SSH_ROOTLESS
NIX_W=$DATA_ROOT_DEFAULT/work-mapport
NIX_CONTENT=$NIX_CONTENT_DEFAULT
NIX_RECOVERED=$DATA_ROOT_DEFAULT/recovered/$MAP

MAC_ROOT=/Volumes/UE58/UnrealEngine
MAC_CONTENT=$MAC_ROOT/UnrealTournament/Content
EDITOR=$MAC_ROOT/UnrealTournament/Binaries/Mac/UnrealTournamentEditor.app/Contents/MacOS/UnrealTournamentEditor
UPROJECT=$MAC_ROOT/UnrealTournament/UnrealTournament.uproject
UNREALPAK=$MAC_ROOT/Engine/Binaries/Mac/UnrealPak.app/Contents/MacOS/UnrealPak
COOKED_ROOT=$MAC_ROOT/UnrealTournament/Saved/Cooked/Mac
STAGED_APP=$MAC_ROOT/UnrealTournament/Saved/StagedBuilds/Mac/UnrealTournament.app
PAK_DEST=$STAGED_APP/Contents/UE/UnrealTournament/Content/Paks/$MAP-Recovered-MacNoEditor.pak

HERE="$(cd "$(dirname "$0")" && pwd)"
ENTITLEMENTS=$HERE/unsandboxed.entitlements
MAKEPAKLIST=$HERE/mac_make_paklist.py
WORK=$HERE/work-$MAP; mkdir -p "$WORK"

echo "### recook_mac $MAP"
[ -d /Volumes/UE58Mac ] || { echo "FATAL: /Volumes/UE58Mac not mounted (cook silent-purge risk)"; exit 2; }

echo "### [1/6] sync reconstructed map (umap + SM_${MAP//-/_}_*) host-d -> Mac"
mkdir -p "$MAC_CONTENT/RecoveredMaps"
rsync -a "$NIX:$NIX_RECOVERED/$MAP.umap" "$MAC_CONTENT/RecoveredMaps/"
rsync -a "$NIX:$NIX_RECOVERED/SM_${MAP//-/_}_"'*'".uasset" "$MAC_CONTENT/RecoveredMaps/"

echo "### [2/6] sync every closure /Game package missing from the Mac tree -> Mac"
# Generic + robust: the recovered custom meshes/materials AND any editor-tree /
# base-pak skew live only in the host-d content tree.  Any closure package absent
# from the Mac content tree would fail to cook, so sync exactly those.  (Almost
# all closure packages are stock and already present; only the recovered ~dozen
# custom packages copy.)
scp -q "$NIX:$NIX_W/$MAP-closure.txt" "$WORK/closure.txt"
: > "$WORK/synced.txt"
SYNC_N=0
while IFS= read -r pkg; do
  case "$pkg" in /Game/*) rel="${pkg#/Game/}" ;; *) continue ;; esac
  [ -f "$MAC_CONTENT/$rel.uasset" ] && continue
  mkdir -p "$MAC_CONTENT/$(dirname "$rel")"
  got=0
  for ext in uasset uexp ubulk; do
    rsync -a "$NIX:$NIX_CONTENT/$rel.$ext" "$MAC_CONTENT/$rel.$ext" 2>/dev/null && got=1 || true
  done
  [ "$got" = 1 ] && { SYNC_N=$((SYNC_N+1)); echo "$pkg" >> "$WORK/synced.txt"; echo "  + $pkg"; }
done < "$WORK/closure.txt"
echo "  synced $SYNC_N packages absent from the Mac tree"

# force-sync packages the reconstruction MODIFIED in place (collision flags,
# recovered geometry, material edits) — these already exist on the Mac tree so
# the missing-only pass above skips them, but their content changed on host-d.
FORCE_N=0
for manifest in "$MAP-collision-modified.txt" "$MAP-recovered-created.txt" "$MAP-material-modified.txt" "$MAP-collfix-created.txt"; do
  scp -q "$NIX:$NIX_W/$manifest" "$WORK/force.txt" 2>/dev/null || continue
  while IFS= read -r pkg; do
    case "$pkg" in /Game/*) rel="${pkg#/Game/}" ;; *) continue ;; esac
    mkdir -p "$MAC_CONTENT/$(dirname "$rel")"
    for ext in uasset uexp ubulk; do
      rsync -a "$NIX:$NIX_CONTENT/$rel.$ext" "$MAC_CONTENT/$rel.$ext" 2>/dev/null || true
    done
    FORCE_N=$((FORCE_N+1))
  done < "$WORK/force.txt"
done
echo "  force-synced $FORCE_N modified packages"

echo "### [2b] visible-mesh audit gate (invisible/grey-mesh guard)"
# Audit-only re-run of the pipeline [11.9] self-check against the SYNCED Mac
# tree: proves no StaticMeshComponent in the map would ship invisible
# (unshippable /Game/Maps/** refs -> never cooked -> "not available"; NaN mesh
# bounds -> renderer zeroes them -> every instance culled; None/unresolvable
# materials).  The host-d pipeline leg [11.9] auto-FIXES; this gate only
# VERIFIES the synced result (a FIX here would fork the canonical host-d tree).
# Skip with RECOOK_VERIFY=0.
if [ "${RECOOK_VERIFY:-1}" = 1 ]; then
  MAPPORT_OUTPKG=/Game/RecoveredMaps/$MAP MAPPORT_FIX=0 \
  MAPPORT_STATUS=$WORK/vismesh.txt MAPPORT_REPORT=$WORK/vismesh.tsv \
  MAPPORT_PAKLISTS="$WORK/basepak-mac.list:$WORK/closure.txt" \
  "$EDITOR" "$UPROJECT" -run=pythonscript -script="$HERE/verify_visible.py" \
    -EnablePlugins=PythonScriptPlugin -unattended -nopause -nosplash -stdout \
    -NoLogTimes -RenderOffscreen > "$WORK/vismesh_run.log" 2>&1 || true
  grep -q "^done fails=0" "$WORK/vismesh.txt" || { echo "FATAL: visible-mesh audit failed (invisible meshes would ship)"; tail -15 "$WORK/vismesh.txt" 2>/dev/null; exit 6; }
  echo "  visible-mesh audit OK: $(grep '^done' "$WORK/vismesh.txt")"
fi

echo "### [3/6] iterative Mac cook of /Game/RecoveredMaps/$MAP + recovered packages"
# -iterate reuses the full base Mac cook (fast).  The recovered/synced packages
# are NEWLY referenced, and the iterative cooker drops newly-referenced deps
# ("Content is missing from cook / LegacyIterativeCook"), so cook them EXPLICITLY
# as additional targets alongside the map.
COOK_TARGETS="/Game/RecoveredMaps/$MAP"
# NON-ITERATIVE: a clean cook of just the map follows ALL its references (synced
# meshes, override materials, everything) and compiles all shaders fresh -- so we
# do NOT append the synced/closure-material targets (a huge +-list that overflows
# the -Map arg and makes the cook editor die with no output).  Just cook the map.
if [ "${RECOOK_NONITER:-0}" != "1" ]; then
while IFS= read -r p; do [ -n "$p" ] && COOK_TARGETS="$COOK_TARGETS+$p"; done < "$WORK/synced.txt"
# SHADER FIX (issue: "uncooked shader map ID" -> flat default material): the
# iterative cooker ships a material NEWLY referenced by the reconstructed map
# WITHOUT compiling its target shaders (relocated MatFix materials AND stock
# materials like M_TubaWater that no base map used).  Force them to recompile by
# (a) deleting their stale cooked output so -iterate re-cooks them and (b) adding
# every closure MATERIAL as an explicit cook target so the cooker compiles its
# shader map.  Detect materials by path (/Materials/ or /MatFix/) or M_/MI_/MF_
# basename.  Generic; applies to any map's material closure.
CW=0
while IFS= read -r pkg; do
  case "$pkg" in /Game/*) rel="${pkg#/Game/}" ;; *) continue ;; esac
  bn="${rel##*/}"
  is_mat=0
  case "$rel" in */Materials/*|*/MatFix/*) is_mat=1 ;; esac
  case "$bn" in M_*|MI_*|MF_*|MID_*) is_mat=1 ;; esac
  [ "$is_mat" = 1 ] || continue
  for ext in uasset uexp ubulk; do
    f="$COOKED_ROOT/UnrealTournament/Content/$rel.$ext"
    [ -f "$f" ] && { rm -f "$f"; CW=$((CW+1)); }
  done
  COOK_TARGETS="$COOK_TARGETS+$pkg"
done < "$WORK/closure.txt"
echo "  [shader-fix] wiped $CW cooked material files; forcing their recook (shader recompile)"
fi
# RECOOK_NONITER=1 drops -iterate -> a genuine CLEAN cook of the map + its full
# reference closure, so materials referenced only via component override_materials
# (which the iterative cook can skip re-following) definitely cook + ship.
ITER_FLAG="-iterate"; [ "${RECOOK_NONITER:-0}" = "1" ] && ITER_FLAG=""
"$EDITOR" "$UPROJECT" -run=Cook -TargetPlatform=Mac \
  -Map="$COOK_TARGETS" $ITER_FLAG -unattended -nullrhi -stdout \
  > "$WORK/cook.log" 2>&1 || echo "  (cook returned nonzero; verifying output)"
# self-heal: if any package is still 'missing from cook', force-cook those too
MISSING=$(grep -oE "Target package: /Game/[A-Za-z0-9_/.-]+" "$WORK/cook.log" 2>/dev/null | awk '{print $3}' | sort -u || true)
if [ -n "$MISSING" ]; then
  echo "  second pass: force-cooking still-missing packages"
  CT2="/Game/RecoveredMaps/$MAP"; for p in $MISSING; do CT2="$CT2+$p"; done
  "$EDITOR" "$UPROJECT" -run=Cook -TargetPlatform=Mac -Map="$CT2" -iterate \
    -unattended -nullrhi -stdout > "$WORK/cook2.log" 2>&1 || true
fi
COOKED_UMAP=$COOKED_ROOT/UnrealTournament/Content/RecoveredMaps/$MAP.umap
[ -f "$COOKED_UMAP" ] || { echo "FATAL: cooked umap missing $COOKED_UMAP"; tail -30 "$WORK/cook.log"; exit 3; }
echo "  cooked umap: $(ls -la "$COOKED_UMAP" | awk '{print $5}') bytes"

echo "### [4/6] build pak list from recursive closure (packages not in base pak)"
scp -q "$NIX:$NIX_W/$MAP-closure.txt" "$WORK/closure.txt"
scp -q "$NIX:$NIX_W/basepak-mac.list" "$WORK/basepak-mac.list"
python3 "$MAKEPAKLIST" "$MAP" "$WORK/closure.txt" "$WORK/basepak-mac.list" "$COOKED_ROOT" "$WORK/paklist.txt"

echo "### [5/6] UnrealPak -> staged client"
rm -f "$PAK_DEST"
"$UNREALPAK" "$PAK_DEST" -create="$WORK/paklist.txt" -compress > "$WORK/unrealpak.log" 2>&1 || { echo "FATAL: UnrealPak failed"; tail -20 "$WORK/unrealpak.log"; exit 4; }
echo "  pak: $(ls -la "$PAK_DEST" | awk '{print $5}') bytes"

echo "### [5b] UT custom-content compatibility guard (UTGameEngine::CheckVersionOfPakFile)"
# UT's client validates every pak in Content/Paks not named UnrealTournament-*/Engine-*:
# it chops the base filename at the LAST DASH and compares <dashless>-version.txt to the
# build's network version; a pak with NO version file is accepted (itpick port), but a pak
# whose base filename has NO DASH never reaches that branch (DashPosition==-1) and is
# REJECTED: unmounted + "Could Not Load Custom Content" dialog (UTGameEngine.cpp:689,
# UTGameInstance.cpp:304).  So every pak we ship MUST contain a dash in its basename
# (a trailing _P.pak suffix is fine and keeps patch-override priority, +100 pak order).
PAKS_DIR="$(dirname "$PAK_DEST")"
# migrate the legacy dashless collision-fix pak if a stale one is ever present
if [ -f "$PAKS_DIR/UT4CollisionFixes_P.pak" ]; then
  echo "  renaming legacy UT4CollisionFixes_P.pak -> UT4CollisionFixes-Mac_P.pak (dashless = rejected by client)"
  rm -f "$PAKS_DIR/UT4CollisionFixes-Mac_P.pak"
  mv "$PAKS_DIR/UT4CollisionFixes_P.pak" "$PAKS_DIR/UT4CollisionFixes-Mac_P.pak"
fi
# ensure the door-collision patch pak is deployed (base-pak SM_SecurityDoor ships prim-less;
# only a _P patch pak can override the base pak -- map paks have LOWER pak order than base)
if [ ! -f "$PAKS_DIR/UT4CollisionFixes-Mac_P.pak" ] && [ -f "$HERE/UT4CollisionFixes-Mac_P.pak" ]; then
  cp "$HERE/UT4CollisionFixes-Mac_P.pak" "$PAKS_DIR/UT4CollisionFixes-Mac_P.pak"
  echo "  deployed UT4CollisionFixes-Mac_P.pak (door-panel collision override)"
fi
GUARD_FAIL=0
for pak in "$PAKS_DIR"/*.pak; do
  base="$(basename "$pak" .pak)"
  case "$base" in
    UnrealTournament-*|Engine-*) continue ;;    # treated as stock, always accepted
    *-*) ;;                                      # has a dash: reaches the accept branch
    *) echo "  FAIL: $base.pak has NO dash in its name -> client will UNMOUNT it + show 'Could Not Load Custom Content'"; GUARD_FAIL=1 ;;
  esac
  # a stale <dashless>-version.txt from an older build would force a version compare and reject
  dashless="${base%-*}"
  vf="$STAGED_APP/Contents/UE/UnrealTournament/$dashless-version.txt"
  if [ -f "$vf" ]; then
    echo "  WARN: $vf exists; it must match the client network version or $base.pak is rejected"
  fi
done
[ "$GUARD_FAIL" = 0 ] || { echo "FATAL: pak naming fails UT custom-content check"; exit 5; }
echo "  compat guard OK: all paks pass CheckVersionOfPakFile naming rules"

echo "### [6/6] re-sign staged app UNSANDBOXED (com.itpick.UnrealTournament58) ~2min"
codesign --force --deep --sign - --identifier com.itpick.UnrealTournament58 \
  --entitlements "$ENTITLEMENTS" "$STAGED_APP"
echo "  verify:"
codesign -d --entitlements - "$STAGED_APP" 2>/dev/null | grep -iE "app-sandbox|identifier" || true
codesign -dvv "$STAGED_APP" 2>&1 | grep -iE "^Identifier|^Signature" || true
echo "### recook_mac DONE: $MAP  (pak=$PAK_DEST)"
