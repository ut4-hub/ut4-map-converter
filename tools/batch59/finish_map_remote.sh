#!/usr/bin/env bash
# finish_map_remote.sh <Map> <rebake steps>      (on a build host other than the batch host, e.g. host-b)
# finish_map2.sh for a map that was built HERE (its editor assets are in this host's content tree): rerun rebake
# steps, then do what the worker does after a build: outputs, status and leg logs to the batch host, pending record
# there, hand-off re-staged here, buildwarn, check queue.  Run it through this host's rerun slot (check_host_rerunq.sh).
# Env: FINISH_ID (worker id, default 25), FINISH_MEM (container cap, default 16g), FINISH_NAV=1 (rebuild nav),
#      FINISH_NOQ=1 (no check queue), FINISH_MAPSRC (mapsrc dir ON THE BATCH HOST, default <dir>/mapsrc-out/<Map>),
#      FINISH_ORIGIN, FINISH_HOLD, FINISH_BH / FINISH_BD (batch host, default user@host-a /mnt/nvme/ut4/mapport).
# Log: $MAPPORT_WORK/rerun/finish_<Map>.log (ends FINISH OK|FAILED; a failed run leaves the record as it was).
# The batch host's viewpoints.json is kept (people add viewpoints there); this host's copy is not pushed.
set -uo pipefail
_HD="$(cd "$(dirname "${BASH_SOURCE[0]:-$0}")" && pwd)"; for _p in "$_HD" "$_HD/.." "$_HD/../.." "$_HD/../../.."; do [ -f "$_p/hostenv.sh" ] && { . "$_p/hostenv.sh"; break; }; done; type hostenv_need >/dev/null 2>&1 || { echo "$0: hostenv.sh not found next to the scripts" >&2; exit 78; }
hostenv_need SSH_BATCH
HERE="$(cd "$(dirname "$(readlink -f "$0")")" && pwd)"; REPO="$(cd "$HERE/../.." && pwd)"
M="${1:?map}"; STEPS="${2:?rebake steps, e.g. prep,bake,closure,cook,pak}"
D="${MAPPORT_DATA:-$(cd "$REPO/.." && pwd)}"; cd "$D" && . ./mapport_host.env
export MAPPORT_MEM="${FINISH_MEM:-16g}"; . "$REPO/mapport_env.sh"
export MAPPORT_WORKER_ID="${FINISH_ID:-25}" MAPPORT_BAKE_LOCK="$MAPPORT_WORK/batch59/bake.lock"   # the workers' lock: one Lightmass at a time on this host
BH="${FINISH_BH:-$SSH_BATCH}"; BD="${FINISH_BD:-/mnt/nvme/ut4/mapport}"
. "$REPO/batch59_remote_lib.sh"
O="$MAPPORT_WORK/rerun"; mkdir -p "$O" "$MAPPORT_WORK/batch59/logs"; L="$O/finish_$M.log"; ST="$MAPPORT_WORK/${M}_rebake.status"
say() { echo "$*" | tee -a "$L"; }
: > "$L"
[ -f "$MAPPORT_CONTENT/RecoveredMaps/$M.umap" ] || { say "FINISH FAILED $M: not built on this host (no $MAPPORT_CONTENT/RecoveredMaps/$M.umap)"; exit 2; }
[ ! -x "$D/mapport_mounts.sh" ] || "$D/mapport_mounts.sh" >> "$L" 2>&1 || { say "PREFLIGHT $M: the host refused to start a job: $(tail -n 3 "$L" 2>/dev/null | tr '\n' ' ' | cut -c1-300)"; exit 253; }
MAPPORT_REBAKE_NAV="${FINISH_NAV:-0}" MAPPORT_REBAKE_STEPS="$STEPS" nice -n 10 bash "$MAPPORT_WORK/rebake.sh" "$M" Linux >> "$L" 2>&1; rc=$?
P="$MAPPORT_RECOVERED/$M/paks/$M-Recovered-LinuxNoEditor.pak"
# a build that was stopped in its bake never reached build_from_mapsrc.sh's last step, the viewpoints: make them now
# (MeltDown family: rebake rc=0, then "FINISH FAILED rc=0" and nothing handed over)
VP="$MAPPORT_RECOVERED/$M/viewpoints.json"; VPX=(--exclude=/viewpoints.json); LMS="${MAPPORT_MAPSRC_ROOT:-$D/mapsrc-out}/$M"
if [ $rc = 0 ] && [ -s "$P" ] && [ ! -s "$VP" ]; then
  if rsh "[ -s $BD/recovered/'$M'/viewpoints.json ]"; then rcopy -t "$BH:$BD/recovered/$M/viewpoints.json" "$MAPPORT_RECOVERED/$M/" >> "$L" 2>&1
  else python3 "$REPO/viewpoints.py" "$LMS" "$VP" --engine "$MAPPORT_UE_VERSION" --platform Linux --pak "$P" >> "$L" 2>&1 && VPX=(); fi
fi
[ $rc = 0 ] && [ ! -s "$VP" ] && say "no viewpoints.json for $M (source $LMS)"
if [ $rc = 0 ] && [ -s "$P" ] && [ -s "$MAPPORT_RECOVERED/$M/viewpoints.json" ]; then
  remote_push "$M" ${VPX[@]+"${VPX[@]}"} || { say "FINISH FAILED $M: could not copy the outputs to $BH (rebake rc=0; nothing recorded)"; exit 4; }
  [ -z "${REMOTE_LOSS_FAIL:-}" ] || { say "FINISH FAILED $M: $REMOTE_LOSS_FAIL -- the new pak is NOT handed in, the old pak on $BH stays"; exit 5; }
  REMOTE_NOQ="${FINISH_NOQ:-0}" remote_pending "$M" "${FINISH_MAPSRC:-$BD/mapsrc-out/$M}" "${FINISH_ORIGIN:-mapsrc}" "${FINISH_HOLD:-built; awaiting the client check}"
  say "FINISH OK $M"; rcopy -t "$L" "$BH:$RB/logs/" || true
else say "FINISH FAILED $M rc=$rc"; exit 1; fi
