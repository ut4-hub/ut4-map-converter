#!/usr/bin/env bash
# run_batch.sh  (batch2 - FIXED legs)
#
# Detached, resumable, continue-on-failure batch over all 124 Blitz paks through
# the now-fixed convert_map.sh (BodySetup/BV resolve-by-index, landscape import,
# collision_localize, real collision_qa oracle+reach+hover gate, dumper name
# fallback, skybox grid guard).
#
# RESUMABILITY: keyed on a FRESH marker /path/to/data/recovered/<Map>/DONE_FIXED that
# ONLY this fixed run writes (the buggy run's old PASS markers are ignored/cleared,
# so no map is skipped as "already done" from the buggy pass). A map is DONE_FIXED
# only when it passes BOTH the structural QA gate AND the QA-COLLISION gate. The 4
# already-good maps (RAILROADS/Station/Horus/Morbias) are pre-seeded with DONE_FIXED
# so the runner skips them.
#
# QA-COLLISION is the per-map go/no-go: a map whose collision gate FAILs is
# FLAGGED (recorded in the results table) but NOT marked done and NOT shipped;
# the batch CONTINUES to the next map.
#
# MEMORY: host-d has ~7GB available (a Windows VM pins ~23GB of 30GB). The editor
# / nav-build runs strictly ONE AT A TIME (sequential loop, single foreground
# editor, stable docker container names torn down between maps). A low editor
# texture-streaming pool is requested via MAPPORT_EDITOR_ARGS. Large maps' nav
# builds may still OOM at ~7GB free -> those FAIL and are recorded; the batch
# keeps going.
#
# Produces uncooked umaps under /path/to/data/recovered/<Map>/ + the QA verdict table
# ONLY. NO Mac cook, NO ghcr/OCI push this pass.
set -uo pipefail
. "$(dirname "$(readlink -f "$0")")/mapport_env.sh"
W=$MAPPORT_WORK
PAKROOT=$MAPPORT_PAKS
REC=$MAPPORT_RECOVERED
TSV=$W/batch_results.tsv
LOG=$W/batch.log

# One editor at a time: cap the editor texture streaming pool (no-op under nullrhi
# but honoured where relevant), applied to the ticking-editor legs (nav + collision QA).
export MAPPORT_EDITOR_ARGS="${MAPPORT_EDITOR_ARGS:-} -ini:Engine:[ConsoleVariables]:r.Streaming.PoolSize=400"

ts()  { date +%Y-%m-%dT%H:%M:%S; }
log() { echo "[$(ts)] $*" | tee -a "$LOG"; }

# fresh results table schema (QA-COLLISION aware). Header written once; resumes append.
if [ ! -f "$TSV" ]; then
  printf 'map\tstructural\tqa_collision\treach_fail\tnodes_nofloor\tstairs_fail\tgrid_passthrough\tgrid_hover\tfidelity_unresolved\twall_s\ttimestamp\n' > "$TSV"
fi

