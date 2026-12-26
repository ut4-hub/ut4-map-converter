#!/usr/bin/env bash
# client_queue.sh - first come, first served in front of the client lock (sourced by ut4view.sh).
# flock alone lets its waiters in at random; with a dozen jobs waiting a claimed job could sit for an hour.  Each waiter puts a ticket
# <prio>-<epoch ns>-<pid> into <lock>.q and waits on the real lock (flock -w 20, order re-checked each time) only while its ticket is first in sort order; tickets of dead
# pids are removed.  prio 1 = a map named in $CQ_FIRST (default <lock>.first; the queue's p3first.list copied to the host, one map per line),
# prio 5 = all others, so a named map overtakes everybody who is still waiting.
#   cq_lock <fd> <lock file> <map>   waits for its turn and takes the flock on <fd> (open on the lock file); the ticket is removed (also on exit)
cq_lock() {
  local FD="$1" L="$2" M="$3" Q F f p head PR=5 t0 last
  Q="$L.q"; mkdir -p "$Q" 2>/dev/null; chmod a+rwx "$Q" 2>/dev/null
  F="${CQ_FIRST:-$L.first}"; [ -f "$F" ] && grep -qxF -- "$M" "$F" 2>/dev/null && PR=1
  CQ_TICKET="$Q/$PR-$(date +%s%N)-$$"; : > "$CQ_TICKET"; trap 'rm -f "$CQ_TICKET"' EXIT
  t0=$(date +%s); last=$t0
  while :; do
    head=""
    for f in $(ls "$Q" 2>/dev/null | sort); do p="${f##*-}"
      if kill -0 "$p" 2>/dev/null; then head="$f"; break; else rm -f "$Q/$f"; fi
    done
    if [ -z "$head" ] || [ "$Q/$head" = "$CQ_TICKET" ]; then
      if flock -w "${CQ_FLOCK_S:-20}" "$FD"; then rm -f "$CQ_TICKET"; return 0; fi   # blocking, not polling: old-style waiters on the same lock are woken by the kernel first, a poll would always lose to them
    fi
    if [ $(( $(date +%s) - last )) -ge "${CLIENT_LOCK_SAY_S:-600}" ]; then last=$(date +%s)
      echo "[ut4view] waiting for the client lock: ${head:+first in line is ${head##*-}, }held by: $(cat "$L.owner" 2>/dev/null || echo unknown)" >&2; fi
    sleep "${CQ_POLL_S:-2}"
  done
}
