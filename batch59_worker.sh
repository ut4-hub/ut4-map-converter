#!/usr/bin/env bash
# batch59_worker.sh <worker id> <map list file> <mapsrc root>
# One Linux build worker of the 5.9 catalog batch.  For each map in the list
# (in order) that no worker has claimed: mapsrc -> convert -> bake -> cook ->
# Linux pak, then a PENDING ready record ("awaiting client check"), the
# Windows/Mac hand-off folder, and a line in $B/checkq for the client checker
# (batch59_check.sh), which turns the record into ready / pending / failed.
# Several workers may run on one host: claims are atomic (mkdir), containers
# are named per worker, and Lightmass runs take turns (MAPPORT_BAKE_LOCK).
# Stop: touch $MAPPORT_DATA/BATCH_STOP (finishes the current map).
set -uo pipefail
HERE="$(cd "$(dirname "$(readlink -f "$0")")" && pwd)"
export MAPPORT_WORKER_ID="${1:?worker id}"; LIST="${2:?map list}"; ROOT="${3:?mapsrc root}"
. "$HERE/mapport_env.sh"
: "${SC:=${MAPPORT_SCRIPTS:-$MAPPORT_WORK}}"      # (the clone's mapport_env.sh may be older than this file)
. "$HERE/map_name_ok.sh"            # the one name rule (also in rebake.sh): checked BEFORE the claim
B=$MAPPORT_WORK/batch59; mkdir -p "$B/claims" "$B/logs" "$B/checkq"
export MAPPORT_BAKE_LOCK="$B/bake.lock" MAPPORT_NAV_SOFT=1 MAPPORT_COLLISION_SOFT=1 MAPPORT_AUDIT_SOFT=1 MAPPORT_VISMESH_SOFT=1
TSV=$B/results.tsv; [ -f "$TSV" ] || printf 'map\tworker\tconvert_rc\tlighting\tcook\tpak\tpak_mb\tsecs\tfinished_utc\n' > "$TSV"
HAND="${MAPPORT_HANDOFF:-/mnt/ut4-ddc/handoff}"
while read -r M; do
  [ -n "$M" ] || continue
  [ -f "$MAPPORT_DATA/BATCH_STOP" ] && { echo "BATCH_STOP seen"; break; }
  # never silent: a listed name without a folder is an ERROR here and one line per name in batch59/nosrc.tsv (a map the
  # stager has not brought yet shows up too; utcc_stage.sh says which names have no source at all)
  [ -d "$ROOT/$M/mapsrc" ] || { echo "ERROR $M: listed in $LIST but no mapsrc under $ROOT"
    cut -f3 "$B/nosrc.tsv" 2>/dev/null | grep -qxF -- "$M" || printf '%s\t%s\t%s\t%s\n' "$(date -u +%FT%TZ)" "w$MAPPORT_WORKER_ID" "$M" "$LIST" >> "$B/nosrc.tsv"; continue; }
  # a name the build cannot carry ("+" is handled; spaces, brackets, umlauts are not) is refused before it takes a claim, a convert
  # of 25-45 minutes or a stock file: one line in batch59/badname.tsv, no claim, no record
  map_name_ok "$M" 2> "$B/.badname.$$" || { echo "ERROR $M: $(cat "$B/.badname.$$")"; printf '%s\t%s\t%s\t%s\n' "$(date -u +%FT%TZ)" "w$MAPPORT_WORKER_ID" "$M" "$(cut -c1-160 "$B/.badname.$$")" >> "$B/badname.tsv"; rm -f "$B/.badname.$$"; continue; }
  rm -f "$B/.badname.$$"
  mkdir "$B/claims/$M" 2>/dev/null || continue            # someone else has it (or it is done)
  echo "w$MAPPORT_WORKER_ID $(date -u +%FT%TZ)" > "$B/claims/$M/owner"
  t0=$(date +%s)
  bash "$HERE/build_from_mapsrc.sh" "$ROOT/$M" --engine "$MAPPORT_UE" --platform Linux > "$B/logs/$M.log" 2>&1; rc=$?
  ST="$MAPPORT_WORK/${M}_rebake.status"; g() { grep -aoE "$1" "$ST" 2>/dev/null | tail -1 | awk '{print $NF}'; }
  lit=$(g 'LIGHTING (OK|FAILED)'); cook=$(g 'COOK Linux (OK|FAILED)'); pak=$(g 'PAK Linux (OK|FAILED)')
  P="$MAPPORT_RECOVERED/$M/paks/$M-Recovered-LinuxNoEditor.pak"; mb=""; [ -s "$P" ] && mb=$(( $(stat -c %s "$P") / 1048576 ))
  # a finding that holds the release is shown on the row (10th column, only when there is one): the build itself is not stopped
  NOTE=$(bash "$SC/results_note.sh" "$ST" 2>/dev/null); TAB=$'\t'
  printf '%s\tw%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s%s\n' "$M" "$MAPPORT_WORKER_ID" "$rc" "${lit:--}" "${cook:--}" "${pak:--}" "$mb" "$(( $(date +%s)-t0 ))" "$(date -u +%FT%TZ)" "${NOTE:+$TAB$NOTE}" >> "$TSV"
  if [ "$lit" = OK ] && [ "$cook" = OK ] && [ "$pak" = OK ] && [ -s "$P" ] && [ -s "$MAPPORT_RECOVERED/$M/viewpoints.json" ]; then
    python3 "$HERE/ready_record.py" "$M" --mapsrc "$ROOT/$M" --host "${MAPPORT_RECORD_HOST:-$(id -un)@$(hostname -I | awk '{print $1}')}" --hold "built; awaiting the client check" >/dev/null
    # a failed hand-off (share away, disk full) was ignored: the Windows/Mac cooks and every repair then have no level.  Three tries, then a finding that holds the map
    HOK=0; for _t in 1 2 3; do bash "$HERE/stage_handoff.sh" "$M" "$HAND" > "$B/logs/$M.handoff.log" 2>&1 && { HOK=1; break; }; sleep "${HANDOFF_RETRY_S:-30}"; done
    HW=""; [ $HOK = 1 ] || HW="HANDOFF-CHECK FAIL the level was not handed off: $(tail -1 "$B/logs/$M.handoff.log" | cut -c1-160)"; [ $HOK = 1 ] || printf '%s\t%s\t%s\t%s\n' "$(date -u +%FT%TZ)" "w${MAPPORT_WORKER_ID:-?}" "$M" "HAND-OFF FAILED after 3 tries: $(tail -1 "$B/logs/$M.handoff.log" | cut -c1-160)" >> "$B/host_alerts.tsv"
    # build-time findings the client check cannot see (e.g. meshes with zero normals): the checker turns them into "pending"
    # (every finding of the last rebake run, one shared pattern: buildwarn_lines.sh; a helper that cannot run holds the map)
    { bash "$SC/buildwarn_lines.sh" "$ST" || echo "BUILDWARN-CHECK FAIL buildwarn_lines.sh did not run"; [ -z "$HW" ] || echo "$HW"; } > "$B/claims/$M/buildwarn"
    : > "$B/checkq/$M"
  else
    why="build incomplete: convert_rc=$rc lighting=${lit:--} cook=${cook:--} pak=${pak:--}"
    grep -aE "FATAL|KILLED" "$B/logs/$M.log" | tail -1 | cut -c1-160 > "$B/claims/$M/fatal" 2>/dev/null
    python3 "$HERE/ready_record.py" "$M" --mapsrc "$ROOT/$M" --host "${MAPPORT_RECORD_HOST:-$(id -un)@$(hostname -I | awk '{print $1}')}" --fail "$why $(cat "$B/claims/$M/fatal" 2>/dev/null)" >/dev/null
  fi
done < "$LIST"
echo "worker $MAPPORT_WORKER_ID finished $(date -u +%FT%TZ)"
