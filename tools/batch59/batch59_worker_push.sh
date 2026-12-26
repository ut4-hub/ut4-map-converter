#!/usr/bin/env bash
# batch59_worker_push.sh <worker id> <build host user@ip> <build host base dir> <map list file> [label]
# A build worker that runs ON THE BATCH HOST (host-a) and builds on a host it can ssh to but that cannot ssh back (host-c:
# host-a -> host-c works, host-c -> host-a has no key).  Everything the remote worker (batch59_worker_remote.sh) does by ssh to the
# batch host happens here locally; only the build and the hand-off staging run on the build host:
#   claim    local atomic mkdir work-mapport/batch59/claims/<Map>; owner line "<label> <time> built on <host> in <dir>" (the
#            checker reads the dir from it); BATCH_STOP / BATCH_STOP.<id> in $MAPPORT_DATA stop it between maps
#   source   rsync mapsrc-out/<Map> (+ the map's viewpoints.json when there is one) to the build host
#   build    ssh: build_from_mapsrc.sh with the build host's own environment (its mapport_host.env), Linux only.  It runs
#            DETACHED on the host (log + exit code file under <dir>/state/), so a broken ssh connection does not kill it;
#            this script polls for the exit code
#   after    rsync back recovered/<Map>/, the build log and the leg logs/statuses; hand-off staged ON the build host
#            (stage_handoff.sh needs its content tree; its /mnt/ut4-ddc share is the same NFS share); results line,
#            buildwarn/fatal, ready_record.py (PENDING, never ready: --hold) and the check queue file are written here
# A transfer or ssh failure is NOT a map failure: no record, the claim stays, one line in batch59/host_alerts.tsv
# (time, label, map, reason), the transfer is retried, never the build.  After the retries the worker stops; started again
# it finishes the maps whose claim it owns and whose build is done ("pushstate" file in the claim) before it claims anything new.
# Env: PUSH_RETRIES (default 5), PUSH_SLEEP (seconds between retries, 30), PUSH_POLL (poll interval for the build, 60),
#      MAPPORT_LIST_REMOTE does not apply (the list is a local file); MAPPORT_HANDOFF (hand-off root ON the build host).
# No keys are created or copied; it uses the ssh access that exists.
set -uo pipefail
HERE="$(cd "$(dirname "$(readlink -f "$0")")" && pwd)"; [ -f "$HERE/mapport_env.sh" ] || HERE="$(cd "$HERE/../.." && pwd)"
export MAPPORT_WORKER_ID="${1:?worker id}"; BH="${2:?build host user@ip}"; BD="${3:?build host base dir}"; LIST="${4:?map list file}"; LBL="${5:-n$MAPPORT_WORKER_ID}"
. "$HERE/mapport_env.sh"
. "$HERE/map_name_ok.sh"
W=$MAPPORT_WORK; B=$W/batch59; ROOT=$MAPPORT_DATA/mapsrc-out; mkdir -p "$B/claims" "$B/logs" "$B/checkq"
TSV=$B/results.tsv; ALERTS=$B/host_alerts.tsv
RETRIES=${PUSH_RETRIES:-5}; PSLEEP=${PUSH_SLEEP:-30}; POLL=${PUSH_POLL:-60}
HAND="${MAPPORT_HANDOFF:-/mnt/ut4-ddc/handoff}"
SSHO=(-o BatchMode=yes -o ConnectTimeout=20 -o ServerAliveInterval=30 -o ServerAliveCountMax=4)
stopped() { [ -f "$MAPPORT_DATA/BATCH_STOP" ] || [ -f "$MAPPORT_DATA/BATCH_STOP.$MAPPORT_WORKER_ID" ]; }
alert() { printf '%s\t%s\t%s\t%s\n' "$(date -u +%FT%TZ)" "$LBL" "$1" "$2" >> "$ALERTS"; echo "ALERT $1: $2"; }
# hsh <command>: run on the build host; 255 (connection) is retried, stdin never read
hsh() { local i rc=255; for i in $(seq "$RETRIES"); do ssh "${SSHO[@]}" -n "$BH" "$1"; rc=$?; [ $rc -ne 255 ] && return $rc; sleep "$PSLEEP"; done; return $rc; }
# hcopy <rsync args...>: rsync with the same retry
hcopy() { local i rc=1; for i in $(seq "$RETRIES"); do rsync -e "ssh ${SSHO[*]}" "$@"; rc=$?; [ $rc -eq 0 ] && return 0; sleep "$PSLEEP"; done; return $rc; }
# the build host's environment around one command
henv() { echo "cd $BD && . ./mapport_host.env && export MAPPORT_WORKER_ID=$MAPPORT_WORKER_ID MAPPORT_BAKE_LOCK=$BD/work-mapport/batch59/bake.lock MAPPORT_NAV_SOFT=1 MAPPORT_COLLISION_SOFT=1 MAPPORT_AUDIT_SOFT=1 MAPPORT_VISMESH_SOFT=1 && . ut4-map-converter/mapport_env.sh && $1"; }
preflight() { local n=0; until hsh "cd $BD && . ./mapport_host.env && [ ! -x ./mapport_mounts.sh ] || ./mapport_mounts.sh"; do
    n=$((n+1)); echo "PREFLIGHT FAILED $(date -u +%FT%TZ) on $BH (attempt $n): claiming nothing, retry in 120 s"; [ $n = 1 ] && alert "-" "preflight failed on $BH"; stopped && return 1; sleep 120; done; return 0; }
