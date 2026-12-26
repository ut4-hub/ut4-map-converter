#!/usr/bin/env bash
# rootless_rerunq.sh <base dir> <n>: rerun slot n of a rootless host (worker id 77+n).  Runs the lines of work-mapport/takeover/rerun<n>.queue one at
# a time; log takeover/rerunq<n>.log; stop: touch takeover/RERUNQ<n>_STOP.  Starts a job only with 9 GB available, a living health guard and no
# GUARD_TRIPPED (2026-12-25: a tripped guard let the preflight refuse nine queued maps within seven seconds and the queue was empty).  A job during
# which the guard tripped is put back at the head of the queue.
D="${1:?base dir}"; N="${2:?slot}"; cd "$D" || exit 1; T=work-mapport/takeover; mkdir -p $T; Q=$T/rerun$N.queue; L=$T/rerunq$N.log; touch $Q; S="${RL_QUEUE_STEP_S:-20}"
export HANDOFF_DIR=$D/handoff MAPPORT_DATA=$D MAPPORT_REBAKE_NAV=1 FINISH_ID=$((77+N)) FINISH_MEM=${FINISH_MEM:-12g}
guarded() { local p; [ ! -e GUARD_TRIPPED ] && p=$(cat state/guard.pid 2>/dev/null) && [ -n "$p" ] && kill -0 "$p" 2>/dev/null; }
say() { echo "$(date -u +%FT%TZ) $*" >> $L; }
while [ ! -f $T/RERUNQ${N}_STOP ]; do
  c=$(head -1 $Q); [ -n "$c" ] || { sleep "$S"; continue; }
  if ! guarded; then [ -n "${w:-}" ] || say "WAIT no living guard, or GUARD_TRIPPED is there"; w=1; sleep "$S"; continue; fi; w=
  while [ "$(awk '/MemAvailable/{print int($2/1024)}' /proc/meminfo)" -lt "${RL_QUEUE_MIN_MB:-9000}" ]; do sleep "$S"; done
  sed -i 1d $Q; say "START $c"; touch $T/.rerunq$N.start; bash -c "$c" >> $L 2>&1; rc=$?; say "END rc=$rc $c"
  if [ GUARD_TRIPPED -nt $T/.rerunq$N.start ]; then say "REQUEUED (the guard tripped meanwhile) $c"; { echo "$c"; cat $Q; } > $Q.tmp && mv $Q.tmp $Q; fi
done
