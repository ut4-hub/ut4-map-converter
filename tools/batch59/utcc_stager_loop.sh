#!/usr/bin/env bash
# utcc_stager_loop.sh <list> [<list>...]   run ON the batch host (host-a): keeps ~6 maps of the first list that still
# has unstaged, unclaimed maps staged ahead of the workers (direct pull from the extraction host, read only there).
# Stop: touch $BASE/work-mapport/batch59/mass/STAGER_STOP.   Log: .../mass/stager.log
HERE="$(cd "$(dirname "$(readlink -f "$0")")" && pwd)"; BASE="${UTCC_DSTBASE:-/mnt/nvme/ut4/mapport}"; M=$BASE/work-mapport/batch59/mass
export UTCC_DST=local MODE=pull UTCC_DSTBASE=$BASE UTCC_NEED_RECORD="${UTCC_NEED_RECORD:-/mnt/nvme/ut4/mapport/utcc-stage/ready}"
while [ ! -f "$M/STAGER_STOP" ]; do
  for L in "$@"; do
    # how many maps of this list are staged and not yet claimed = the look-ahead; top it up to ${STAGE_AHEAD:-6}
    ahead=0; while read -r X; do [ -n "$X" ] || continue; [ -d "$BASE/work-mapport/batch59/claims/$X" ] && continue; [ -d "$BASE/mapsrc-out/$X/mapsrc" ] && ahead=$((ahead+1)); done < "$L"
    need=$(( ${STAGE_AHEAD:-6} - ahead )); [ $need -gt 0 ] || break
    out=$(bash "$HERE/utcc_stage.sh" "$L" "$need" 2>&1); echo "$(date -u +%FT%TZ) $(basename "$L") ahead=$ahead: $(printf '%s' "$out" | tr '\n' ';' | cut -c1-400)" >> "$M/stager.log"
    printf '%s' "$out" | grep -q STAGED && break
  done
  sleep "${STAGE_SLEEP:-300}"
done