# pull_map <Map> <rc> <t0>: everything after the build.  Returns 1 when a transfer failed (nothing recorded then).
pull_map() {
  local M="$1" rc="$2" t0="$3" O X=() up=0 ST lit cook pak P mb line ok fatal why
  [ -f "$B/list.txt" ] && while read -r O; do case "$O" in "$M"[-_]*) X+=(--exclude="$O[-_.]*");; esac; done < "$B/list.txt"
  mkdir -p "$MAPPORT_RECOVERED/$M"
  hsh "[ -d $BD/recovered/'$M' ]" && { hcopy -a "$BH:$BD/recovered/$M/" "$MAPPORT_RECOVERED/$M/" || up=1; }
  hcopy -rtO "${X[@]}" --include="${M}_*.txt" --include="${M}_*.log" --include="${M}_*.tsv" --include="${M}_rebake.status" --include="${M}-selfaudit.txt" --include="${M}-closure.txt" --exclude='*' "$BH:$BD/work-mapport/" "$W/" || up=1
  hcopy -t "$BH:$BD/work-mapport/batch59/logs/$M.log" "$B/logs/" || up=1
  [ $up = 0 ] || { alert "$M" "transfer back from $BH failed after $RETRIES tries; built rc=$rc, claim kept, nothing recorded"; echo "built" > "$B/claims/$M/pushstate"; return 1; }
  ST="$W/${M}_rebake.status"; g() { grep -aoE "$1" "$ST" 2>/dev/null | tail -1 | awk '{print $NF}'; }
  lit=$(g 'LIGHTING (OK|FAILED)'); cook=$(g 'COOK Linux (OK|FAILED)'); pak=$(g 'PAK Linux (OK|FAILED)')
  P="$MAPPORT_RECOVERED/$M/paks/$M-Recovered-LinuxNoEditor.pak"; mb=""; [ -s "$P" ] && mb=$(( $(stat -c %s "$P") / 1048576 ))
  line=$(printf '%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s' "$M" "$LBL" "$rc" "${lit:--}" "${cook:--}" "${pak:--}" "$mb" "$(( $(date +%s)-t0 ))" "$(date -u +%FT%TZ)")
  ok=0; [ "$lit" = OK ] && [ "$cook" = OK ] && [ "$pak" = OK ] && [ -s "$P" ] && [ -s "$MAPPORT_RECOVERED/$M/viewpoints.json" ] && ok=1
  printf '%s\n' "$line" >> "$TSV"
  local REC="${MAPPORT_RECORD_HOST:-$(id -un)@$(hostname -I | awk '{print $1}')}"
  if [ $ok = 1 ]; then
    python3 "$HERE/ready_record.py" "$M" --mapsrc "$ROOT/$M" --origin mapsrc --host "$REC" --hold "built; awaiting the client check" >/dev/null
    # hand-off staged on the build host (its content tree has the editor assets), into the shared share it mounts
    HW="HANDOFF-CHECK FAIL the level was not handed off"; for _t in 1 2 3; do hsh "$(henv "bash ut4-map-converter/stage_handoff.sh '$M' '$HAND' > work-mapport/batch59/logs/'$M'.handoff.log 2>&1")" && { HW=""; break; }; sleep "${HANDOFF_RETRY_S:-30}"; done
    hcopy -t "$BH:$BD/work-mapport/batch59/logs/$M.handoff.log" "$B/logs/" || true
    { bash "$W/buildwarn_lines.sh" "$ST" || echo "BUILDWARN-CHECK FAIL buildwarn_lines.sh did not run"; [ -z "$HW" ] || echo "$HW"; } > "$B/claims/$M/buildwarn"
    : > "$B/checkq/$M"
  else
    fatal=$(grep -aE "FATAL|KILLED" "$B/logs/$M.log" | tail -1 | cut -c1-160); printf '%s' "$fatal" > "$B/claims/$M/fatal"
    why="build incomplete: convert_rc=$rc lighting=${lit:--} cook=${cook:--} pak=${pak:--}"
    python3 "$HERE/ready_record.py" "$M" --mapsrc "$ROOT/$M" --host "$REC" --fail "$(printf '%s' "$why $fatal" | tr -d "'")" >/dev/null
  fi
  echo done > "$B/claims/$M/pushstate"; return 0
}
# a build that finished while this worker was away (pushstate=built): pull it, then go on
for c in "$B"/claims/*/; do M=$(basename "$c"); [ "$(cat "$c/pushstate" 2>/dev/null)" = built ] || continue
  grep -q "^$LBL " "$c/owner" 2>/dev/null || continue
  rc=$(hsh "cat $BD/state/'$M'.rc 2>/dev/null") || continue; echo "resuming the transfer of $M (rc=$rc)"
  pull_map "$M" "${rc:-1}" "$(date +%s)" || { echo "FATAL: still cannot fetch $M from $BH"; exit 1; }
done
[ -f "$TSV" ] || printf 'map\tworker\tconvert_rc\tlighting\tcook\tpak\tpak_mb\tsecs\tfinished_utc\n' > "$TSV"
cp "$LIST" "$B/list.$LBL.txt" 2>/dev/null
preflight || { echo "BATCH_STOP seen while the preflight failed"; exit 1; }
while read -r M <&3; do
  [ -n "$M" ] || continue
  stopped && { echo "BATCH_STOP seen"; break; }
  grep -qxF -- "$M" "$MAPPORT_DATA/batch59_skip.txt" 2>/dev/null && continue
  [ -d "$ROOT/$M/mapsrc" ] || { echo "ERROR $M: listed in $LIST but no mapsrc under $ROOT"
    cut -f3 "$B/nosrc.tsv" 2>/dev/null | grep -qxF -- "$M" || printf '%s\t%s\t%s\t%s\n' "$(date -u +%FT%TZ)" "$LBL" "$M" "$LIST" >> "$B/nosrc.tsv"; continue; }
  nm=$(map_name_ok "$M" 2>&1) || { echo "ERROR $M: $nm"; printf '%s\t%s\t%s\t%s\n' "$(date -u +%FT%TZ)" "$LBL" "$M" "$(printf '%s' "$nm" | tr -d "'" | cut -c1-160)" >> "$B/badname.tsv"; continue; }
  [ -d "$B/claims/$M" ] && continue                      # claimed or done: look before the preflight; mkdir below decides
  preflight || { echo "BATCH_STOP seen while the preflight failed"; break; }
  mkdir "$B/claims/$M" 2>/dev/null || continue
  echo "$LBL $(date -u +%FT%TZ) built on $(hsh hostname 2>/dev/null || echo "$BH") in $BD" > "$B/claims/$M/owner"; echo built-pending > "$B/claims/$M/pushstate"
  # source (and the map's viewpoints.json, which viewpoints.py merges), then the detached build
  rel() { rm -rf "$B/claims/$M"; }
  hsh "mkdir -p $BD/mapsrc-out $BD/recovered/'$M' $BD/state $BD/work-mapport/batch59/logs" \
    && hcopy -a --delete "$ROOT/$M/" "$BH:$BD/mapsrc-out/$M/" || { echo "skip $M: cannot copy its mapsrc to $BH - claim released"; alert "$M" "cannot copy the mapsrc to $BH; claim released"; rel; break; }
  [ -s "$MAPPORT_RECOVERED/$M/viewpoints.json" ] && { hcopy -t "$MAPPORT_RECOVERED/$M/viewpoints.json" "$BH:$BD/recovered/$M/" || true; }
  t0=$(date +%s)
  INNER="bash ut4-map-converter/build_from_mapsrc.sh mapsrc-out/$M --engine \$MAPPORT_UE --platform Linux > work-mapport/batch59/logs/$M.log 2>&1; echo \$? > state/$M.rc"
  hsh "rm -f $BD/state/$M.rc $BD/work-mapport/${M}_rebake.status; ( $(henv "setsid nohup bash -c '$INNER'") ) > /dev/null 2>&1 < /dev/null &" \
    || { echo "FATAL: could not start the build of $M on $BH"; alert "$M" "could not start the build on $BH; claim released"; rel; break; }
  rc=""; until [ -n "$rc" ]; do sleep "$POLL"; rc=$(ssh "${SSHO[@]}" -n "$BH" "cat $BD/state/'$M'.rc 2>/dev/null" 2>/dev/null | tr -d ' \n'); done
  echo built > "$B/claims/$M/pushstate"
  pull_map "$M" "$rc" "$t0" || { echo "FATAL: could not fetch $M from $BH; claim kept (pushstate=built); restart this worker to finish it"; break; }
done 3< "$LIST"
echo "worker $MAPPORT_WORKER_ID ($LBL) finished $(date -u +%FT%TZ)"
