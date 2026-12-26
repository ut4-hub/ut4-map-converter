#!/usr/bin/env bash
# test_collision_guard_swap.sh: collision_guard_swap.sh with stand-ins for cc_check (exit 0, 1, 2, 3, a crash and a kill in the middle); no engine, no game data.
# After each case the pak under the final name is identified by its checksum.
H="$(cd "$(dirname "$0")" && pwd)"; T=$(mktemp -d); trap 'rm -rf "$T"' EXIT; n=0; bad=0
ok() { n=$((n+1)); if [ "$1" = 0 ]; then echo "ok $n - $2"; else bad=$((bad+1)); echo "NOT OK $n - $2"; fi; }
sum() { sha256sum "$1" 2>/dev/null | cut -c1-12; }
mk() { printf 'old pak\n' > "$T/final.pak"; printf 'new pak\n' > "$T/new.pak"; rm -f "$T"/final.pak.*; OLD=$(sum "$T/final.pak"); NEW=$(sum "$T/new.pak"); }
standin() { printf '#!/bin/bash\necho "stand-in line 1"; %s\n' "$1" > "$T/chk.sh"; chmod +x "$T/chk.sh"; }
run() { MAPPORT_LOSS_GUARD="${LG:-0}" LOSS_CHECK="bash $T/loss.sh" CC_CHECK="bash $T/chk.sh" bash "$H/collision_guard_swap.sh" M Linux "$T/new.pak" "$T/final.pak" "$T/rep.txt" > "$T/out.txt" 2>&1; echo $?; }
mk; standin 'exit 0'; r=$(run);  [ "$r" = 0 ] && [ "$(sum "$T/final.pak")" = "$NEW" ] && [ ! -e "$T/new.pak" ] && [ ! -e "$T/final.pak.collision-not-judged" ]; ok $? "guard 0: the new pak is under the final name, no marker, nothing left aside"
mk; : > "$T/final.pak.collision-not-judged"; standin 'exit 0'; r=$(run); [ ! -e "$T/final.pak.collision-not-judged" ]; ok $? "guard 0: an old marker is removed"
mk; standin 'exit 3'; r=$(run);  [ "$r" = 3 ] && [ "$(sum "$T/final.pak")" = "$NEW" ] && [ -e "$T/final.pak.collision-not-judged" ] && grep -q "NOT-JUDGED" "$T/out.txt"; ok $? "guard 3: the new pak is under the final name, marker written, build finished, release held"
mk; standin 'exit 1'; r=$(run);  [ "$r" = 1 ] && [ "$(sum "$T/final.pak")" = "$OLD" ] && [ "$(sum "$T/final.pak.COLLISION-GUARD-FAIL")" = "$NEW" ] && grep -q "FAIL" "$T/out.txt"; ok $? "guard 1: the OLD pak stays under the final name, the new pak lies aside as COLLISION-GUARD-FAIL"
mk; standin 'exit 2'; r=$(run);  [ "$r" = 2 ] && [ "$(sum "$T/final.pak")" = "$OLD" ] && [ "$(sum "$T/final.pak.UNCHECKED")" = "$NEW" ] && grep -q "DID NOT RUN" "$T/out.txt"; ok $? "guard 2 (tool error): the OLD pak stays, the new pak lies aside as UNCHECKED"
mk; standin 'kill -SEGV $$'; r=$(run); [ "$r" = 2 ] && [ "$(sum "$T/final.pak")" = "$OLD" ] && [ "$(sum "$T/final.pak.UNCHECKED")" = "$NEW" ]; ok $? "crash of the checker: the OLD pak stays, the new pak lies aside as UNCHECKED"
mk; standin 'sleep 30; exit 0'; ( CC_CHECK="bash $T/chk.sh" bash "$H/collision_guard_swap.sh" M Linux "$T/new.pak" "$T/final.pak" "$T/rep.txt" > "$T/out.txt" 2>&1 & echo $! > "$T/pid" ); sleep 1
P=$(cat "$T/pid"); tr '\0' ' ' < /proc/$P/cmdline | grep -q collision_guard_swap && kill "$P"; sleep 1
[ "$(sum "$T/final.pak")" = "$OLD" ] && [ "$(sum "$T/new.pak")" = "$NEW" ] && [ ! -e "$T/final.pak.collision-not-judged" ]; ok $? "swap killed while the check runs: the OLD pak is under the final name, the new pak still under its own name, no marker"
mk; rm -f "$T/new.pak"; standin 'exit 0'; r=$(run); [ "$r" = 2 ] && [ "$(sum "$T/final.pak")" = "$OLD" ]; ok $? "no new pak: did not run, old pak untouched"
rm -f "$T/final.pak"; printf 'new pak\n' > "$T/new.pak"; standin 'exit 1'; r=$(run); [ "$r" = 1 ] && [ ! -e "$T/final.pak" ] && [ -e "$T/final.pak.COLLISION-GUARD-FAIL" ]; ok $? "first build, guard 1: no pak under the final name, the failed one lies aside"
lstand() { printf '#!/bin/bash\necho "LEVEL-COMPARE stand-in"; %s\n' "$1" > "$T/loss.sh"; }
mk; standin 'exit 0'; lstand 'exit 0'; r=$(LG=1 run); [ "$r" = 0 ] && [ "$(sum "$T/final.pak")" = "$NEW" ]; ok $? "loss guard 0 (nothing lost): the new pak is renamed"
mk; standin 'exit 0'; lstand 'echo "  LOSS actor X gone"; exit 1'; r=$(LG=1 run); [ "$r" = 1 ] && [ "$(sum "$T/final.pak")" = "$OLD" ] && [ "$(sum "$T/final.pak.LOSS-GUARD-FAIL")" = "$NEW" ] && grep -q "LOSS-GUARD FAIL" "$T/out.txt"; ok $? "loss guard 1: the OLD pak stays, the new pak lies aside as LOSS-GUARD-FAIL"
mk; standin 'exit 0'; lstand 'exit 2'; r=$(LG=1 run); [ "$r" = 3 ] && [ "$(sum "$T/final.pak")" = "$NEW" ] && [ -e "$T/final.pak.collision-not-judged" ]; ok $? "loss check could not read: not judged, marker, new pak renamed"
mk; standin 'exit 1'; lstand 'exit 0'; r=$(LG=1 run); [ "$r" = 1 ] && [ "$(sum "$T/final.pak")" = "$OLD" ]; ok $? "collision guard FAIL stays a FAIL whatever the loss check says"
rm -f "$T/final.pak"; printf 'new pak\n' > "$T/new.pak"; standin 'exit 0'; lstand 'exit 1'; r=$(LG=1 run); [ "$r" = 0 ] && [ -e "$T/final.pak" ]; ok $? "first build (no old pak): nothing to compare"
mk; standin 'exit 0'; lstand 'echo "  LOSS actor X gone"; exit 1'; r=$(MAPPORT_LOSS_REPORT_ONLY=1 LG=1 run); [ "$r" = 0 ] && [ "$(sum "$T/final.pak")" = "$NEW" ] && grep -q "LOSS-GUARD REPORT" "$T/out.txt"; ok $? "full build: a loss is reported, the new pak is renamed"
# the loss guard never skips without a line
rm -f "$T/final.pak"; printf 'new pak\n' > "$T/new.pak"; standin 'exit 0'; lstand 'exit 0'; r=$(LG=1 run); [ "$r" = 0 ] && grep -q "LOSS-GUARD NOT-RUN no old pak here" "$T/out.txt" && grep -q "LOSS-GUARD NOT-RUN no old pak here" "$T/rep.txt"; ok $? "no old pak: the line LOSS-GUARD NOT-RUN no old pak here is written (output and report)"
# loss_handin.sh: the same rule where a pak is handed in from another host
li() { LOSS_CHECK="bash $T/loss.sh" bash "$H/loss_handin.sh" M "$T/new.pak" "$T/old.pak" "$T/ok.txt" "${1:-0}"; }
printf 'new\n' > "$T/new.pak"; rm -f "$T/old.pak"; o=$(li); r=$?; [ $r = 0 ] && [ "$o" = "LOSS-GUARD NOT-RUN no old pak here" ]; ok $? "hand-in: no old pak = the NOT-RUN line, exit 0"
printf 'old\n' > "$T/old.pak"; lstand 'exit 0'; o=$(li); r=$?; [ $r = 0 ] && echo "$o" | grep -q "^LOSS-GUARD PASS"; ok $? "hand-in: nothing lost = PASS line"
lstand 'echo "  LOSS actor X gone"; exit 1'; o=$(li); r=$?; [ $r = 1 ] && echo "$o" | grep -q "^LOSS-GUARD FAIL: .*LOSS actor X gone"; ok $? "hand-in: a loss = FAIL line with the list, exit 1 (the caller does not hand the pak in)"
o=$(li 1); r=$?; [ $r = 0 ] && echo "$o" | grep -q "^LOSS-GUARD REPORT"; ok $? "hand-in: a full build reports the loss and does not hold"
lstand 'exit 2'; o=$(li); r=$?; [ $r = 0 ] && echo "$o" | grep -q "^LOSS-GUARD NOT-JUDGED"; ok $? "hand-in: a level that cannot be read = NOT-JUDGED line"
lstand 'echo "args: $*"; exit 0'; echo X > "$T/ok.txt"; o=$(li); echo "$o" | grep -q -- "--allow $T/ok.txt"; ok $? "hand-in: the loss-ok list is taken along (--allow)"
echo "$n tests, $bad failed"; [ $bad = 0 ]
