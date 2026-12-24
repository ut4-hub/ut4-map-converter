#!/usr/bin/env bash
# build_batch.sh <mapsrc root> [--engine <UE tree>] [--platform Linux] [--only A,B] [--steps restore,import,rebake]
# Build every mapsrc map for one engine (umap -> Lightmass -> nav -> cook -> pak),
# one map at a time, resumable.  Per-map results go to
#   $MAPPORT_WORK/build_batch_<engine>.tsv
#   map engine convert qa_gate collision self_audit lighting nav cook pak pak_mb secs timestamp
# Paks are STAGED under $MAPPORT_RECOVERED/<Map>/paks/ - nothing is published.
# Uncooked-origin mapsrc builds through its T3D source (build_from_mapsrc).
# Skips a map already in the TSV unless MAPPORT_BATCH_REDO=1.  Stop: touch $MAPPORT_DATA/BATCH_STOP
set -uo pipefail
HERE="$(cd "$(dirname "$(readlink -f "$0")")" && pwd)"
ROOT="${1:?usage: build_batch.sh <mapsrc root> [--engine tree] [--platform P] [--only A,B]}"; shift
PLAT=Linux; ONLY=""; STEPS="restore,import,rebake"
while [ $# -gt 0 ]; do case "$1" in
  --engine) export MAPPORT_UE="$2"; shift 2;; --platform) PLAT="$2"; shift 2;;
  --only) ONLY=",$2,"; shift 2;; --steps) STEPS="$2"; shift 2;; *) echo "unknown arg $1"; exit 2;; esac; done
. "$HERE/mapport_env.sh"
W=$MAPPORT_WORK; TSV=$W/build_batch_$MAPPORT_UE_VERSION.tsv
export MAPPORT_NAV_SOFT=1 MAPPORT_COLLISION_SOFT=1 MAPPORT_AUDIT_SOFT=1 MAPPORT_VISMESH_SOFT=1
[ -f "$TSV" ] || printf 'map\tengine\tconvert\tqa_gate\tcollision\tself_audit\tlighting\tnav\tcook\tpak\tpak_mb\tsecs\ttimestamp\n' > "$TSV"
for d in "$ROOT"/*/; do
  M=$(basename "$d"); [ -f "$d/mapsrc/map.json" ] || continue
  [ -n "$ONLY" ] && case "$ONLY" in *",$M,"*) ;; *) continue;; esac
  [ -f "$MAPPORT_DATA/BATCH_STOP" ] && { echo "BATCH_STOP seen"; break; }
  [ "${MAPPORT_BATCH_REDO:-0}" != 1 ] && grep -q "^$M	" "$TSV" && continue
  t0=$(date +%s); L=$W/${M}_build.log
  bash "$HERE/build_from_mapsrc.sh" "$d" --engine "$MAPPORT_UE" --platform "$PLAT" --steps "$STEPS" > "$L" 2>&1; rc=$?
  g() { grep -aoE "$1" "$2" 2>/dev/null | tail -1; }
  conv=$(grep -aq "CONVERT OK: $M" "$L" && echo OK || echo "FAIL")
  qa=$(g 'QA-GATE: [A-Z]+' "$W/${M}_qa.txt" | cut -d' ' -f2)
  col=$(g 'QA-COLLISION: [A-Z]+' "$W/${M}_cqa.txt" | cut -d' ' -f2)
  aud=$(g 'SELF-AUDIT: [A-Z-]+' "$W/$M-selfaudit.txt" | cut -d' ' -f2)
  lit=$(g 'LIGHTING (OK|FAILED)' "$W/${M}_rebake.status" | cut -d' ' -f2)
  nav=$(cat "$W/${M}_navstatus.txt" 2>/dev/null | head -1)
  cook=$(g "COOK $PLAT (OK|FAILED)" "$W/${M}_rebake.status" | awk '{print $3}')
  pak=$(g "PAK $PLAT (OK|FAILED)" "$W/${M}_rebake.status" | awk '{print $3}')
  pf="$MAPPORT_RECOVERED/$M/paks/$M-Recovered-${PLAT}NoEditor.pak"
  mb=$([ -s "$pf" ] && du -m "$pf" | cut -f1 || echo "")
  printf '%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\n' "$M" "$MAPPORT_UE_VERSION" "$conv(rc=$rc)" "${qa:--}" "${col:--}" "${aud:--}" \
    "${lit:--}" "${nav:--}" "${cook:--}" "${pak:--}" "$mb" "$(( $(date +%s)-t0 ))" "$(date -u +%FT%TZ)" >> "$TSV"
  tail -1 "$TSV"
  # renderer manifest: map -> cooked pak, viewpoints, UTCC id (original preview)
  RM=$W/render_manifest_$MAPPORT_UE_VERSION.tsv
  [ -f "$RM" ] || printf 'map\tpak\tviewpoints\tutcc_id\tsource_url\tmap_url\n' > "$RM"
  VPJ="$MAPPORT_RECOVERED/$M/viewpoints.json"
  if [ -s "$VPJ" ]; then
    grep -v "^$M	" "$RM" > "$RM.tmp"; mv "$RM.tmp" "$RM"
    python3 -c 'import json,sys; d=json.load(open(sys.argv[1])); p=(d.get("pak") or {}).get("path") or ""; print("\t".join([d["map"], p, sys.argv[1], str(d.get("utcc_id") or ""), d.get("source_url") or "", d["map_url"]]))' "$VPJ" >> "$RM"
  fi
done
echo "BUILD-BATCH-EXIT $(($(wc -l < "$TSV")-1)) rows in $TSV"
