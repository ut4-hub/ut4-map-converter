#!/usr/bin/env bash
# utcc_redump.sh [-j N] [-b BATCH]   re-dump, IN PLACE, the maps listed in $UTCC_DATA/utcc-stage/redump_maps.txt with the
# dumper build in $REDUMP_DLL (cube texture pixels + static parameters), then re-export + verify each and write its
# mapsrc-only record.  A map is finished when extract/<Map>/REDUMP_V2 exists (only written after the new export is
# LOSSLESS); until then utcc_records.py writes no record for it.  Resumable; stop: touch utcc-stage/REDUMP_STOP.
# A map whose dump fails at the batch cap is retried alone with REDUMP_MEM_BIG, then REDUMP_MEM_HUGE (if that much is free).
set -uo pipefail
HERE="$(cd "$(dirname "$(readlink -f "$0")")" && pwd)"; REPO="$(dirname "$(dirname "$HERE")")"
: "${UTCC_DATA:=/mnt/nvme/ut4/mapport}"; cd "$UTCC_DATA" && . ./mapport_host.env
J=3; B=12; while [ $# -gt 0 ]; do case "$1" in -j) J=$2; shift 2;; -b) B=$2; shift 2;; *) shift;; esac; done
S="$UTCC_DATA/utcc-stage"; LIST="$S/redump_maps.txt"
: "${REDUMP_DLL:=$S/dumper-build/publish/umapdump.dll}" "${REDUMP_MEM:=4g}" "${REDUMP_MEM_BIG:=12g}" "${REDUMP_MEM_HUGE:=15g}" "${REDUMP_CPUS:=4}"
export MAPPORT_EXTRACT="$UTCC_DATA/extract" MAPPORT_DUMPER_DLL="$REDUMP_DLL" MAPPORT_DUMPER_CPUS="$REDUMP_CPUS"
C=$(git -C "$REPO" rev-parse --short HEAD 2>/dev/null || echo unknown)
log() { echo "$(date -u +%FT%TZ) $*"; }
pak_of() { local m="$1" md5 p; md5=$(cat "extract/$m/pak.md5" 2>/dev/null)     # the SAME pak the map was first dumped from
  for p in $(find "$MAPPORT_PAKS" -maxdepth 2 \( -name "$m-WindowsNoEditor.pak" -o -name "$m.pak" \) | sort); do
    [ -z "$md5" ] || [ "$(md5sum "$p" | cut -d' ' -f1)" = "$md5" ] && { echo "$p"; return; }; done; }
# extract_batch.sh calls a map DONE when actors.json and packages.json exist; in place they always do (the old dump),
# so a dump that died half way would pass.  A re-dump only counts when all three final files were rewritten.
fresh() { local d="extract/$1"; [ -f "$d/DONE" ] && [ "$d/actors.json" -nt "$S/.redump_mark" ] && [ "$d/packages.json" -nt "$S/.redump_mark" ] && [ "$d/manifest.json" -nt "$S/.redump_mark" ] \
  && ! grep -aq "Out of memory\|^Killed" "$d/extract.log"; }
avail() { awk '/MemAvailable/{print int($2/1048576)}' /proc/meminfo; }
log "redump start commit=$C dll=$(sha256sum "$REDUMP_DLL" | cut -c1-12) j=$J cap=$REDUMP_MEM list=$(wc -l < "$LIST")"
while [ ! -f "$S/REDUMP_STOP" ]; do
  mapfile -t TODO < <(while read -r m; do [ -n "$m" ] && [ ! -f "extract/$m/REDUMP_V2" ] && [ ! -f "extract/$m/REDUMP_FAILED" ] && echo "$m"; done < "$LIST" | head -"$B")
  [ ${#TODO[@]} -eq 0 ] && break
  PAKS=(); NAMES=()
  for m in "${TODO[@]}"; do p=$(pak_of "$m"); if [ -z "$p" ]; then log "FAIL $m: source pak not found"; touch "extract/$m/REDUMP_FAILED"; continue; fi
    rm -f "extract/$m/DONE"; PAKS+=("$p"); NAMES+=("$m"); done
  [ ${#PAKS[@]} -eq 0 ] && continue
  touch "$S/.redump_mark"; sleep 1
  MAPPORT_DUMPER_MEM="$REDUMP_MEM" nice -n 10 bash "$REPO/extract_batch.sh" -j "$J" "${PAKS[@]}" | grep -E "^(OK|FAIL)" | cut -c1-160
  for i in "${!NAMES[@]}"; do m=${NAMES[$i]}; fresh "$m" && continue
    for cap in "$REDUMP_MEM_BIG" "$REDUMP_MEM_HUGE"; do
      [ "$(avail)" -ge $(( ${cap%g} + 2 )) ] || { log "skip $m at $cap: $(avail)G available"; continue; }
      log "retry $m cap=$cap"; rm -f "extract/$m/DONE"; MAPPORT_DUMPER_MEM="$cap" nice -n 10 bash "$REPO/extract_batch.sh" -j 1 "${PAKS[$i]}" | grep -E "^(OK|FAIL)" | cut -c1-160
      fresh "$m" && break
    done
  done
  OK=(); for m in "${NAMES[@]}"; do if fresh "$m"; then OK+=("$m"); else log "FAIL $m: re-dump incomplete (old dump files may remain; the old export stands)"; touch "extract/$m/REDUMP_FAILED"; fi; done
  if [ ${#OK[@]} -gt 0 ]; then
    ONLY=$(IFS=,; echo "${OK[*]}")
    nice -n 10 python3 "$REPO/mapsrc_batch.py" extract mapsrc-out --only "$ONLY" --commit "$C" \
        ${MAPPORT_CATALOG:+--catalog "$MAPPORT_CATALOG"} ${MAPPORT_MANIFEST:+--manifest "$MAPPORT_MANIFEST"} 2>&1 | grep -v "LOSSLESS" | cut -c1-200
    for m in "${OK[@]}"; do
      if python3 -c 'import json,sys; p=json.load(open(sys.argv[1])); sys.exit(0 if p["audit"]["roundtrip_lossless"] is True and p["tools"]["converter_commit"]==sys.argv[2] else 1)' "mapsrc-out/$m/mapsrc/provenance.json" "$C" 2>/dev/null
      then touch "extract/$m/REDUMP_V2"; else log "FAIL $m: new export not LOSSLESS"; touch "extract/$m/REDUMP_FAILED"; fi
    done
  fi
  bash "$HERE/utcc_status.sh" records > "$S/status.last" 2>&1
  log "progress: v2=$(ls extract/*/REDUMP_V2 2>/dev/null | wc -l) failed=$(ls extract/*/REDUMP_FAILED 2>/dev/null | wc -l) of $(wc -l < "$LIST")  avail=$(avail)G"
done
log "redump exit ($([ -f "$S/REDUMP_STOP" ] && echo stop file || echo list done))"
