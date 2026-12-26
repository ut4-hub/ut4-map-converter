#!/usr/bin/env bash
# build_from_mapsrc.sh <map dir with mapsrc/ + bundle> --engine <UE tree> [--platform Linux]
#                      [--bundle <dir|tar.gz>] [--steps restore,import,rebake] [--with-pak <pak>]
#
# mapsrc v1 (engine-independent source) -> uncooked map for ONE engine tree ->
# lit, cooked, per-platform pak.  No cooked pak is needed.
#
#   restore  mapsrc.py restore: regenerate the dump-shaped level data + the
#            neutral assets the import legs read          (pure python, engine-free)
#   import   convert_map.sh with MAPPORT_FROM_MAPSRC=1    (ENGINE LAYER: the legs
#            are the only code that talks to the editor's python API)
#   rebake   rebake.sh: source lights, Lightmass, nav, cook, pak for --platform
#
# Porting to a new engine = point --engine at its tree (with a matching editor
# image) and fix whatever the engine layer's legs hit; mapsrc and the restore
# step do not change.
set -euo pipefail
HERE="$(cd "$(dirname "$(readlink -f "$0")")" && pwd)"
SRC="${1:?usage: build_from_mapsrc.sh <mapdir> --engine <UE tree> [--platform P]}"; shift
PLAT=Linux; BUNDLE=""; STEPS="restore,import,rebake"; WITHPAK=""
while [ $# -gt 0 ]; do case "$1" in
  --engine) export MAPPORT_UE="$2"; shift 2;;
  --platform) PLAT="$2"; shift 2;;
  --bundle) BUNDLE="$2"; shift 2;;
  --steps) STEPS="$2"; shift 2;;
  --with-pak) WITHPAK="$2"; shift 2;;
  *) echo "unknown arg $1"; exit 2;; esac; done
. "$HERE/mapport_env.sh"
if type ddc_private_begin >/dev/null 2>&1; then ddc_private_begin "build"; trap ddc_private_end EXIT; fi      # private collision folders (a caller's job folder is used when there is one)
: "${SC:=${MAPPORT_SCRIPTS:-$MAPPORT_WORK}}"      # (the clone's mapport_env.sh may be older than this file)
[ -d "$MAPPORT_UE/Engine" ] || { echo "FATAL: --engine $MAPPORT_UE is not a UE tree"; exit 2; }
MS="$SRC"; [ -d "$SRC/mapsrc" ] && MS="$SRC/mapsrc"
MAP=$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["name"])' "$MS/map.json")
VER=$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["mapsrc_version"])' "$MS/map.json")
[ "$VER" = "1" ] || { echo "FATAL: mapsrc_version $VER not supported by this builder"; exit 2; }
if [ -z "$BUNDLE" ]; then
  BUNDLE="$SRC/bundle"; [ -d "$BUNDLE" ] || BUNDLE=$(ls "$SRC"/*.mapsrc-bundle.tar.gz 2>/dev/null | head -1)
fi
[ -e "$BUNDLE" ] || { echo "FATAL: no bundle (pull it: oras pull \$(jq -r .oci.ref $MS/bundle.json))"; exit 2; }
if [ -f "$BUNDLE" ]; then
  want=$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["sha256"])' "$MS/bundle.json")
  got=$(sha256sum "$BUNDLE" | cut -d' ' -f1)
  [ "$want" = "$got" ] || { echo "FATAL: bundle sha256 $got != bundle.json $want"; exit 3; }
fi
W=$MAPPORT_WORK
echo "### build_from_mapsrc $MAP  engine=$MAPPORT_UE platform=$PLAT steps=$STEPS"
case ",$STEPS," in *,restore,*)
  python3 "$HERE/mapsrc.py" restore "$MS" "$BUNDLE" "$W";; esac
ORIGIN=$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1])).get("origin","cooked-pak"))' "$MS/provenance.json" 2>/dev/null || echo cooked-pak)
if [ "$ORIGIN" = "uncooked-source" ]; then
  # Real source: the level IS its T3D.  mapsrc -> T3D -> level factory, BSP
  # rebuilt from the source brushes; no reconstruction legs.  The lights are
  # already the source lights, so the rebake skips its restore step.
  case ",$STEPS," in *,import,*)
    python3 "$HERE/dump_to_t3d.py" "$W/$MAP-actors.json" "$W/$MAP-source.t3d" --package "/Game/MapSrcImport/$MAP"
    MAPPORT_T3D_IN="$W/$MAP-source.t3d" MAPPORT_OUTPKG="/Game/RecoveredMaps/$MAP" MAPPORT_STATUS="$W/${MAP}_t3dsrc.txt" \
      bash "$SC/run_editor.sh" "$SC/import_t3d_source.py" "$W/${MAP}_t3dsrc.log"
    grep -q "^done" "$W/${MAP}_t3dsrc.txt" || { echo "FATAL: T3D source import failed (see $W/${MAP}_t3dsrc.log)"; exit 4; }
    cat "$W/${MAP}_t3dsrc.txt"; mkdir -p "$MAPPORT_RECOVERED/$MAP"; echo "CONVERT OK: $MAP";; esac
  case ",$STEPS," in *,rebake,*)
    MAPPORT_REBAKE_STEPS="${MAPPORT_REBAKE_STEPS:-prep,bake,nav,closure,cook,pak}" MAPPORT_REBAKE_NAV=1 bash "$SC/rebake.sh" "$MAP" "$PLAT";; esac
else
case ",$STEPS," in *,import,*)
  MAPPORT_FROM_MAPSRC=1 bash "$SC/convert_map.sh" "$MAP" ${WITHPAK:+"$WITHPAK"};; esac
case ",$STEPS," in *,rebake,*)
  bash "$SC/rebake.sh" "$MAP" "$PLAT";; esac
fi
# screenshot viewpoints for the renderer (+ the staged pak of this engine/platform when it exists)
mkdir -p "$MAPPORT_RECOVERED/$MAP"
PAKF="$MAPPORT_RECOVERED/$MAP/paks/$MAP-Recovered-${PLAT}NoEditor.pak"
python3 "$HERE/viewpoints.py" "$SRC" "$MAPPORT_RECOVERED/$MAP/viewpoints.json" --engine "$MAPPORT_UE_VERSION" --platform "$PLAT" \
  $([ -s "$PAKF" ] && echo --pak "$PAKF") || echo "WARN: viewpoints.py failed"
echo "### build_from_mapsrc done: $MAP"
