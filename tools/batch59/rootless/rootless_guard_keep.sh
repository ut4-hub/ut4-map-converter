#!/usr/bin/env bash
# rootless_guard_keep.sh <base dir>     keeps rootless_guard.sh running; start THIS instead of the guard itself:
#   (setsid nohup bash rootless_guard_keep.sh <base> >> <base>/state/guard.out 2>&1 < /dev/null &)
# The guard ends itself when it trips.  2026-12-25 it stayed gone for 38 minutes while builds went on.  This loop, every time the guard ends without
# <base>/GUARD_STOP: 1. writes one line to <base>/state/guard_alerts.tsv and, with RL_ALERT_CMD set (reads the line on stdin), hands it on;
# 2. waits until the host is calm (PSI full < 1 %, twice the memory floor available, 60 s in a row); 3. starts the guard again.
# GUARD_TRIPPED is never removed here: a trip still blocks every new build until somebody has read it.
set -u
RL_BASE="${1:?base dir}"; H="$(dirname "$(readlink -f "$0")")"; . "$H/rootless_lib.sh"; mkdir -p "$RL_STATE"
CALM_S="${RL_KEEP_CALM_S:-60}"; STEP="${RL_KEEP_STEP_S:-10}"; GUARD="${RL_GUARD_SCRIPT:-$H/rootless_guard.sh}"
alert() { local l; l="$(rl_now)	$(hostname)	GUARD	$*"; echo "$l" >> "$RL_STATE/guard_alerts.tsv"; echo "keep: $l"
  [ -z "${RL_ALERT_CMD:-}" ] || echo "$l" | timeout 30 bash -c "$RL_ALERT_CMD" || echo "keep: alert could not be delivered"; }
calm() { local ma psi; ma=$(awk '/MemAvailable/{print int($2/1024)}' /proc/meminfo); psi=$(awk '/^full/{sub("avg10=","",$2); print $2}' /proc/pressure/memory 2>/dev/null)
  [ "$ma" -ge $((2 * ${RL_GUARD_MIN_AVAIL_MB:-2000})) ] && awk -v p="${psi:-0}" 'BEGIN{exit !(p<1)}'; }
rm -f "$RL_BASE/GUARD_STOP"
while :; do
  bash "$GUARD" "$RL_BASE"; rc=$?
  [ -f "$RL_BASE/GUARD_STOP" ] || [ $rc = 0 ] && { alert "ended on request (stop file)"; exit 0; }
  if [ $rc = 3 ]; then alert "TRIPPED: $(head -1 "$RL_BASE/GUARD_TRIPPED" 2>/dev/null)"; else alert "ENDED unexpectedly rc=$rc"; fi
  ok=0; while [ $ok -lt "$CALM_S" ]; do sleep "$STEP"; [ -f "$RL_BASE/GUARD_STOP" ] && exit 0; if calm; then ok=$((ok+STEP)); else ok=0; fi; done
  alert "started again"
done
