#!/usr/bin/env bash
# test_rootless_guard.sh: the guard's heat stages with a fake docker and fake temperatures (no root, no docker, about 30 s).
#   1. burst 70-85-91-97-70: tests paused at 91, our container paused at 97, all resumed (container first? oldest first, tests last) at 70, NO kill
#   2. 97 constant with everything of ours paused: killed after RL_GUARD_KILL_AFTER_S, GUARD_TRIPPED says the heat is not ours
#   3. the guard restarted while a container is paused: it is unpaused at start, PAUSED_BUILDS gone
set -u
HERE="$(cd "$(dirname "$0")" && pwd)"; T=$(mktemp -d); trap 'rm -rf "$T"; [ -z "${GP:-}" ] || kill "$GP" 2>/dev/null' EXIT; fail=0
ok() { echo "PASS $1"; }; bad() { echo "FAIL $1"; fail=1; }
mkdir -p "$T/fake" "$T/base/state"; : > "$T/fake/order"
cat > "$T/fake/docker" <<'D'
#!/usr/bin/env bash
F="$(dirname "$0")"; echo "docker $*" >> "$F/log"
st() { cat "$F/$1.state" 2>/dev/null; }
case "$1" in
  ps) want=running; for a in "$@"; do [ "$a" = status=paused ] && want=paused; done
      sed -n "1!G;h;\$p" "$F/order" | while read -r n; do s=$(st "$n"); case "$s" in paused) echo "$n";; running) [ $want = running ] && echo "$n";; esac; done;;
  pause) [ "$(st "$2")" = running ] && echo paused > "$F/$2.state";;
  unpause) [ "$(st "$2")" = paused ] && echo running > "$F/$2.state";;
  stop|kill|rm) echo stopped > "$F/${@: -1}.state";;
  stats) echo "50%";;
esac; exit 0
D
chmod +x "$T/fake/docker"
mk() { echo running > "$T/fake/$1.state"; echo "$1" >> "$T/fake/order"; }
printf 'RL_PREFIX=tt\nRL_WORKER_ID=9\nRL_PAUSE_IDS="9 8"\nRL_IMAGE=x\n' > "$T/base/rootless_host.env"
export PATH="$T/fake:$PATH" RL_GUARD_TEMP_FILE="$T/temp" RL_GUARD_DT=0.15 RL_GUARD_DT_HOT=0.15 RL_GUARD_KILL_AFTER_S=2 RL_TESTS_PAUSED_FILE="$T/TP" RL_GUARD_IDLE_S=99999
state() { cat "$T/fake/$1.state" 2>/dev/null; }
start() { bash "$HERE/rootless_guard.sh" "$T/base" > "$T/guard.out" 2>&1 & GP=$!; sleep 0.5; }
stopg() { touch "$T/base/GUARD_STOP"; sleep 0.5; kill "$GP" 2>/dev/null; wait "$GP" 2>/dev/null; GP=""; rm -f "$T/base/GUARD_STOP"; }
setT() { echo "$1" > "$T/temp"; sleep "${2:-0.6}"; }
# --- 1 burst
mk ut4-mapport-w8; mk ut4-mapport-w9; mk ut4hl-X; mk ut4hl-Y; setT 70 0.1; start
setT 85; [ "$(state ut4hl-X)" = running ] && ok "85 C: nothing paused" || bad "85 C paused something"
setT 91; [ "$(state ut4hl-X)" = paused ] && [ "$(state ut4hl-Y)" = paused ] && [ "$(state ut4-mapport-w9)" = running ] && ok "91 C: tests paused, build running" || bad "91 C: x=$(state ut4hl-X) w9=$(state ut4-mapport-w9)"
[ -f "$T/TP" ] && ok "TESTS_PAUSED written" || bad "no TESTS_PAUSED"
setT 97 1.4; [ "$(state ut4-mapport-w9)" = paused ] && [ -f "$T/base/PAUSED_BUILDS" ] && ok "97 C: our container paused, PAUSED_BUILDS written" || bad "97 C: w9=$(state ut4-mapport-w9)"
[ "$(state ut4-mapport-w8)" = paused ] && ok "97 C: the other lane's container paused too" || bad "97 C: w8=$(state ut4-mapport-w8)"
setT 70 1.6; [ "$(state ut4-mapport-w8)" = running ] && [ "$(state ut4-mapport-w9)" = running ] && [ "$(state ut4hl-X)" = running ] && [ ! -f "$T/base/PAUSED_BUILDS" ] && [ ! -f "$T/TP" ] && ok "70 C: everything resumed, files removed" || bad "70 C: w9=$(state ut4-mapport-w9) x=$(state ut4hl-X)"
date +%s > "$T/TP"; sleep 0.6; [ -f "$T/TP" ] && ok "a pause file of another rule stays" || bad "the guard removed a pause file it did not write"; rm -f "$T/TP"
[ ! -f "$T/base/GUARD_TRIPPED" ] && ok "burst: no kill" || bad "burst: GUARD_TRIPPED"
grep -n "resumed build" "$T/base/state/guard.samples" > /dev/null && awk '/resumed build/{b=NR} /resumed tests/{t=NR} END{exit !(b && t && b<t)}' "$T/base/state/guard.samples" && ok "build resumed before the tests" || bad "resume order"
stopg
# --- 2 constant 97
rm -f "$T/fake/"*.state; : > "$T/fake/order"; mk ut4-mapport-w9; mk ut4hl-X; rm -f "$T/base/GUARD_TRIPPED"; setT 97 0.1; start; sleep 1.2
[ "$(state ut4-mapport-w9)" = paused ] && [ ! -f "$T/base/GUARD_TRIPPED" ] && ok "97 constant: paused, not yet killed (before 2 s)" || bad "97 constant early: w9=$(state ut4-mapport-w9)"
sleep 3; [ -f "$T/base/GUARD_TRIPPED" ] && grep -q "heat is not ours" "$T/base/GUARD_TRIPPED" && [ "$(state ut4-mapport-w9)" = stopped ] && ok "97 constant: killed after the limit, says the heat is not ours" || bad "97 constant late: $(head -1 "$T/base/GUARD_TRIPPED" 2>/dev/null) w9=$(state ut4-mapport-w9)"
wait "$GP" 2>/dev/null; GP=""
# --- 3 restart while paused
rm -f "$T/fake/"*.state "$T/base/GUARD_TRIPPED"; : > "$T/fake/order"; mk ut4-mapport-w9; echo paused > "$T/fake/ut4-mapport-w9.state"
echo "1 ut4-mapport-w9" > "$T/base/state/paused.list"; echo "1 ut4-mapport-w9" > "$T/base/PAUSED_BUILDS"; setT 70 0.1; start
[ "$(state ut4-mapport-w9)" = running ] && [ ! -f "$T/base/PAUSED_BUILDS" ] && ok "restart: unpaused at start, PAUSED_BUILDS removed" || bad "restart: w9=$(state ut4-mapport-w9)"
echo paused > "$T/fake/ut4-mapport-w9.state"; echo "1 ut4-mapport-w9" > "$T/base/state/paused.list"; stopg
[ "$(state ut4-mapport-w9)" = running ] && ok "guard end: unpaused" || bad "guard end: w9=$(state ut4-mapport-w9)"
exit $fail
