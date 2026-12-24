#!/usr/bin/env bash
# utcc_worker.sh [-j N]   extraction/export worker: picks up paks as they arrive in
# $MAPPORT_PAKS, runs the editor-free extraction (extract_batch.sh, skips maps
# already DONE) and the mapsrc export + verify (mapsrc_batch.py --skip-done),
# then sleeps.  Stop it with:  touch $MAPPORT_DATA/WORKER_STOP
# Paks may sit directly in $MAPPORT_PAKS or in per-download sub-directories.
# A pak is only picked up once it has not changed for 2 minutes (still downloading).
set -o pipefail
HERE="$(cd "$(dirname "$(readlink -f "$0")")" && pwd)"
. "$HERE/mapport_env.sh"
J=2; [ "${1:-}" = "-j" ] && J=$2
: "${MAPPORT_EXTRACT:=$MAPPORT_DATA/extract}"; : "${MAPPORT_MAPSRC_OUT:=$MAPPORT_DATA/mapsrc-out}"
export MAPPORT_EXTRACT
C=$(git -C "$HERE" rev-parse --short HEAD 2>/dev/null || echo unknown)
while [ ! -f "$MAPPORT_DATA/WORKER_STOP" ]; do
  mapfile -t NEW < <(find "$MAPPORT_PAKS" -maxdepth 3 -name '*.pak' -mmin +2 2>/dev/null | sort | while read -r p; do
      m=$(basename "$p"); m=${m%-WindowsNoEditor.pak}; m=${m%.pak}; [ -f "$MAPPORT_EXTRACT/$m/DONE" ] && continue
      # several workers share one queue by a deterministic split on the download id
      # (the pak's parent dir): MAPPORT_SHARD_MOD=3 MAPPORT_SHARD_KEEP="1 2"
      if [ -n "${MAPPORT_SHARD_MOD:-}" ]; then
        id=$(basename "$(dirname "$p")"); case "$id" in ''|*[!0-9]*) id=0;; esac
        case " ${MAPPORT_SHARD_KEEP:-} " in *" $((id % MAPPORT_SHARD_MOD)) "*) ;; *) continue;; esac
      fi
      echo "$p"; done)
  if [ -n "${MAPPORT_MANIFEST:-}" ]; then
    # the manifest decides: only status=ok rows are processed; no manifest yet => wait
    if [ ! -s "$MAPPORT_MANIFEST" ]; then echo "$(date +%FT%T) waiting for $MAPPORT_MANIFEST"; sleep 120; continue; fi
    if [ ${#NEW[@]} -gt 0 ]; then mapfile -t NEW < <(python3 "$HERE/manifest_tsv.py" filter "$MAPPORT_MANIFEST" "${NEW[@]}"); fi
  fi
  if [ ${#NEW[@]} -gt 0 ]; then
    echo "$(date +%FT%T) extracting ${#NEW[@]} new paks"
    bash "$HERE/extract_batch.sh" -j "$J" "${NEW[@]}" | grep -E "^(OK|FAIL)" || true
    # a huge map (100k+ exports) can exceed the per-dumper memory cap: retry those
    # ONE at a time with the big cap, once (marker file), now that the batch is idle
    for pak in "${NEW[@]}"; do
      m=$(basename "$pak"); m=${m%-WindowsNoEditor.pak}; m=${m%.pak}; d="$MAPPORT_EXTRACT/$m"
      if [ ! -f "$d/DONE" ] && [ ! -f "$d/RETRIED_BIG" ] && grep -aq "Out of memory\|Killed" "$d/extract.log" 2>/dev/null; then
        touch "$d/RETRIED_BIG"; echo "$(date +%FT%T) retry $m with ${MAPPORT_DUMPER_MEM_BIG:-12g}"
        MAPPORT_DUMPER_MEM="${MAPPORT_DUMPER_MEM_BIG:-12g}" bash "$HERE/extract_batch.sh" -j 1 "$pak" | grep -E "^(OK|FAIL)" || true
      fi
    done
    python3 "$HERE/mapsrc_batch.py" "$MAPPORT_EXTRACT" "$MAPPORT_MAPSRC_OUT" --skip-done --commit "$C" \
      ${MAPPORT_CATALOG:+--catalog "$MAPPORT_CATALOG"} ${MAPPORT_MANIFEST:+--manifest "$MAPPORT_MANIFEST"} | tail -3
    echo "$(date +%FT%T) totals: extracted=$(ls "$MAPPORT_EXTRACT"/*/DONE 2>/dev/null | wc -l) mapsrc=$(ls -d "$MAPPORT_MAPSRC_OUT"/*/mapsrc 2>/dev/null | wc -l)"
  fi
  sleep 120
done
echo "$(date +%FT%T) WORKER_STOP seen - exiting"