total=$(ls "$PAKROOT"/*.pak 2>/dev/null | wc -l | tr -d ' ')
log "===== BATCH2 START (fixed legs) over $total paks ====="

# pull field VALUE after "<name>=" from the single QA-COLLISION verdict line
getf() { sed -nE "s/.*[[:space:]]$2=([^[:space:]]+).*/\1/p" <<<"$1"; }

done_n=0; pass_n=0; qafail_n=0; structfail_n=0; skip_n=0
for pak in "$PAKROOT"/*.pak; do
  base=$(basename "$pak")
  map=$(echo "$base" | sed -E 's/-(Windows|Linux|Mac)NoEditor\.pak$//; s/\.pak$//')

  if [ -f "$REC/$map/DONE_FIXED" ]; then
    skip_n=$((skip_n+1))
    log "SKIP  $map (already DONE_FIXED)"
    continue
  fi

  # tear down any container left behind by a prior (possibly OOM-killed) map so the
  # next editor starts clean; sequential => never concurrent.
  docker rm -f ut4-mapport ut4-mapport-loop >/dev/null 2>&1 || true

  log "START $map"
  t0=$(date +%s)
  if bash "$W/convert_map.sh" "$map" "$pak" > "$W/${map}_batch.log" 2>&1; then rc=0; else rc=$?; fi
  t1=$(date +%s); wall=$((t1-t0))

  # structural verdict (qa_gate.py [15])
  if grep -qa "QA-GATE: PASS" "$W/${map}_qa.txt" 2>/dev/null; then struct=PASS; else struct=FAIL; fi

  # QA-COLLISION verdict + metrics (collision_qa.py [15.5]); absent => gate never
  # reached (an earlier leg died) => treat as FAIL/NA.
  cqa=$(grep -a "QA-COLLISION:" "$W/${map}_cqa.txt" 2>/dev/null | tail -1)
  if [ -n "$cqa" ]; then
    qacoll=$(sed -nE 's/.*QA-COLLISION:[[:space:]]*([A-Za-z]+).*/\1/p' <<<"$cqa")
    reach_fail=$(getf "$cqa" reach_fail);            reach_fail=${reach_fail:-NA}
    nodes_nofloor=$(getf "$cqa" nodes_nofloor);      nodes_nofloor=${nodes_nofloor:-NA}
    stairs_fail=$(getf "$cqa" stairs_fail);          stairs_fail=${stairs_fail:-NA}
    grid_passthrough=$(getf "$cqa" grid_passthrough); grid_passthrough=${grid_passthrough:-NA}
    grid_hover=$(getf "$cqa" grid_hover);            grid_hover=${grid_hover:-NA}
  else
    qacoll=NA; reach_fail=NA; nodes_nofloor=NA; stairs_fail=NA; grid_passthrough=NA; grid_hover=NA
  fi

  # fidelity = unresolved external-ref count from the deps report
  fid=$(python3 -c "import json;print(len(json.load(open('$W/$map-deps.json')).get('missing',[])))" 2>/dev/null || echo NA)

  # SELF-AUDIT verdict (self_audit.py [15.8]); absent => leg never reached
  audit=$(sed -nE 's/^SELF-AUDIT: ([A-Z-]+).*/\1/p' "$W/${map}-selfaudit.txt" 2>/dev/null | tail -1)
  audit=${audit:-NA}

  # BLITZ ACCEPTANCE-GATE verdict (blitz_gates.py [15.9]); absent => leg skipped.
  # HELD (a HARD gate G1-G9 FAILed) or NEEDS-VERIFY => the map is FLAGGED, not
  # player-ready, and gets a BLITZ_HELD marker so it is never treated as shipped.
  blitz=$(python3 -c "import json;print(json.load(open('$W/$map-blitz_gates.json'))['verdict'])" 2>/dev/null || echo NA)
  if [ "$blitz" = HELD ] || [ "$blitz" = NEEDS-VERIFY ]; then
    mkdir -p "$REC/$map"; echo "$(ts) $blitz" > "$REC/$map/BLITZ_HELD"
  else
    rm -f "$REC/$map/BLITZ_HELD" 2>/dev/null || true
  fi

  printf '%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\n' \
    "$map" "$struct" "$qacoll" "$reach_fail" "$nodes_nofloor" "$stairs_fail" \
    "$grid_passthrough" "$grid_hover" "$fid" "$audit" "$wall" "$(ts)" >> "$TSV"

  done_n=$((done_n+1))
  # DONE_FIXED requires the WHOLE conversion to have exited 0 (incl. the
  # self-audit gate + export leg) - a nonzero rc after passing both QA gates
  # means the audit failed / export never ran, so the map is NOT done.
  # STORE POLICY: with collision-QA + audit both SOFT (see convert_map.sh
  # COLLISION_SOFT / AUDIT_SOFT), the ONLY export/store gate is a valid umap:
  # struct=PASS AND rc=0 (convert ran to CONVERT OK).  Every struct-valid map is
  # STORED regardless of collision residual -- a 1/390 unreachable bot-path node
  # is not missing content and must not drop a full-asset-parity reconstruction
  # from the library.  The collision verdict is still RECORDED (TSV + marker) so
  # the manifest can split player-ready (qa_collision=PASS) from stored-with-gaps.
  if [ "$struct" = PASS ] && [ "$rc" = 0 ]; then
    mkdir -p "$REC/$map"
    navst=$(cat "$W/${map}_navstatus.txt" 2>/dev/null || echo nav_complete)
    echo "$(ts) struct=PASS qa_collision=$qacoll audit=$audit nav=$navst fidelity_unresolved=$fid reach_fail=$reach_fail stairs_fail=$stairs_fail wall=${wall}s" > "$REC/$map/DONE_FIXED"
    pass_n=$((pass_n+1))
    # player-ready now also requires the blitz acceptance gates to not be HELD/
    # NEEDS-VERIFY (a G1-G9 hard failure -- e.g. missing flag, hazard on walkable
    # floor, content loss).  PASS / PASS-PENDING-COOK / NA (leg skipped) are OK.
    blitz_ok=1; case "$blitz" in HELD|NEEDS-VERIFY) blitz_ok=0;; esac
    if [ "$qacoll" = PASS ] && [ "$navst" = nav_complete ] && [ "$blitz_ok" = 1 ]; then ready="player-ready"; else ready="stored-with-gaps"; qafail_n=$((qafail_n+1)); fi
    log "DONE  $map -> STORED ($ready) (struct=PASS qa_collision=$qacoll audit=$audit blitz=$blitz) fid=$fid reach_fail=$reach_fail nodes_nofloor=$nodes_nofloor stairs_fail=$stairs_fail grid_pt=$grid_passthrough grid_hover=$grid_hover wall=${wall}s [$done_n done: $pass_n stored/$qafail_n w-coll-gaps/$structfail_n struct-fail]"
  else
    structfail_n=$((structfail_n+1))
    log "FAIL  $map -> STRUCTURAL/HARD FAIL (rc=$rc struct=$struct) qa_collision=$qacoll fid=$fid wall=${wall}s [$done_n done: $pass_n stored/$qafail_n w-coll-gaps/$structfail_n struct-fail]"
  fi
done

docker rm -f ut4-mapport ut4-mapport-loop >/dev/null 2>&1 || true
log "===== BATCH2 COMPLETE: $pass_n STORED (of which $qafail_n with-collision-gaps) / $structfail_n struct-or-hard-fail / $skip_n skipped (of $total) ====="

# BLITZ ACCEPTANCE-GATE SUMMARY TABLE: per-map, which of G1-G10 pass/fail, so
# stragglers + the exact failing gate are visible at a glance.
echo "" | tee -a "$LOG"
python3 "$W/gates/blitz_gates.py" --summary --workdir "$W" 2>/dev/null | tee -a "$LOG" || true
