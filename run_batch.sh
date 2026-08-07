#!/usr/bin/env bash
# run_batch.sh [start_ts]
#
# Overnight, resumable, continue-on-failure batch over all 124 Blitz paks.
# For each map: run convert_map.sh, record STRUCTURAL PASS/FAIL + the fidelity
# metric (count of unresolved custom refs) + which optional legs it exercised +
# wall-time into batch_results.tsv, and stream progress to batch.log.
#
# Resumable: a map with an existing /mnt/vms/recovered/<Map>/PASS marker is
# skipped, so a re-run continues the tail and never redoes a finished map.
# One bad map is logged and the batch CONTINUES (NOT set -e).
#
# Does NOT publish to ghcr / no OCI push / no Mac cooks. Produces uncooked
# umaps under /mnt/vms/recovered/<Map>/ + the results table only.
set -uo pipefail
W=/mnt/vms/work-mapport
PAKROOT=/mnt/vms/ut4-archive/blitz-maps/paks
REC=/mnt/vms/recovered
TSV=$W/batch_results.tsv
LOG=$W/batch.log
START_TS="${1:-$(date +%Y%m%dT%H%M%S)}"

ts() { date +%Y-%m-%dT%H:%M:%S; }
log() { echo "[$(ts)] $*" | tee -a "$LOG"; }

if [ ! -f "$TSV" ]; then
  printf 'map\tstructural\tfidelity_unresolved\tflag\tdoors\tglass\tlineups\twall_s\ttimestamp\n' > "$TSV"
fi

total=$(ls "$PAKROOT"/*.pak 2>/dev/null | wc -l | tr -d ' ')
log "===== BATCH START (start_ts=$START_TS) over $total paks ====="

done_n=0; pass_n=0; fail_n=0; skip_n=0
for pak in "$PAKROOT"/*.pak; do
  base=$(basename "$pak")
  map=$(echo "$base" | sed -E 's/-(Windows|Linux|Mac)NoEditor\.pak$//; s/\.pak$//')

  if [ -f "$REC/$map/PASS" ]; then
    skip_n=$((skip_n+1))
    log "SKIP  $map (already PASS)"
    continue
  fi

  log "START $map"
  t0=$(date +%s)
  if bash "$W/convert_map.sh" "$map" "$pak" > "$W/${map}_batch.log" 2>&1; then rc=0; else rc=$?; fi
  t1=$(date +%s); wall=$((t1-t0))

  # structural verdict (qa_gate writes the marker; absent => an earlier leg died)
  if grep -q "QA-GATE: PASS" "$W/${map}_qa.txt" 2>/dev/null; then struct=PASS; else struct=FAIL; fi

  # fidelity = unresolved external-ref count (from the deps report)
  fid=$(python3 -c "import json;print(len(json.load(open('$W/$map-deps.json')).get('missing',[])))" 2>/dev/null || echo NA)

  # which optional reconstruction legs actually did something (metric columns)
  flag=n
  grep -q "placed UTRedFlagBase team=0"  "$W/${map}_blitzbases.txt" 2>/dev/null \
    && grep -q "placed UTBlueFlagBase team=1" "$W/${map}_blitzbases.txt" 2>/dev/null && flag=Y
  doors=n;   grep -qE "ref-array props restored=[1-9]"  "$W/${map}_blitzdoors.txt" 2>/dev/null && doors=Y
  glass=n;   grep -qE "restored sheet/cube actors=[1-9]" "$W/${map}_sheets.txt"    2>/dev/null && glass=Y
  lineups=n; grep -qE "zones restored=[1-9]"             "$W/${map}_lineups.txt"   2>/dev/null && lineups=Y

  printf '%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\n' \
    "$map" "$struct" "$fid" "$flag" "$doors" "$glass" "$lineups" "$wall" "$(ts)" >> "$TSV"

  done_n=$((done_n+1))
  if [ "$struct" = PASS ]; then
    mkdir -p "$REC/$map"
    echo "$(ts) fidelity_unresolved=$fid wall=${wall}s" > "$REC/$map/PASS"
    pass_n=$((pass_n+1))
    log "DONE  $map -> PASS  fidelity=$fid flag=$flag doors=$doors glass=$glass lineups=$lineups wall=${wall}s ($done_n done: $pass_n pass/$fail_n fail)"
  else
    fail_n=$((fail_n+1))
    log "DONE  $map -> FAIL  (rc=$rc) fidelity=$fid wall=${wall}s ($done_n done: $pass_n pass/$fail_n fail)"
  fi
done

log "===== BATCH COMPLETE: $pass_n PASS / $fail_n FAIL / $skip_n skipped (of $total) ====="
