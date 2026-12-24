#!/usr/bin/env bash
# batch59_worker_remote.sh <worker id> <batch host user@ip> <batch host mapport dir> [label]
# A build worker of the 5.9 catalog batch on a SECOND host (see batch59_worker.sh
# for what a worker does).  It builds in its own base dir ($MAPPORT_DATA: own
# content tree, work dir, mapsrc-out copy, recovered/), but claims, results,
# records and the check queue stay on the batch host, the single source of truth
# the check loop and the publisher read:
#   list     fetched once at start from <dir>/work-mapport/batch59/list.txt
#   claim    ssh mkdir <dir>/work-mapport/batch59/claims/<Map>  (atomic across hosts)
#   source   mapsrc-out/<Map> is refreshed from the batch host before the build
#   build    local; Lightmass lock is local (this host has its own cores)
#   after    recovered/<Map>/, the build log, the leg logs and statuses go to the batch
#            host; the results line, buildwarn/fatal and ready_record.py are written
#            THERE; stage_handoff.sh runs HERE (the map's editor assets are in this
#            host's content tree) into the shared hand-off folder; then the checkq file.
# A map built here can only be re-baked here.
# Never taken: maps named in $MAPPORT_DATA/batch59_skip.txt (one per line).
# Stop: touch $MAPPORT_DATA/BATCH_STOP here (every worker of this host), $MAPPORT_DATA/BATCH_STOP.<worker id>
# (one worker), or <dir>/BATCH_STOP on the batch host (finishes the current map).
# Preflight: $MAPPORT_DATA/mapport_mounts.sh (or $MAPPORT_PREFLIGHT), when present, runs at start and before
# every claim (on this host: the read-only engine bind mount and the scratch overlays, which do not survive a
# reboot).  While it fails the worker claims nothing and writes no record: it logs, sleeps and retries.
set -uo pipefail
HERE="$(cd "$(dirname "$(readlink -f "$0")")" && pwd)"
export MAPPORT_WORKER_ID="${1:?worker id}"; BH="${2:?batch host user@ip}"; BD="${3:?batch host mapport dir}"; LBL="${4:-r$MAPPORT_WORKER_ID}"
. "$HERE/mapport_env.sh"
ROOT=$MAPPORT_DATA/mapsrc-out; W=$MAPPORT_WORK
B=$W/batch59; mkdir -p "$B/logs" "$ROOT"            # local: list copy, build logs, bake lock
RB=$BD/work-mapport/batch59                           # on the batch host: claims, results, logs, checkq
export MAPPORT_BAKE_LOCK="$B/bake.lock" MAPPORT_NAV_SOFT=1 MAPPORT_COLLISION_SOFT=1 MAPPORT_AUDIT_SOFT=1 MAPPORT_VISMESH_SOFT=1
HAND="${MAPPORT_HANDOFF:-/mnt/ut4-ddc/handoff}"
SSH=(ssh -o BatchMode=yes -o ConnectTimeout=20)
# rsh <command>: run on the batch host; a connection failure (255) is retried, stdin is never read
rsh() { local i rc=255; for i in 1 2 3 4 5; do "${SSH[@]}" -n "$BH" "$1"; rc=$?; [ $rc -ne 255 ] && return $rc; sleep 30; done; return $rc; }
# rwrite <remote file> <text> [append]: write (or append) one text to a file on the batch host
rwrite() { local i rc=255 op='>'; [ "${3:-}" = append ] && op='>>'; for i in 1 2 3 4 5; do printf '%s' "$2" | "${SSH[@]}" "$BH" "cat $op '$1'"; rc=$?; [ $rc -ne 255 ] && return $rc; sleep 30; done; return $rc; }
# rcopy <rsync args...>: rsync with the same retry
rcopy() { local i rc=1; for i in 1 2 3; do rsync -e "${SSH[*]}" "$@"; rc=$?; [ $rc -eq 0 ] && return 0; sleep 30; done; return $rc; }
PRE="${MAPPORT_PREFLIGHT:-$MAPPORT_DATA/mapport_mounts.sh}"
stopped() { [ -f "$MAPPORT_DATA/BATCH_STOP" ] || [ -f "$MAPPORT_DATA/BATCH_STOP.$MAPPORT_WORKER_ID" ]; }
# preflight: 0 = host ready; 1 = a stop file appeared while waiting for it
preflight() { [ -x "$PRE" ] || return 0; local n=0; until "$PRE"; do n=$((n+1)); echo "PREFLIGHT FAILED $(date -u +%FT%TZ) ($PRE, attempt $n): claiming nothing, retry in 120 s"; stopped && return 1; sleep 120; done; return 0; }
preflight || { echo "BATCH_STOP seen while the preflight failed"; exit 1; }
rsh "cat $RB/list.txt" > "$B/list.txt.new" && [ -s "$B/list.txt.new" ] || { echo "FATAL: cannot fetch $BH:$RB/list.txt"; exit 1; }
mv "$B/list.txt.new" "$B/list.txt"
while read -r M <&3; do
  [ -n "$M" ] || continue
  stopped && { echo "BATCH_STOP seen"; break; }
  grep -qxF -- "$M" "$MAPPORT_DATA/batch59_skip.txt" 2>/dev/null && continue
  preflight || { echo "BATCH_STOP seen while the preflight failed"; break; }
  # one round trip: stop file, source present, atomic claim (mkdir fails = someone else has it, or it is done)
  r=$(rsh "[ -f $BD/BATCH_STOP ] && { echo STOP; exit; }; [ -d $BD/mapsrc-out/'$M'/mapsrc ] || { echo NOSRC; exit; }; mkdir $RB/claims/'$M' 2>/dev/null && echo '$LBL $(date -u +%FT%TZ) built on $(hostname) in $MAPPORT_DATA' > $RB/claims/'$M'/owner && echo CLAIMED || echo TAKEN") || { echo "batch host unreachable - stopping before $M"; break; }
  case "$r" in STOP) echo "BATCH_STOP seen on $BH"; break;; NOSRC) echo "skip $M: no mapsrc under $BH:$BD/mapsrc-out"; continue;; CLAIMED) ;; *) continue;; esac
  # the batch host's mapsrc is the source (it is edited there); without a fresh copy the claim is given back
  rcopy -a --delete "$BH:$BD/mapsrc-out/$M/" "$ROOT/$M/" && [ -d "$ROOT/$M/mapsrc" ] || { echo "skip $M: cannot copy its mapsrc - claim released"; rsh "rm -rf $RB/claims/'$M'"; continue; }
  t0=$(date +%s); rm -f "$W/${M}_rebake.status"          # a convert that fails must not be judged by an older build's status
  bash "$HERE/build_from_mapsrc.sh" "$ROOT/$M" --engine "$MAPPORT_UE" --platform Linux > "$B/logs/$M.log" 2>&1; rc=$?
  ST="$W/${M}_rebake.status"; g() { grep -aoE "$1" "$ST" 2>/dev/null | tail -1 | awk '{print $NF}'; }
  lit=$(g 'LIGHTING (OK|FAILED)'); cook=$(g 'COOK Linux (OK|FAILED)'); pak=$(g 'PAK Linux (OK|FAILED)')
  P="$MAPPORT_RECOVERED/$M/paks/$M-Recovered-LinuxNoEditor.pak"; mb=""; [ -s "$P" ] && mb=$(( $(stat -c %s "$P") / 1048576 ))
  line=$(printf '%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s' "$M" "$LBL" "$rc" "${lit:--}" "${cook:--}" "${pak:--}" "$mb" "$(( $(date +%s)-t0 ))" "$(date -u +%FT%TZ)")
  ok=0; [ "$lit" = OK ] && [ "$cook" = OK ] && [ "$pak" = OK ] && [ -s "$P" ] && [ -s "$MAPPORT_RECOVERED/$M/viewpoints.json" ] && ok=1
  # outputs, logs and statuses to the batch host, where ready_record.py and the check loop read them.
  # Leg files of ANOTHER map whose name starts with this one's (FR-Morbias / FR-Morbias_Gothic) stay out.
  X=(); while read -r O; do case "$O" in "$M"[-_]*) X+=(--exclude="$O[-_.]*");; esac; done < "$B/list.txt"
  up=0
  if [ -d "$MAPPORT_RECOVERED/$M" ]; then rcopy -a "$MAPPORT_RECOVERED/$M/" "$BH:$BD/recovered/$M/" || up=1; fi
  rcopy -rtO "${X[@]}" --include="${M}_*.txt" --include="${M}_*.log" --include="${M}_rebake.status" --include="${M}-selfaudit.txt" --include="${M}-closure.txt" --exclude='*' "$W/" "$BH:$BD/work-mapport/" || up=1
  rcopy -t "$B/logs/$M.log" "$BH:$RB/logs/" || up=1
  if [ $up != 0 ]; then
    # not a map failure: nothing is recorded, the claim stays (owner names this host), the outputs stay here
    echo "FATAL: could not copy $M to $BH (built rc=$rc lighting=${lit:--} cook=${cook:--} pak=${pak:--}); results line not written: $line"; break
  fi
  rwrite "$RB/results.tsv" "$line"$'\n' append
  if [ $ok = 1 ]; then
    rsh "cd $BD && . ./mapport_host.env && . ut4-map-converter/mapport_env.sh && python3 ut4-map-converter/ready_record.py '$M' --mapsrc $BD/mapsrc-out/'$M' --host $BH --hold 'built; awaiting the client check' >/dev/null"
    bash "$HERE/stage_handoff.sh" "$M" "$HAND" > "$B/logs/$M.handoff.log" 2>&1 || true
    rcopy -t "$B/logs/$M.handoff.log" "$BH:$RB/logs/" || true
    # build-time findings the client check cannot see (e.g. meshes with zero normals): the checker turns them into "pending"
    rwrite "$RB/claims/$M/buildwarn" "$(grep -aE "PREP-CHECK FAIL|BAKE-CHECK FAIL" "$ST" | tail -1 | sed 's/^ *//')"
    rsh ": > $RB/checkq/'$M'"
  else
    why="build incomplete: convert_rc=$rc lighting=${lit:--} cook=${cook:--} pak=${pak:--}"
    fatal=$(grep -aE "FATAL|KILLED" "$B/logs/$M.log" | tail -1 | cut -c1-160)
    rwrite "$RB/claims/$M/fatal" "$fatal"
    rsh "cd $BD && . ./mapport_host.env && . ut4-map-converter/mapport_env.sh && python3 ut4-map-converter/ready_record.py '$M' --mapsrc $BD/mapsrc-out/'$M' --host $BH --fail '$(printf '%s' "$why $fatal" | tr -d "'")' >/dev/null"
  fi
done 3< "$B/list.txt"
echo "worker $MAPPORT_WORKER_ID ($LBL) finished $(date -u +%FT%TZ)"
