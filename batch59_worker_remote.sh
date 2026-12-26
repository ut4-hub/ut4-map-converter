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
. "$HERE/map_name_ok.sh"                              # the one name rule, checked before the claim
. "$HERE/batch59_remote_lib.sh"                       # RB, rsh, rwrite, rcopy, remote_push, remote_pending
export MAPPORT_BAKE_LOCK="$B/bake.lock" MAPPORT_NAV_SOFT=1 MAPPORT_COLLISION_SOFT=1 MAPPORT_AUDIT_SOFT=1 MAPPORT_VISMESH_SOFT=1
PRE="${MAPPORT_PREFLIGHT:-$MAPPORT_DATA/mapport_mounts.sh}"
stopped() { [ -f "$MAPPORT_DATA/BATCH_STOP" ] || [ -f "$MAPPORT_DATA/BATCH_STOP.$MAPPORT_WORKER_ID" ]; }
# preflight: 0 = host ready; 1 = a stop file appeared while waiting for it
preflight() { [ -x "$PRE" ] || return 0; local n=0; until "$PRE"; do n=$((n+1)); echo "PREFLIGHT FAILED $(date -u +%FT%TZ) ($PRE, attempt $n): claiming nothing, retry in 120 s"; stopped && return 1; sleep 120; done; return 0; }
preflight || { echo "BATCH_STOP seen while the preflight failed"; exit 1; }
# MAPPORT_LIST_REMOTE=<path on the batch host>: work another ordered list (a mass-pass list, a one-map list) instead of
# batch59/list.txt; its local copy gets the worker's label so the main list copy of this host's other workers stays
RL="${MAPPORT_LIST_REMOTE:-$RB/list.txt}"; LL="$B/list.txt"; [ -n "${MAPPORT_LIST_REMOTE:-}" ] && LL="$B/list.$LBL.txt"
rsh "cat $RL" > "$LL.new" && [ -s "$LL.new" ] || { echo "FATAL: cannot fetch $BH:$RL"; exit 1; }
mv "$LL.new" "$LL"
while read -r M <&3; do
  [ -n "$M" ] || continue
  stopped && { echo "BATCH_STOP seen"; break; }
  grep -qxF -- "$M" "$MAPPORT_DATA/batch59_skip.txt" 2>/dev/null && continue
  preflight || { echo "BATCH_STOP seen while the preflight failed"; break; }
  nm=$(map_name_ok "$M" 2>&1) || { echo "ERROR $M: $nm"; rsh "printf '%s\\t%s\\t%s\\t%s\\n' '$(date -u +%FT%TZ)' '$LBL' '$M' '$(printf '%s' "$nm" | tr -d "'" | cut -c1-160)' >> $RB/badname.tsv"; continue; }
  # MAPPORT_MAX_BUNDLE_MB=<n> (default: unset = no limit): a host with a small memory cap does not claim a map whose
  # mapsrc bundle on the batch host is larger than n MiB (or has no bundle: size unknown); the map stays in the queue
  SZ=""; [ -n "${MAPPORT_MAX_BUNDLE_MB:-}" ] && SZ="s=\$(stat -c %s $BD/mapsrc-out/'$M'/'$M'.mapsrc-bundle.tar.gz 2>/dev/null) || { echo NOBUNDLE; exit; }; [ \$s -le $((MAPPORT_MAX_BUNDLE_MB * 1048576)) ] || { echo TOOBIG \$((s / 1048576)) MiB; exit; }; "
  # one round trip: stop file, source present, atomic claim (mkdir fails = someone else has it, or it is done)
  r=$(rsh "[ -f $BD/BATCH_STOP ] && { echo STOP; exit; }; [ -d $BD/mapsrc-out/'$M'/mapsrc ] || { echo NOSRC; exit; }; ${SZ}mkdir $RB/claims/'$M' 2>/dev/null && echo '$LBL $(date -u +%FT%TZ) built on $(hostname) in $MAPPORT_DATA' > $RB/claims/'$M'/owner && echo CLAIMED || echo TAKEN") || { echo "batch host unreachable - stopping before $M"; break; }
  case "$r" in STOP) echo "BATCH_STOP seen on $BH"; break;; NOSRC) echo "ERROR $M: listed in $RL but no mapsrc under $BH:$BD/mapsrc-out"
    rsh "cut -f3 $RB/nosrc.tsv 2>/dev/null | grep -qxF -- '$M' || printf '%s\\t%s\\t%s\\t%s\\n' '$(date -u +%FT%TZ)' '$LBL' '$M' '$RL' >> $RB/nosrc.tsv"; continue;; TOOBIG*|NOBUNDLE) echo "skip $M: bundle $r, limit ${MAPPORT_MAX_BUNDLE_MB:-} MiB (MAPPORT_MAX_BUNDLE_MB) - not claimed"; continue;; CLAIMED) ;; *) continue;; esac
  # the batch host's mapsrc is the source (it is edited there); without a fresh copy the claim is given back
  rcopy -a --delete "$BH:$BD/mapsrc-out/$M/" "$ROOT/$M/" && [ -d "$ROOT/$M/mapsrc" ] || { echo "skip $M: cannot copy its mapsrc - claim released"; rsh "rm -rf $RB/claims/'$M'"; continue; }
  # viewpoints.py merges hand-added viewpoints from the existing file: the batch host's copy is the one people edit
  rsh "[ -s $BD/recovered/'$M'/viewpoints.json ]" && { mkdir -p "$MAPPORT_RECOVERED/$M"; rcopy -t "$BH:$BD/recovered/$M/viewpoints.json" "$MAPPORT_RECOVERED/$M/" || true; }
  t0=$(date +%s); rm -f "$W/${M}_rebake.status"          # a convert that fails must not be judged by an older build's status
  bash "$HERE/build_from_mapsrc.sh" "$ROOT/$M" --engine "$MAPPORT_UE" --platform Linux > "$B/logs/$M.log" 2>&1; rc=$?
  ST="$W/${M}_rebake.status"; g() { grep -aoE "$1" "$ST" 2>/dev/null | tail -1 | awk '{print $NF}'; }
  lit=$(g 'LIGHTING (OK|FAILED)'); cook=$(g 'COOK Linux (OK|FAILED)'); pak=$(g 'PAK Linux (OK|FAILED)')
  P="$MAPPORT_RECOVERED/$M/paks/$M-Recovered-LinuxNoEditor.pak"; mb=""; [ -s "$P" ] && mb=$(( $(stat -c %s "$P") / 1048576 ))
  line=$(printf '%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s' "$M" "$LBL" "$rc" "${lit:--}" "${cook:--}" "${pak:--}" "$mb" "$(( $(date +%s)-t0 ))" "$(date -u +%FT%TZ)")
  ok=0; [ "$lit" = OK ] && [ "$cook" = OK ] && [ "$pak" = OK ] && [ -s "$P" ] && [ -s "$MAPPORT_RECOVERED/$M/viewpoints.json" ] && ok=1
  # outputs, logs and statuses to the batch host, where ready_record.py and the check loop read them
  up=0; REMOTE_LOSS_REPORT_ONLY=1 remote_push "$M" || up=1      # a full build (with a bake) builds other actors than the pak before: reported, not holding
  [ -z "${REMOTE_LOSS_FAIL:-}" ] || { ok=0; lit="${lit:-}"; echo "$REMOTE_LOSS_FAIL"; }
  rcopy -t "$B/logs/$M.log" "$BH:$RB/logs/" || up=1
  if [ $up != 0 ]; then
    # not a map failure: nothing is recorded, the claim stays (owner names this host), the outputs stay here
    echo "FATAL: could not copy $M to $BH (built rc=$rc lighting=${lit:--} cook=${cook:--} pak=${pak:--}); results line not written: $line"; break
  fi
  rwrite "$RB/results.tsv" "$line"$'\n' append
  if [ $ok = 1 ]; then
    remote_pending "$M"
  else
    why="build incomplete: convert_rc=$rc lighting=${lit:--} cook=${cook:--} pak=${pak:--}${REMOTE_LOSS_FAIL:+ $REMOTE_LOSS_FAIL}"
    fatal=$(grep -aE "FATAL|KILLED" "$B/logs/$M.log" | tail -1 | cut -c1-160)
    rwrite "$RB/claims/$M/fatal" "$fatal"
    rsh "cd $BD && . ./mapport_host.env && . ut4-map-converter/mapport_env.sh && python3 ut4-map-converter/ready_record.py '$M' --mapsrc $BD/mapsrc-out/'$M' --host $BH --fail '$(printf '%s' "$why $fatal" | tr -d "'")' >/dev/null"
  fi
done 3< "$LL"
echo "worker $MAPPORT_WORKER_ID ($LBL) finished $(date -u +%FT%TZ)"
