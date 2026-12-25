# batch59_remote_lib.sh: source it.  What a build host other than the batch host needs to hand a built map
# over (used by batch59_worker_remote.sh and tools/batch59/finish_map_remote.sh).
# Expects: BH (batch host user@ip), BD (its mapport dir), and mapport_env.sh sourced (MAPPORT_WORK, MAPPORT_RECOVERED).
RB=$BD/work-mapport/batch59                           # on the batch host: claims, results, logs, checkq
SSH=(ssh -o BatchMode=yes -o ConnectTimeout=20)
# rsh <command>: run on the batch host; a connection failure (255) is retried, stdin is never read
rsh() { local i rc=255; for i in 1 2 3 4 5; do "${SSH[@]}" -n "$BH" "$1"; rc=$?; [ $rc -ne 255 ] && return $rc; sleep 30; done; return $rc; }
# rwrite <remote file> <text> [append]: write (or append) one text to a file on the batch host
rwrite() { local i rc=255 op='>'; [ "${3:-}" = append ] && op='>>'; for i in 1 2 3 4 5; do printf '%s' "$2" | "${SSH[@]}" "$BH" "cat $op '$1'"; rc=$?; [ $rc -ne 255 ] && return $rc; sleep 30; done; return $rc; }
# rcopy <rsync args...>: rsync with the same retry
rcopy() { local i rc=1; for i in 1 2 3; do rsync -e "${SSH[*]}" "$@"; rc=$?; [ $rc -eq 0 ] && return 0; sleep 30; done; return $rc; }
# remote_push <Map> [extra rsync args for recovered/<Map>/]: outputs, leg logs and statuses to the batch host, where
# ready_record.py and the check loop read them.  Leg files of ANOTHER map whose name starts with this one's
# (FR-Morbias / FR-Morbias_Gothic; names from the local list copy) stay out.  Returns non-zero when a copy failed.
remote_push() {
  local M="$1" O up=0 X=() W="$MAPPORT_WORK"; shift
  [ -f "$W/batch59/list.txt" ] && while read -r O; do case "$O" in "$M"[-_]*) X+=(--exclude="$O[-_.]*");; esac; done < "$W/batch59/list.txt"
  if [ -d "$MAPPORT_RECOVERED/$M" ]; then rcopy -a "$@" "$MAPPORT_RECOVERED/$M/" "$BH:$BD/recovered/$M/" || up=1; fi
  rcopy -rtO "${X[@]}" --include="${M}_*.txt" --include="${M}_*.log" --include="${M}_rebake.status" --include="${M}-selfaudit.txt" --include="${M}-closure.txt" --exclude='*' "$W/" "$BH:$BD/work-mapport/" || up=1
  return $up
}
# remote_pending <Map> [mapsrc dir on the batch host] [origin] [hold reason]: what a worker does after a good build:
# pending record (ready_record.py runs ON the batch host), hand-off staged HERE (the map's editor assets are in this
# host's content tree), build-time findings into the claim (the checker turns them into "pending"), check queue.
remote_pending() {
  local M="$1" MS="${2:-$BD/mapsrc-out/$1}" OR="${3:-mapsrc}" HOLD="${4:-built; awaiting the client check}" HERE_="$(cd "$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")" && pwd)"
  rsh "cd $BD && . ./mapport_host.env && . ut4-map-converter/mapport_env.sh && python3 ut4-map-converter/ready_record.py '$M' --mapsrc '$MS' --origin $OR --host $BH --hold '$(printf '%s' "$HOLD" | tr -d "'")' >/dev/null"
  bash "$HERE_/stage_handoff.sh" "$M" "${MAPPORT_HANDOFF:-/mnt/ut4-ddc/handoff}" > "$MAPPORT_WORK/batch59/logs/$M.handoff.log" 2>&1 || true
  # MAPPORT_HANDOFF_PUSH=user@host:/dir (default: unset): a host that cannot mount the hand-off share stages into a
  # local MAPPORT_HANDOFF and copies the map's folder there over ssh; STAGED goes last, as consumers wait for it
  if [ -n "${MAPPORT_HANDOFF_PUSH:-}" ] && [ -f "${MAPPORT_HANDOFF:-/mnt/ut4-ddc/handoff}/$M/STAGED" ]; then
    # (no owner/group from this host: the share's setgid dir gives the group; modes as the share's other folders, so its consumers can add their platform dirs)
    { rcopy -rltp --chmod=D2775,F664 --delete --exclude=STAGED "${MAPPORT_HANDOFF:-/mnt/ut4-ddc/handoff}/$M/" "$MAPPORT_HANDOFF_PUSH/$M/" && rcopy -tp --chmod=F664 "${MAPPORT_HANDOFF:-/mnt/ut4-ddc/handoff}/$M/STAGED" "$MAPPORT_HANDOFF_PUSH/$M/" \
      && echo "hand-off pushed to $MAPPORT_HANDOFF_PUSH/$M" || echo "HAND-OFF PUSH FAILED: $MAPPORT_HANDOFF_PUSH/$M"; } >> "$MAPPORT_WORK/batch59/logs/$M.handoff.log" 2>&1
  fi
  rcopy -t "$MAPPORT_WORK/batch59/logs/$M.handoff.log" "$BH:$RB/logs/" || true
  rsh "mkdir -p $RB/claims/'$M'"
  rwrite "$RB/claims/$M/buildwarn" "$(bash "$MAPPORT_WORK/buildwarn_lines.sh" "$MAPPORT_WORK/${M}_rebake.status" || echo "BUILDWARN-CHECK FAIL buildwarn_lines.sh did not run")"
  [ "${REMOTE_NOQ:-0}" = 1 ] || rsh ": > $RB/checkq/'$M'"
}
