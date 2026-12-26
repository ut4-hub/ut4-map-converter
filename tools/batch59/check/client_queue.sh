#!/usr/bin/env bash
# client_queue.sh - first come, first served in front of the client lock (sourced by ut4view.sh).
# flock alone lets its waiters in at random; with a dozen jobs waiting a claimed job could sit for an hour.  Each waiter puts a ticket
# <prio>-<epoch ns>-<pid> into <lock>.q and waits on the real lock (flock -w 20, order re-checked each time) only while its ticket is first in sort order; tickets of dead
# pids are removed.  prio 1 = a map named in $CQ_FIRST (default <lock>.first; the queue's p3first.list copied to the host, one map per line),
# (prio 1NNN = line NNN of that list: the list's order; a map on the list twice counts at its first line) prio 2 = a phase 3 job (CQ_PRIO=2), prio 5 = all others, prio 8 = scoring / experiments (CQ_PRIO=8), so a named map overtakes everybody who is still waiting.
#   cq_lock <fd> <lock file> <map>   waits for its turn and takes the flock on <fd> (open on the lock file); the ticket is removed (also on exit)
cq_lock() {
  local FD="$1" L="$2" M="$3" Q F f p head PR=5 t0 last
  Q="$L.q"; mkdir -p "$Q" 2>/dev/null; chmod a+rwx "$Q" 2>/dev/null
  [ -n "${CQ_PRIO:-}" ] && PR="$CQ_PRIO"      # 1 named in p3first.list, 2 a phase 3 job (p3run.sh sets it), 5 everything else, 8 scoring and experiments (batch59_score_check.sh sets it): they run only when no phase 3 job waits
F="${CQ_FIRST:-$L.first}"
# a map named in p3first.list: prio "1" + its line number in 3 digits (1001 = first line), so the list's ORDER decides among the named maps (arrival order only within the same line); every unnamed ticket stays behind (2, 5, 8)
if [ -f "$F" ] && [ -n "$M" ]; then _ln=$(grep -vxF "" "$F" 2>/dev/null | grep -nxF -- "$M" | head -1 | cut -d: -f1); [ -n "$_ln" ] && PR=$(printf '1%03d' "$_ln"); fi
  CQ_TICKET="$Q/$PR-$(date +%s%N)-$$"; : > "$CQ_TICKET"; trap 'rm -f "$CQ_TICKET"' EXIT
  t0=$(date +%s); last=$t0
  while :; do
    head=""
    for f in $(ls "$Q" 2>/dev/null | sort); do p="${f##*-}"
      if kill -0 "$p" 2>/dev/null; then head="$f"; break; else rm -f "$Q/$f"; fi
    done
    # my turn when the first live ticket is MINE; if my ticket file vanished under its name it is looked up again by pid: somebody may have renamed my ticket (a priority bump by hand, 2026-12-26 07:16Z: the renamed ticket was
    # never "mine" any more, the lock stayed free and three waiters sat in "sleep 2" for 11 minutes).  Without a ticket of my own I put one back.
    [ -e "$CQ_TICKET" ] || { mine=$(ls "$Q" 2>/dev/null | grep -- "-$$\$" | head -1); if [ -n "$mine" ]; then CQ_TICKET="$Q/$mine"; else CQ_TICKET="$Q/$PR-$(date +%s%N)-$$"; : > "$CQ_TICKET"; fi; }
    if [ -z "$head" ] || [ "$Q/$head" = "$CQ_TICKET" ]; then
      if flock -w "${CQ_FLOCK_S:-20}" "$FD"; then
        # a better ticket may have arrived while this one sat in the flock: give the lock back unless mine is still the first live ticket
        h2=""; for f in $(ls "$Q" 2>/dev/null | sort); do kill -0 "${f##*-}" 2>/dev/null && { h2="$f"; break; }; done
        if [ -z "$h2" ] || [ "$Q/$h2" = "$CQ_TICKET" ]; then rm -f "$CQ_TICKET"; return 0; fi
        flock -u "$FD"; sleep "${CQ_POLL_S:-2}"; continue
      fi   # blocking, not polling: old-style waiters on the same lock are woken by the kernel first, a poll would always lose to them
    fi
    if [ $(( $(date +%s) - last )) -ge "${CLIENT_LOCK_SAY_S:-600}" ]; then last=$(date +%s)
      echo "[ut4view] client lock still held by: $(cat "$L.owner" 2>/dev/null || echo unknown)${head:+ (first in line: pid ${head##*-})}" >&2; fi
    sleep "${CQ_POLL_S:-2}"
  done
}

# Run as a command (not sourced): client_queue.sh run <map or label> [lock file] -- <command ...>
# takes its turn in the queue, holds the client lock for the whole command, then ends.  For every client that does not go through ut4view.sh (join tests, hand runs):
#   bash client_queue.sh run FR-Foo -- ./join.sh        (lock file default: $UT4_CLIENT_LOCK or /tmp/ut4-client.lock)
if [ "${BASH_SOURCE[0]}" = "$0" ] && [ "${1:-}" = run ]; then
  shift; _m="${1:?map or label}"; shift; _l="${UT4_CLIENT_LOCK:-/tmp/ut4-client.lock}"
  [ "${1:-}" = -- ] || { _l="${1:?lock file or --}"; shift; }; [ "${1:-}" = -- ] && shift; [ $# -gt 0 ] || { echo "usage: client_queue.sh run <map> [lock] -- cmd..." >&2; exit 2; }
  exec 9>>"$_l"; cq_lock 9 "$_l" "$_m"; echo "$$ $_m $(date -u +%FT%TZ)" > "$_l.owner" 2>/dev/null
  "$@"; exit $?
fi
