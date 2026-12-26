#!/usr/bin/env bash
# client_guard.sh <run id> -- <command...>     run a client job on a host that also builds (host-d): memory check, the host's bake lock for the whole run, a floor under the free memory.
#   1. wait until MemAvailable - CLIENT_NEED_MB >= the floor (CLIENT_AVAIL_FLOOR_MB, default 4096) and mapport_wait_budget (mapport_env.sh: the caps of all build and client containers
#      together stay inside MAPPORT_RAM_BUDGET_MB) lets a container of CLIENT_CAP (default 8g) start;
#   2. take the bake lock (MAPPORT_BAKE_LOCK, work-mapport/batch59/bake.lock, flock) the way rebake.sh does, owner line "<pid> client-<run id> w-client <utc>" in <lock>.owner; a waiting bake
#      would have to wait for the run, so runs are short and the guard yields CLIENT_YIELD_S (default 90) after each one before the caller can start the next: a bake that waits takes the lock then;
#   3. memory is looked at again under the lock, then the command runs; every 3 s the free memory is read: below the floor the run's OWN container(s) (names ut4view-<run id>-*) are stopped by exact name, exit 79;
#   4. the lock goes with the process (flock), the owner file is removed only when it is still this run's; also when the command crashes or is killed (EXIT/INT/TERM trap).
# Exit: the command's own, 79 = stopped for memory or could not start in time (the job comes back later), 78 = guard not configured.   The caller sets the container cap itself (P3R_MEM, same value as CLIENT_CAP).
# Env: MAPPORT_BAKE_LOCK, MAPPORT_HOST_ENV (the host's mapport_host.env), MAPPORT_ENV_SH (mapport_env.sh to source for mapport_wait_budget), MAPPORT_RAM_BUDGET_MB (from mapport_host.env), CLIENT_NEED_MB (default 6144), CLIENT_CAP (8g), CLIENT_AVAIL_FLOOR_MB, CLIENT_WAIT_S (max wait for memory, default 1800), CLIENT_YIELD_S.
set -u
R="${1:?run id}"; [ "${2:-}" = -- ] || { echo "usage: client_guard.sh <run id> -- command..."; exit 78; }; shift 2
LK="${MAPPORT_BAKE_LOCK:-}"; [ -n "$LK" ] || { echo "client_guard: MAPPORT_BAKE_LOCK is not set (no bake lock to take)"; exit 78; }
NEED="${CLIENT_NEED_MB:-6144}"; FLOOR="${CLIENT_AVAIL_FLOOR_MB:-4096}"; CAP="${CLIENT_CAP:-8g}"
avail() { awk '/MemAvailable/{print int($2/1024)}' /proc/meminfo; }
[ -n "${MAPPORT_HOST_ENV:-}" ] && [ -f "$MAPPORT_HOST_ENV" ] && . "$MAPPORT_HOST_ENV"      # the host file (mapport_host.env): MAPPORT_DATA, MAPPORT_RAM_BUDGET_MB ...
ENVSH="${MAPPORT_ENV_SH:-}"; [ -n "$ENVSH" ] && [ -f "$ENVSH" ] && . "$ENVSH"
type mapport_wait_budget >/dev/null 2>&1 || mapport_wait_budget() { return 0; }
say() { echo "$(date -u +%FT%TZ) client_guard $R: $*" >&2; }
mem_ok() { [ $(( $(avail) - NEED )) -ge "$FLOOR" ]; }
t0=$(date +%s)
while ! mem_ok; do [ $(( $(date +%s) - t0 )) -gt "${CLIENT_WAIT_S:-1800}" ] && { say "memory: $(avail) MB available, need $NEED + floor $FLOOR; gave up"; exit 79; }; sleep 10; done
mapport_wait_budget "$CAP"
exec 8>>"$LK"; n=0
until flock -w "${BAKE_LOCK_SAY_S:-300}" 8; do n=$((n+1)); say "WAIT for the bake lock ($n), held by: $(cat "$LK.owner" 2>/dev/null || echo 'unknown, no owner file')"; [ $(( $(date +%s) - t0 )) -gt "${CLIENT_WAIT_S:-1800}" ] && exit 79; done
OWN="$$ client-$R w-client $(date -u +%FT%TZ)"; echo "$OWN" > "$LK.owner"
CH=""; WP=""
release() { [ -n "$WP" ] && [ "$WP" -gt 1 ] 2>/dev/null && kill "$WP" 2>/dev/null;     # never kill with an empty or 0 pid: that is a signal to the whole process group
  [ "$(cat "$LK.owner" 2>/dev/null)" = "$OWN" ] && rm -f "$LK.owner"; flock -u 8 2>/dev/null; exec 8>&-; }
trap 'release' EXIT; trap 'exit 143' INT TERM
mem_ok || { say "memory fell while waiting for the lock: $(avail) MB available"; exit 79; }
# the watcher: below the floor the run's own container goes (exact names)
( while sleep 3; do
    if [ "$(avail)" -lt "$FLOOR" ]; then for c in $(docker ps --format '{{.Names}}' | grep -E "^ut4view-$R-"); do docker stop -t 5 "$c" >/dev/null 2>&1; done; echo "$(date -u +%FT%TZ) client_guard $R: available memory $(avail) MB under the floor $FLOOR: own container stopped" >&2; touch "$LK.client_stopped_$$"; fi
  done ) 8>&- & WP=$!
"$@" 8>&-; rc=$?
if [ -e "$LK.client_stopped_$$" ]; then rm -f "$LK.client_stopped_$$"; rc=79; fi
release; trap - EXIT; WP=""
sleep "${CLIENT_YIELD_S:-90}"      # the lock is free: a waiting bake takes the next turn
exit $rc
