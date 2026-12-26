#!/usr/bin/env bash
# start_auto.sh      ONE idempotent command per host (host-a, host-b, host-d): start what is missing of the pipeline, do nothing when it runs.
# For the case after a reboot: called by hand or over ssh, installs nothing.  watch.sh keeps itself single (lock) and starts the lanes the queue needs.
# Prints "<host>: watch runs (pid N)" or "<host>: watch started (pid N)"; exit 0 = it runs now, 1 = it does not.
set -u
_HD="$(cd "$(dirname "${BASH_SOURCE[0]:-$0}")" && pwd)"; for _p in "$_HD" "$_HD/.." "$_HD/../.." "$_HD/../../.."; do [ -f "$_p/hostenv.sh" ] && { . "$_p/hostenv.sh"; break; }; done; type hostenv_need >/dev/null 2>&1 || { echo "$0: hostenv.sh not found next to the scripts" >&2; exit 78; }
hostenv_need ID_BATCH SSH_TEST
HERE="$(cd "$(dirname "$(readlink -f "$0")")" && pwd)"; BASE="$(cd "$HERE/../.." && pwd)"
CONF="${AUTO_LANES_CONF:-$(hostenv_conf lanes.conf "$HERE")}"
H="${1:-$(grep -v '^#' "$CONF" | awk -F'\t' -v b="$BASE" '$5==b{print $2; exit}')}"
[ -n "$H" ] || { echo "start_auto.sh: no host in lanes.conf has the base $BASE"; exit 1; }
LD="$BASE/work-mapport/batch59/auto-lanes"; mkdir -p "$LD"
alive() { local p; p=$(cat "$LD/watch.pid" 2>/dev/null); [ -n "$p" ] && kill -0 "$p" 2>/dev/null && tr '\0' ' ' < "/proc/$p/cmdline" 2>/dev/null | grep -q "watch.sh $H"; }
# a rootless host (host-d) builds only beside a living health guard: start its keeper when the guard is gone (never when it tripped: that is for a person)
if [ -f "$BASE/rootless/rootless_guard_keep.sh" ] && [ ! -e "$BASE/GUARD_TRIPPED" ]; then
  g=$(cat "$BASE/state/guard.pid" 2>/dev/null)
  if ! { [ -n "$g" ] && kill -0 "$g" 2>/dev/null; }; then
    S2=""; command -v setsid >/dev/null 2>&1 && S2=setsid
    ( cd "$BASE" && nohup $S2 bash rootless/rootless_guard_keep.sh "$BASE" >> "$LD/guard_keep.out" 2>&1 < /dev/null & ); echo "$H: guard keeper started"; sleep 5
  fi
fi
if alive; then
  # the watch runs only the code it was started with: when the installed watch.sh (or a script it calls) is newer than the running watch, replace the WATCH only
  # (its pid; lanes, tests and builds are not touched, they keep running and the new watch picks them up by their pid files)
  if [ -n "$(find "$HERE" ${HOSTENV_DIR:+"$HOSTENV_DIR"} -maxdepth 1 \( -name 'watch.sh' -o -name 'hostinfo.py' -o -name 'bq.py' -o -name 'hosts.conf' -o -name 'lanes.conf' -o -name 'hosts.local.env' \) -newer "$LD/watch.pid" 2>/dev/null | head -1)" ]; then
    echo "$H: installed files are newer than the running watch (pid $(cat "$LD/watch.pid")): replacing the watch"
    kill "$(cat "$LD/watch.pid")" 2>/dev/null; for _ in 1 2 3 4 5 6 7 8 9 10; do alive || break; sleep 1; done
    alive && { echo "$H: the old watch did not end; not starting a second one"; exit 1; }
    rm -rf "$LD/watch.lockdir" 2>/dev/null
    command -v flock >/dev/null 2>&1 && flock -w 90 "$LD/watch.lock" true      # a subshell of the old watch (20 s CPU sample, ssh call) may hold the lock a little longer
  else echo "$H: watch runs (pid $(cat "$LD/watch.pid"))"; exit 0; fi
fi
if [ "$H" = "$ID_BATCH" ]; then
  export WATCH_SYNC=1 WATCH_STATUS=1 HL_SSH="${HL_SSH:-$SSH_TEST}"
  export HL_START_CMD="${HL_START_CMD:-ssh -o BatchMode=yes $HL_SSH 'bash /mnt/nvme/ut4/gametest-srv/hl/tools/gametest/headless_daemon.sh start /mnt/nvme/ut4/gametest-srv/hl/daemon'}"
fi
cd "$BASE" || exit 1
SID=""; command -v setsid >/dev/null 2>&1 && SID=setsid
nohup $SID bash "$HERE/watch.sh" "$H" >> "$LD/watch.out" 2>&1 < /dev/null &
sleep 3
if alive; then echo "$H: watch started (pid $(cat "$LD/watch.pid"))"; exit 0; fi
echo "$H: watch did NOT start; see $LD/watch.out"; exit 1
