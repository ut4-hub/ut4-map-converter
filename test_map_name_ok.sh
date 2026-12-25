#!/usr/bin/env bash
# test_map_name_ok.sh: the one name rule and that every caller uses it before its claim.  bash test_map_name_ok.sh
H="$(cd "$(dirname "$0")" && pwd)"; fail=0
ok() { if [ "$1" = 0 ]; then echo "ok   $2"; else echo "FAIL $2"; fail=$((fail+1)); fi; }
. "$H/map_name_ok.sh"
for n in FR-Heist+ FR-Coastal CTF-Face2-UT99_metal-4 DM-Mythic-utcc1578 v1.2; do map_name_ok "$n" 2>/dev/null; ok $? "accepts $n"; done
for n in "CTF-Utulek-WindowsNoEditor (1)" "DM-Müller" "FR-a[b]" "FR-x y" "" "-FR" 'FR-a$b'; do map_name_ok "$n" 2>/dev/null; [ $? = 1 ]; ok $? "refuses '$n'"; done
# the inline rule of rebake.sh is the same character set
want=$(grep -o '\*\[!A-Za-z0-9_.+-\]\*' "$H/rebake.sh" | head -1); [ "$want" = "$MAP_NAME_BAD" ]; ok $? "rebake.sh refuses the same set as map_name_ok.sh ($want)"
# every caller sources the helper and calls it before it claims / builds / stages
chk() { f=$1; claim=$2; a=$(grep -n 'map_name_ok "\$M"' "$H/$f" | head -1 | cut -d: -f1); b=$(grep -nF "$claim" "$H/$f" | head -1 | cut -d: -f1)
        [ -n "$a" ] && [ -n "$b" ] && [ "$a" -lt "$b" ]; ok $? "$f: map_name_ok (line ${a:-none}) before '$claim' (line ${b:-none})"; }
chk batch59_worker.sh 'mkdir "$B/claims/$M"'
chk batch59_worker_remote.sh 'mkdir $RB/claims'
chk tools/batch59/reconvert_map.sh 'START $M'
chk tools/batch59/utcc_stage.sh 'want=$(ssh'
echo "$fail failed"; exit $((fail>0))
