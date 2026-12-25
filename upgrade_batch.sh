#!/usr/bin/env bash
# upgrade_batch.sh <recovered root> [--engine <UE tree>] [--platform Linux] [--only A,B] [--mapsrc <mapsrc root>]
# FAST UPGRADE of maps that already exist as uncooked .umap from an older
# engine (the 2026-08 UE5.8 reconstructions under <recovered root>/<Map>/):
# no re-conversion - sync the umap + its SM_*/CollFix/MatFix assets into the
# content tree, let this engine load + resave them, then lighting, nav, cook,
# pak and screenshot viewpoints.  Interim product: a map re-converted from
# mapsrc later REPLACES its upgrade.
# Results: $MAPPORT_WORK/upgrade_batch_<engine>.tsv
#   map origin engine resave lighting nav cook pak pak_mb old_audit secs timestamp
# Resumable (skips maps already in the TSV unless MAPPORT_BATCH_REDO=1).  Stop: touch $MAPPORT_DATA/BATCH_STOP
set -uo pipefail
HERE="$(cd "$(dirname "$(readlink -f "$0")")" && pwd)"
ROOT="${1:?usage: upgrade_batch.sh <recovered root> [--engine tree] [--platform P] [--only A,B] [--mapsrc root]}"; shift
PLAT=Linux; ONLY=""; MSRC=""
while [ $# -gt 0 ]; do case "$1" in
  --engine) export MAPPORT_UE="$2"; shift 2;; --platform) PLAT="$2"; shift 2;;
  --only) ONLY=",$2,"; shift 2;; --mapsrc) MSRC="$2"; shift 2;; *) echo "unknown arg $1"; exit 2;; esac; done
