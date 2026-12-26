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
  # the loss guard of the hand-in: the pak lying on the batch host against the new one, before the new one replaces it (loss_handin.sh, the same rule as collision_guard_swap.sh).  FAIL = the new pak
  # is NOT copied (REMOTE_LOSS_FAIL names why; the caller ends the job as failed), the old one stays.  No old pak there = the line says so.  Never silent.
  REMOTE_LOSS_FAIL=""; local LX=() NP="$MAPPORT_RECOVERED/$M/paks/$M-Recovered-LinuxNoEditor.pak" HL; HL="$(cd "$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")" && pwd)"
  if [ -s "$NP" ]; then
    local OT lg lrc; OT=$(mktemp -d "${TMPDIR:-/tmp}/lossold.XXXXXX")
    rsh "[ -s '$BD/recovered/$M/paks/$M-Recovered-LinuxNoEditor.pak' ]" && { rcopy -t "$BH:$BD/recovered/$M/paks/$M-Recovered-LinuxNoEditor.pak" "$OT/old.pak" || rm -f "$OT/old.pak"; }
    if [ -f "$HL/loss_handin.sh" ]; then lg=$(bash "$HL/loss_handin.sh" "$M" "$NP" "$OT/old.pak" "$W/$M-loss-ok.txt" "${REMOTE_LOSS_REPORT_ONLY:-0}" 2>&1); lrc=$?
    else lg="LOSS-GUARD NOT-RUN loss_handin.sh is not installed on this host"; lrc=0; fi
    echo "$lg"; rm -rf "$OT"
    [ $lrc = 0 ] || { REMOTE_LOSS_FAIL="$lg"; LX+=(--exclude="paks/*.pak"); }
  fi
  if [ -d "$MAPPORT_RECOVERED/$M" ]; then rcopy -a ${LX[@]+"${LX[@]}"} "$@" "$MAPPORT_RECOVERED/$M/" "$BH:$BD/recovered/$M/" || up=1; fi
  rcopy -rtO "${X[@]}" --include="${M}_*.txt" --include="${M}_*.log" --include="${M}_*.tsv" --include="${M}_rebake.status" --include="${M}-selfaudit.txt" --include="${M}-closure.txt" --include="${M}-loss-ok.txt" --exclude='*' "$W/" "$BH:$BD/work-mapport/" || up=1
  return $up
}
# handoff_once <Map> <converter dir>: stage the hand-off here and deliver it to the share.  Non-zero when either did not happen.
#   A host with a writable hand-off folder (the share mounted) stages straight into it.  Every other host (a build host had no /mnt/ut4-ddc/handoff: "Permission denied" was only a buildwarn
#   line, and 15 hand-offs went stale, 2026-12-26) stages into its own folder <MAPPORT_HANDOFF, else $MAPPORT_DATA/handoff> and delivers it with handoff_deliver to
#   MAPPORT_HANDOFF_PUSH=user@host:/dir, default <batch host>:/mnt/ut4-ddc/handoff (MAPPORT_HANDOFF_SHARE overrides the path).
handoff_once() {
  local M="$1" HERE_="$2" LH="${MAPPORT_HANDOFF:-/mnt/ut4-ddc/handoff}" PUSH="${MAPPORT_HANDOFF_PUSH:-}" LOGH="$MAPPORT_WORK/batch59/logs/$1.handoff.log"
  if [ -z "$PUSH" ] && ! { [ -d "$LH" ] && [ -w "$LH" ]; }; then PUSH="$BH:${MAPPORT_HANDOFF_SHARE:-/mnt/ut4-ddc/handoff}"; LH="${MAPPORT_DATA:-$PWD}/handoff"; fi
  mkdir -p "$LH" 2>/dev/null
  bash "$HERE_/stage_handoff.sh" "$M" "$LH" > "$LOGH" 2>&1 || return 1
  [ -f "$LH/$M/STAGED" ] || return 1
  [ -z "$PUSH" ] && return 0
  handoff_deliver "$M" "$LH" "$PUSH" >> "$LOGH" 2>&1
}
# handoff_deliver <Map> <local hand-off root> <user@host:/dir>: copy <root>/<Map> into a side folder of the share, compare the sha256 of every file on both sides (LC_ALL=C sort: the sort order of
# two hosts differs otherwise), swap it in for the old folder, STAGED last (its content, the staging time, is kept).  A failure leaves the share's old folder as it was.
handoff_deliver() {
  local M="$1" LH="$2" PUSH="$3" host dir side a b SO="ssh -o BatchMode=yes -o ConnectTimeout=20"
  host="${PUSH%%:*}"; dir="${PUSH#*:}"; side="$dir/.$M.in.$$"
  $SO "$host" "rm -rf '$side' && mkdir -p '$side/$M'" || { echo "HAND-OFF PUSH FAILED: cannot reach $host or make $side"; return 1; }
  nice -n 10 rsync -rltp --chmod=D2775,F664 --exclude=STAGED --bwlimit="${HANDOFF_BWLIMIT_KBPS:-40000}" -e "$SO" "$LH/$M/" "$host:$side/$M/" || { echo "HAND-OFF PUSH FAILED: rsync to $host:$side"; $SO "$host" "rm -rf '$side'"; return 1; }
  a=$(cd "$LH/$M" && find . -type f ! -name STAGED | LC_ALL=C sort | xargs -r sha256sum | sha256sum | cut -c1-64)
  b=$($SO "$host" "cd '$side/$M' && find . -type f ! -name STAGED | LC_ALL=C sort | xargs -r sha256sum | sha256sum | cut -c1-64")
  [ -n "$a" ] && [ "$a" = "$b" ] || { echo "HAND-OFF PUSH FAILED: checksum mismatch here=$a there=$b"; $SO "$host" "rm -rf '$side'"; return 1; }
  $SO "$host" "rm -rf '$dir/$M' && mv '$side/$M' '$dir/$M' && rmdir '$side'" && rsync -tp --chmod=F664 -e "$SO" "$LH/$M/STAGED" "$host:$dir/$M/" \
    && echo "hand-off pushed to $host:$dir/$M (sha256 of all files $a, STAGED written)" || { echo "HAND-OFF PUSH FAILED: swap on $host"; return 1; }
}
# handoff_alert <Map> <text>: a failed hand-off after a good build is not a note: one line in the batch host's host_alerts.tsv (the status page shows it).  Needs rsh (remote hosts).
handoff_alert() { rsh "printf '%s\t%s\t%s\t%s\n' \$(date -u +%FT%TZ) $(hostname) '$1' 'HAND-OFF FAILED: $(printf %s "$2" | tr -d "'\t" | cut -c1-200)' >> $RB/host_alerts.tsv" >/dev/null 2>&1 || true; }
# remote_pending <Map> [mapsrc dir on the batch host] [origin] [hold reason]: what a worker does after a good build:
# pending record (ready_record.py runs ON the batch host), hand-off staged HERE (the map's editor assets are in this
# host's content tree), build-time findings into the claim (the checker turns them into "pending"), check queue.
remote_pending() {
  local M="$1" MS="${2:-$BD/mapsrc-out/$1}" OR="${3:-mapsrc}" HOLD="${4:-built; awaiting the client check}" HERE_="$(cd "$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")" && pwd)"
  rsh "cd $BD && . ./mapport_host.env && . ut4-map-converter/mapport_env.sh && python3 ut4-map-converter/ready_record.py '$M' --mapsrc '$MS' --origin $OR --host $BH --hold '$(printf '%s' "$HOLD" | tr -d "'")' >/dev/null"
  local HW="" _t; for _t in 1 2 3; do handoff_once "$M" "$HERE_" && { HW=""; break; }; HW="HANDOFF-CHECK FAIL the level was not handed off: $(tail -1 "$MAPPORT_WORK/batch59/logs/$M.handoff.log" | cut -c1-160)"; sleep "${HANDOFF_RETRY_S:-30}"; done
  [ -z "$HW" ] || handoff_alert "$M" "$HW"
  rcopy -t "$MAPPORT_WORK/batch59/logs/$M.handoff.log" "$BH:$RB/logs/" || true
  rsh "mkdir -p $RB/claims/'$M'"
  rwrite "$RB/claims/$M/buildwarn" "$(bash "${MAPPORT_SCRIPTS:-$MAPPORT_WORK}/buildwarn_lines.sh" "$MAPPORT_WORK/${M}_rebake.status" || echo "BUILDWARN-CHECK FAIL buildwarn_lines.sh did not run"; [ -z "$HW" ] || echo "$HW")"
  [ "${REMOTE_NOQ:-0}" = 1 ] || rsh ": > $RB/checkq/'$M'"
}