. "$HERE/mapport_env.sh"
W=$MAPPORT_WORK; TSV=$W/upgrade_batch_$MAPPORT_UE_VERSION.tsv; RM=$W/render_manifest_$MAPPORT_UE_VERSION.tsv
C=$MAPPORT_CONTENT/RecoveredMaps; mkdir -p "$C/CollFix" "$C/MatFix"
[ -f "$TSV" ] || printf 'map\torigin\tengine\tresave\tlighting\tnav\tcook\tpak\tpak_mb\told_audit\tsecs\ttimestamp\n' > "$TSV"
[ -f "$RM" ] || printf 'map\tpak\tviewpoints\tutcc_id\tsource_url\tmap_url\n' > "$RM"
cat > "$W/_upgrade_resave.py" <<'PY'
import unreal, os, sys
sys.path.insert(0, os.environ.get("MAPPORT_WORK", ""))
import ue_compat as ue
SF = os.environ["MAPPORT_STATUS"]; PKG = os.environ["MAPPORT_OUTPKG"]
w = ue.load_map(PKG)
n = len(ue.actors().get_all_level_actors()) if w else -1
ok = ue.save_map(w, PKG) if w else False
open(SF, "w").write("resave %s actors=%d save=%s\n%s\n" % (ue.banner(), n, ok, "done" if ok else "FAILED"))
PY
for d in "$ROOT"/*/; do
  M=$(basename "$d"); [ -f "$d/$M.umap" ] || continue
  [ -n "$ONLY" ] && case "$ONLY" in *",$M,"*) ;; *) continue;; esac
  [ -f "$MAPPORT_DATA/BATCH_STOP" ] && { echo "BATCH_STOP seen"; break; }
  [ "${MAPPORT_BATCH_REDO:-0}" != 1 ] && grep -q "^$M	" "$TSV" && continue
  t0=$(date +%s)
  # sync the reconstruction into the content tree (flat SM_* next to the umap; clone dirs shared)
  cp -f "$d/$M.umap" "$C/"; cp -f "$d"/SM_*.uasset "$C/" 2>/dev/null
  [ -d "$d/CollFix" ] && cp -n "$d"/CollFix/*.uasset "$C/CollFix/" 2>/dev/null
  [ -d "$d/MatFix" ] && cp -n "$d"/MatFix/*.uasset "$C/MatFix/" 2>/dev/null
  rm -f "$C/${M}_BuiltData.uasset" "$W/${M}_navstatus.txt" "$W/${M}_rebake.status"
  # ut4-map-sources community fixes: `builtdata.mount` names the /Game sub-path
  # where the map expects its (old) built data and preview assets.  Stage them
  # there so the map loads lit; a successful rebake then writes fresh built
  # data next to the map and the old copy simply stops being referenced.
  if [ -f "$d/builtdata.mount" ]; then
    mnt=$(tr -d ' \r\n' < "$d/builtdata.mount")
    [ -n "$mnt" ] && { mkdir -p "$MAPPORT_CONTENT/$mnt"; cp -f "$d"/*.uasset "$MAPPORT_CONTENT/$mnt/" 2>/dev/null; }
  fi
  MAPPORT_OUTPKG="/Game/RecoveredMaps/$M" MAPPORT_STATUS="$W/${M}_resave.txt" MAPPORT_DOCKER_NAME=ut4-upgrade \
    bash "$W/run_editor.sh" "$W/_upgrade_resave.py" "$W/${M}_resave.log" >/dev/null
  rs=$(grep -q "^done" "$W/${M}_resave.txt" 2>/dev/null && echo OK || echo FAIL)
  lit=-; nav=-; cook=-; pak=-; mb=""
  if [ "$rs" = OK ]; then
    MAPPORT_REBAKE_STEPS="prep,bake,nav,closure,cook,pak" bash "$W/rebake.sh" "$M" "$PLAT" > "$W/${M}_upgrade.log" 2>&1
    g() { grep -aoE "$1" "$W/${M}_rebake.status" 2>/dev/null | tail -1; }
    lit=$(g 'LIGHTING (OK|FAILED)' | cut -d' ' -f2); nav=$(head -1 "$W/${M}_navstatus.txt" 2>/dev/null)
    cook=$(g "COOK $PLAT (OK|FAILED)" | awk '{print $3}'); pak=$(g "PAK $PLAT (OK|FAILED)" | awk '{print $3}')
    pf="$MAPPORT_RECOVERED/$M/paks/$M-Recovered-${PLAT}NoEditor.pak"; mb=$([ -s "$pf" ] && du -m "$pf" | cut -f1 || echo "")
    if [ -n "$MSRC" ] && [ -f "$MSRC/$M/mapsrc/map.json" ]; then
      python3 "$HERE/viewpoints.py" "$MSRC/$M" "$MAPPORT_RECOVERED/$M/viewpoints.json" --engine "$MAPPORT_UE_VERSION" --platform "$PLAT" \
        $([ -s "$pf" ] && echo --pak "$pf") >/dev/null 2>&1
      VPJ="$MAPPORT_RECOVERED/$M/viewpoints.json"
      [ -s "$VPJ" ] && { grep -v "^$M	" "$RM" > "$RM.tmp"; mv "$RM.tmp" "$RM"
        python3 -c 'import json,sys; d=json.load(open(sys.argv[1])); p=(d.get("pak") or {}).get("path") or ""; print("\t".join([d["map"], p, sys.argv[1], str(d.get("utcc_id") or ""), d.get("source_url") or "", d["map_url"]]))' "$VPJ" >> "$RM"; }
    fi
  fi
  old=$(grep -aoE 'SELF-AUDIT: [A-Z-]+' "$d/$M-selfaudit.txt" 2>/dev/null | tail -1 | cut -d' ' -f2)
  printf '%s\tupgrade-5.8\t%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\n' "$M" "$MAPPORT_UE_VERSION" "$rs" "${lit:--}" "${nav:--}" "${cook:--}" "${pak:--}" "$mb" "${old:--}" \
    "$(( $(date +%s)-t0 ))" "$(date -u +%FT%TZ)" >> "$TSV"
  tail -1 "$TSV"
done
echo "UPGRADE-BATCH-EXIT $(($(wc -l < "$TSV")-1)) rows in $TSV"
