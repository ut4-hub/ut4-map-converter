#!/usr/bin/env bash
# test_handoff_fresh.sh: the hand-off guards (level checksum, handoff_fresh.sh, stage_handoff.sh, handoff_deliver, handoff_ok.sh, ready_record.py's gate and stale rule, publish_ready.sh's filter).  Offline.
set -u
R="$(cd "$(dirname "$0")/../.." && pwd)"; T=$(mktemp -d); trap 'rm -rf "$T"' EXIT; fail=0
ok() { if [ "$1" = 0 ]; then echo "PASS $2"; else echo "FAIL $2"; fail=1; fi; }
. "$R/level_sha.sh"
# --- level_sha.sh
mkdir -p "$T/l"; echo umapA > "$T/l/M.umap"; echo bdA > "$T/l/M_BuiltData.uasset"
a=$(level_sha256 "$T/l/M.umap" "$T/l/M_BuiltData.uasset"); [ ${#a} = 64 ]; ok $? "level_sha256 gives one 64 hex value"
b=$(level_sha256 "$T/l/M.umap" "$T/l/M_BuiltData.uasset"); [ "$a" = "$b" ]; ok $? "... the same twice"
echo bdB > "$T/l/M_BuiltData.uasset"; c=$(level_sha256 "$T/l/M.umap" "$T/l/M_BuiltData.uasset"); [ "$a" != "$c" ]; ok $? "... another BuiltData, another value"
level_sha256 "$T/l/M.umap" "$T/l/none" >/dev/null 2>&1; [ $? != 0 ]; ok $? "... a missing file: no value"
# --- handoff_fresh.sh decision table
H="$T/h/FR-X"; mkdir -p "$H"; now=$(python3 -c 'import time; print(int(time.time()))'); iso() { python3 -c "import time,sys; print(time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime($1)))"; }
bash "$R/handoff_fresh.sh" "$H" - - >/dev/null 2>&1; [ $? = 1 ]; ok $? "no STAGED: refused"
iso $((now-7200)) > "$H/STAGED"; echo "$a" > "$H/LEVEL_SHA256"
v=$(bash "$R/handoff_fresh.sh" "$H" "$a" "$now"); [ $? = 0 ] && echo "$v" | grep -q "^OK"; ok $? "same level checksum, staged 2 h before the pak (a pak-only rebuild, DM-Mik14b): OK"
v=$(bash "$R/handoff_fresh.sh" "$H" "$c" "$((now-9000))"); [ $? = 1 ] && echo "$v" | grep -q "^REFUSE FR-X: .*not the level"; ok $? "another level checksum, staged AFTER the pak: refused (a time cannot say it is fine)"
rm -f "$H/LEVEL_SHA256"
# no LEVEL_SHA256 in the hand-off but the pak has a checksum: the level in the folder is computed and compared: other level = refused (also when staged after the pak), same = OK and the file is written
mkdir -p "$H/Content/RecoveredMaps"; echo um > "$H/Content/RecoveredMaps/FR-X.umap"; echo bd > "$H/Content/RecoveredMaps/FR-X_BuiltData.uasset"
iso $((now+600)) > "$H/STAGED"; v=$(bash "$R/handoff_fresh.sh" "$H" "$a" "$now"); [ $? = 1 ] && echo "$v" | grep -q "no LEVEL_SHA256"; ok $? "no hand-off checksum, the staged level is not the pak's: refused even when staged AFTER the pak"
own=$(level_sha256 "$H/Content/RecoveredMaps/FR-X.umap" "$H/Content/RecoveredMaps/FR-X_BuiltData.uasset"); v=$(bash "$R/handoff_fresh.sh" "$H" "$own" "$now"); [ $? = 0 ] && echo "$v" | grep -q "^OK" && [ "$(cat "$H/LEVEL_SHA256")" = "$own" ]; ok $? "no hand-off checksum, the staged level IS the pak's: OK and LEVEL_SHA256 written"
rm -f "$H/LEVEL_SHA256"; rm -rf "$H/Content"; v=$(bash "$R/handoff_fresh.sh" "$H" "$a" "$now"); [ $? = 1 ] && echo "$v" | grep -q "no LEVEL_SHA256"; ok $? "no hand-off checksum and no level in the folder: not computable, refused"
iso $((now-7200)) > "$H/STAGED"; bash "$R/handoff_fresh.sh" "$H" - "$now" >/dev/null 2>&1; [ $? = 1 ]; ok $? "no checksum on either side: the time rule, staged 2 h before the pak: refused"
# an old folder under the current path (a stale client view of a swapped hand-off): its LEVEL_SHA256 is the old level, the pak's is the new one: refused
echo "$c" > "$H/LEVEL_SHA256"; iso $((now-600)) > "$H/STAGED"; v=$(bash "$R/handoff_fresh.sh" "$H" "$a" "$now"); [ $? = 1 ] && echo "$v" | grep -q "not the level of the Linux pak"; ok $? "stale view (old folder, old level) under the current path: refused"
grep -q 'ls -i "$(dirname "$H")"' "$R/handoff_fresh.sh"; ok $? "the parent folder is listed before the hand-off is read"
rm -f "$H/LEVEL_SHA256"; iso $((now-7200)) > "$H/STAGED"
iso $((now-30)) > "$H/STAGED"; bash "$R/handoff_fresh.sh" "$H" - "$now" >/dev/null; ok $? "no checksums, staged 30 s before the pak (60 s tolerance): OK"
iso $((now-61)) > "$H/STAGED"; bash "$R/handoff_fresh.sh" "$H" - "$now" >/dev/null 2>&1; [ $? = 1 ]; ok $? "no checksums, staged 61 s before the pak: refused"
bash "$R/handoff_fresh.sh" "$H" - - >/dev/null; ok $? "nothing known about the pak: nothing to compare, OK"
# --- stage_handoff.sh: writes LEVEL_SHA256, refuses a level that is not the pak's
export HANDOFF_MIN_PRISTINE=0      # the fake tree has no list of original files
S="$T/s"; mkdir -p "$S/scr" "$S/work" "$S/content/RecoveredMaps" "$S/rec/FR-X/paks" "$S/ue/Engine/Build"; cp "$R/stage_handoff.sh" "$R/level_sha.sh" "$R/handoff_fill_empty.sh" "$R/handoff_own_packages.py" "$S/scr/"
echo '{"CompatibleChangelist": 1234}' > "$S/ue/Engine/Build/Build.version"
cat > "$S/scr/mapport_env.sh" <<ENV
export MAPPORT_WORK=$S/work MAPPORT_CONTENT=$S/content MAPPORT_UE=$S/ue MAPPORT_UE_VERSION=5.9 MAPPORT_RECOVERED=$S/rec
ENV
printf "/Game/RecoveredMaps/FR-X\n/Game/Foo/Bar\n" > "$S/work/FR-X-closure.txt"; echo umapA > "$S/content/RecoveredMaps/FR-X.umap"; echo bdA > "$S/content/RecoveredMaps/FR-X_BuiltData.uasset"; touch "$S/rec/FR-X/paks/FR-X-Recovered-LinuxNoEditor.pak"
mkdir -p "$S/rec/FR-X/cooked/Linux/UnrealTournament/Content/RecoveredMaps"; echo ck > "$S/rec/FR-X/cooked/Linux/UnrealTournament/Content/RecoveredMaps/FR-X.umap"
bash "$S/scr/stage_handoff.sh" FR-X "$S/out" >/dev/null 2>&1; rc=$?; [ $rc = 0 ] && [ -s "$S/out/FR-X/LEVEL_SHA256" ] && [ "$(cat "$S/out/FR-X/LEVEL_SHA256")" = "$(level_sha256 "$S/content/RecoveredMaps/FR-X.umap" "$S/content/RecoveredMaps/FR-X_BuiltData.uasset")" ]; ok $? "stage_handoff.sh writes LEVEL_SHA256 of the staged level (no pak checksum: staged)"
level_sha256 "$S/content/RecoveredMaps/FR-X.umap" "$S/content/RecoveredMaps/FR-X_BuiltData.uasset" > "$S/rec/FR-X/paks/FR-X-Recovered-LinuxNoEditor.pak.level_sha256"
bash "$S/scr/stage_handoff.sh" FR-X "$S/out" >/dev/null 2>&1; [ $? = 0 ] && [ -f "$S/out/FR-X/STAGED" ]; ok $? "the level is the pak's: staged"
echo umapB > "$S/content/RecoveredMaps/FR-X.umap"; bash "$S/scr/stage_handoff.sh" FR-X "$S/out" > "$S/o.txt" 2>&1; [ $? = 4 ] && grep -q "is not the level the Linux pak" "$S/o.txt" && [ ! -e "$S/out/FR-X.new/STAGED" ]; ok $? "the tree's level is NOT the pak's (a later repair saved it): FATAL 4, no STAGED"
HANDOFF_ANY_LEVEL=1 bash "$S/scr/stage_handoff.sh" FR-X "$S/out" >/dev/null 2>&1; [ $? = 0 ]; ok $? "... HANDOFF_ANY_LEVEL=1 (looked at): staged"
# a package the Linux cook wrote (here MatFix/M_New) that the closure lacks: taken from the host's Content; not there either = FATAL 5
CKD="$S/rec/FR-X/cooked/Linux/UnrealTournament/Content/RecoveredMaps/MatFix"; mkdir -p "$CKD" "$S/content/RecoveredMaps/MatFix"; touch "$CKD/M_New.uasset" "$CKD/M_New.uexp"; echo mA > "$S/content/RecoveredMaps/MatFix/M_New.uasset"
HANDOFF_ANY_LEVEL=1 bash "$S/scr/stage_handoff.sh" FR-X "$S/out" > "$S/o.txt" 2>&1; [ $? = 0 ] && [ -f "$S/out/FR-X/Content/RecoveredMaps/MatFix/M_New.uasset" ]; ok $? "a package of the Linux cook that the closure lacks is staged from the host's Content"
rm -f "$S/content/RecoveredMaps/MatFix/M_New.uasset"; touch "$CKD/M_Gone.uasset"
HANDOFF_ANY_LEVEL=1 bash "$S/scr/stage_handoff.sh" FR-X "$S/out" > "$S/o.txt" 2>&1; [ $? = 5 ] && grep -q "M_Gone" "$S/o.txt" && [ ! -e "$S/out/FR-X.new/STAGED" ]; ok $? "a package of the Linux cook that this host does not have = FATAL 5, no STAGED"
rm -rf "$S/rec/FR-X/cooked"; mkdir -p "$S/rec/FR-X/cooked/Linux/UnrealTournament/Content/RecoveredMaps"; echo ck > "$S/rec/FR-X/cooked/Linux/UnrealTournament/Content/RecoveredMaps/FR-X.umap"
# a host that has no Linux pak of the map (the pak lives on the batch host): staging must still work and keep the default stem (FR-Canyon_MMT 2026-12-26: it died after wiping the old hand-off)
rm -f "$S/rec/FR-X/paks/"*; HANDOFF_ANY_LEVEL=1 bash "$S/scr/stage_handoff.sh" FR-X "$S/out" > "$S/o.txt" 2>&1; [ $? = 0 ] && [ -f "$S/out/FR-X/STAGED" ] && [ "$(cat "$S/out/FR-X/PAKSTEM")" = FR-X-Recovered ]; ok $? "no Linux pak on this host: staged, default stem"
# the script dies in the middle (FATAL 5: a cooked package this host does not have) = the OLD hand-off is byte-identical (no wipe first), exit not 0, no new folder left
rm -rf "$S/out" "$S/rec/FR-X/cooked"; mkdir -p "$S/rec/FR-X/cooked/Linux/UnrealTournament/Content/RecoveredMaps"; echo ck > "$S/rec/FR-X/cooked/Linux/UnrealTournament/Content/RecoveredMaps/FR-X.umap"; HANDOFF_ANY_LEVEL=1 bash "$S/scr/stage_handoff.sh" FR-X "$S/out" >/dev/null 2>&1; mkdir -p "$S/out/FR-X/win64"; echo OLDMARK > "$S/out/FR-X/win64/DONE"
tree_hash() { (cd "$1" && find . -type f | LC_ALL=C sort | xargs shasum -a 256 | shasum -a 256 | cut -c1-64); }
h0=$(tree_hash "$S/out/FR-X")
CKD2="$S/rec/FR-X/cooked/Linux/UnrealTournament/Content/RecoveredMaps/MatFix"; mkdir -p "$CKD2"; touch "$CKD2/M_Gone2.uasset"
HANDOFF_ANY_LEVEL=1 bash "$S/scr/stage_handoff.sh" FR-X "$S/out" > "$S/o.txt" 2>&1; rc=$?; [ $rc != 0 ] && [ "$(tree_hash "$S/out/FR-X")" = "$h0" ] && [ -z "$(ls -d "$S/out/FR-X.new"* 2>/dev/null)" ] && [ ! -e "$S/out/.old" ]; ok $? "stage_handoff aborts in the middle: the old hand-off is byte-identical, exit not 0, nothing left beside it"
# a good run with the SAME level: win64 is carried into the new hand-off, the old one is in .old (one version per map)
rm -rf "$S/rec/FR-X/cooked"; mkdir -p "$S/rec/FR-X/cooked/Linux/UnrealTournament/Content/RecoveredMaps"; echo ck > "$S/rec/FR-X/cooked/Linux/UnrealTournament/Content/RecoveredMaps/FR-X.umap"; sleep 1; HANDOFF_ANY_LEVEL=1 bash "$S/scr/stage_handoff.sh" FR-X "$S/out" > "$S/o.txt" 2>&1; [ $? = 0 ] && [ "$(cat "$S/out/FR-X/win64/DONE")" = OLDMARK ] && [ "$(ls -d "$S/out/.old/FR-X-"* | wc -l | tr -d ' ')" = 1 ] && grep -q "kept win64" "$S/o.txt"; ok $? "same level: win64 is kept in the new hand-off, the old one is in .old"
# a DIFFERENT level: win64 is not carried over, it stays in .old, the script says so; still one old version only
echo umapC > "$S/content/RecoveredMaps/FR-X.umap"; level_sha256 "$S/content/RecoveredMaps/FR-X.umap" "$S/content/RecoveredMaps/FR-X_BuiltData.uasset" > "$S/rec/FR-X/paks/FR-X-Recovered-LinuxNoEditor.pak.level_sha256"; touch "$S/rec/FR-X/paks/FR-X-Recovered-LinuxNoEditor.pak"; sleep 1
bash "$S/scr/stage_handoff.sh" FR-X "$S/out" > "$S/o.txt" 2>&1; [ $? = 0 ] && [ ! -e "$S/out/FR-X/win64" ] && grep -q "NOT kept: win64" "$S/o.txt" && [ "$(ls -d "$S/out/.old/FR-X-"* | wc -l | tr -d ' ')" = 1 ] && [ -f "$(ls -d "$S/out/.old/FR-X-"*)/win64/DONE" ]; ok $? "other level: win64 stays in .old (said so), one old version per map"
# --- handoff_deliver (fake ssh: runs the command here)
mkdir -p "$T/bin"; cat > "$T/bin/ssh" <<'FS'
#!/bin/bash
while [ "${1:-}" = -o ]; do shift 2; done; shift; exec bash -c "$*"
FS
chmod +x "$T/bin/ssh"; ( export PATH="$T/bin:$PATH"; BH=x BD="$T/bd"; . "$R/batch59_remote_lib.sh"
  mkdir -p "$T/lh/FR-X/Content" "$T/share/FR-X/win64"; echo a > "$T/lh/FR-X/Content/a.uasset"; echo old > "$T/share/FR-X/win64/DONE"; iso $now > "$T/lh/FR-X/STAGED"
  handoff_deliver FR-X "$T/lh" "fakehost:$T/share" > "$T/d.txt" 2>&1; echo "rc=$?" >> "$T/d.txt" )
grep -q "rc=0" "$T/d.txt" && [ -f "$T/share/FR-X/Content/a.uasset" ] && [ -f "$T/share/FR-X/STAGED" ] && [ ! -e "$T/share/FR-X/win64" ] && [ -z "$(ls -A "$T/share" | grep '^\.')" ]; ok $? "handoff_deliver: side folder, checksum, swapped in (old folder gone), STAGED last, no side folder left"
cmp -s "$T/lh/FR-X/STAGED" "$T/share/FR-X/STAGED"; ok $? "... STAGED keeps the staging time"
# a share that cannot be written: the old folder stays
( export PATH="$T/bin:$PATH"; BH=x BD="$T/bd"; . "$R/batch59_remote_lib.sh"; handoff_deliver FR-X "$T/lh" "fakehost:$T/d.txt/share" > "$T/d2.txt" 2>&1; echo "rc=$?" >> "$T/d2.txt" ); grep -q "rc=1" "$T/d2.txt" && grep -q "HAND-OFF PUSH FAILED" "$T/d2.txt"; ok $? "handoff_deliver to an unwritable share: failed, said so"
# --- handoff_ok.sh
mkdir -p "$T/b1" "$T/hw"; printf 'export MAPPORT_HANDOFF=%s\n' "$T/hw" > "$T/b1/mapport_host.env"; bash "$R/tools/batch59/auto/handoff_ok.sh" "$T/b1" local >/dev/null; ok $? "handoff_ok: a writable local folder"
printf 'export MAPPORT_HANDOFF=%s\n' "$T/none" > "$T/b1/mapport_host.env"; v=$(bash "$R/tools/batch59/auto/handoff_ok.sh" "$T/b1" local); [ $? = 1 ] && echo "$v" | grep -q "NO hand-off target"; ok $? "handoff_ok: no folder, no push target: refused with a reason"
printf 'export MAPPORT_HANDOFF=%s\nexport MAPPORT_HANDOFF_PUSH=fakehost:%s\n' "$T/none" "$T/hw" > "$T/b1/mapport_host.env"; PATH="$T/bin:$PATH" bash "$R/tools/batch59/auto/handoff_ok.sh" "$T/b1" local >/dev/null; ok $? "handoff_ok: a push target whose share is writable"
# --- mac_cook_pak.sh: the copy is checked against SHA256SUMS before the cook (fake engine tree: the cook itself cannot start, only the checks run)
U="$T/ue"; mkdir -p "$U/UnrealTournament/Content" "$T/ms" "$T/ddc/Buckets"; echo '{}' > "$U/UnrealTournament/UnrealTournament.uproject"; echo base > "$T/base.txt"
HM="$T/hm/FR-Y"; mkdir -p "$HM/Content/RecoveredMaps"; echo u > "$HM/Content/RecoveredMaps/FR-Y.umap"; echo b > "$HM/Content/RecoveredMaps/FR-Y_BuiltData.uasset"; echo /Game/RecoveredMaps/FR-Y > "$HM/closure.txt"
( cd "$HM" && find Content closure.txt -type f | LC_ALL=C sort | xargs shasum -a 256 > SHA256SUMS ); date -u +%FT%TZ > "$HM/STAGED"
mkdir -p "$T/nopg"; printf '#!/bin/bash\nexit 1\n' > "$T/nopg/pgrep"; chmod +x "$T/nopg/pgrep"; printf '#!/bin/bash\necho Filesystem; echo "x 1 1 99 1%% /"\n' > "$T/nopg/df"; chmod +x "$T/nopg/df"
mc() { PATH="$T/nopg:$PATH" UE59MAC="$U" MAC_SCRATCH="$T/ms" MAPPORT_DDC="$T/ddc" bash "$R/mac_cook_pak.sh" FR-Y "$HM" "$HM/closure.txt" "$T/base.txt" 2>&1; }
o=$(mc); echo "$o" | grep -q "copy checked against SHA256SUMS: 2 files equal"; ok $? "mac_cook_pak: a complete copy passes the SHA256SUMS check"
rm "$HM/Content/RecoveredMaps/FR-Y_BuiltData.uasset"; o=$(mc); rc=$?; [ $rc = 5 ] && echo "$o" | grep -q "FATAL: the copy differs.*BuiltData"; ok $? "mac_cook_pak: BuiltData missing from the copy: FATAL 5, no cook"
echo b > "$HM/Content/RecoveredMaps/FR-Y_BuiltData.uasset"; echo other > "$HM/Content/RecoveredMaps/FR-Y.umap"; o=$(mc); [ $? = 5 ]; ok $? "mac_cook_pak: another checksum: FATAL 5"
rm "$HM/SHA256SUMS"; o=$(mc); [ $? = 5 ] && echo "$o" | grep -q "no SHA256SUMS"; ok $? "mac_cook_pak: no SHA256SUMS: no cook"
# SHA256SUMS that checks nothing: no Content/ line at all, the level missing from it, an existing BuiltData missing from it
echo b > "$HM/Content/RecoveredMaps/FR-Y_BuiltData.uasset"; echo u > "$HM/Content/RecoveredMaps/FR-Y.umap"; ( cd "$HM" && shasum -a 256 closure.txt > SHA256SUMS ); o=$(mc); [ $? = 5 ] && echo "$o" | grep -q "names no Content"; ok $? "mac_cook_pak: SHA256SUMS without a Content/ line: FATAL 5 (not '0 files equal')"
( cd "$HM" && shasum -a 256 Content/RecoveredMaps/FR-Y_BuiltData.uasset closure.txt > SHA256SUMS ); o=$(mc); [ $? = 5 ] && echo "$o" | grep -q "level Content/RecoveredMaps/FR-Y.umap is not in SHA256SUMS"; ok $? "mac_cook_pak: the level itself not in SHA256SUMS: FATAL 5"
( cd "$HM" && shasum -a 256 Content/RecoveredMaps/FR-Y.umap closure.txt > SHA256SUMS ); o=$(mc); [ $? = 5 ] && echo "$o" | grep -q "FR-Y_BuiltData.uasset is in the hand-off but not in SHA256SUMS"; ok $? "mac_cook_pak: an existing BuiltData not in SHA256SUMS: FATAL 5"
HP="$T/hm/FR-P+"; mkdir -p "$HP/Content/RecoveredMaps"; echo u > "$HP/Content/RecoveredMaps/FR-P+.umap"; echo b > "$HP/Content/RecoveredMaps/FR-P+_BuiltData.uasset"; echo x > "$HP/closure.txt"
( cd "$HP" && find Content closure.txt -type f | LC_ALL=C sort | xargs shasum -a 256 > SHA256SUMS ); date -u +%FT%TZ > "$HP/STAGED"
o=$(PATH="$T/nopg:$PATH" UE59MAC="$U" MAC_SCRATCH="$T/ms" MAPPORT_DDC="$T/ddc" bash "$R/mac_cook_pak.sh" "FR-P+" "$HP" "$HP/closure.txt" "$T/base.txt" 2>&1); echo "$o" | grep -q "copy checked against SHA256SUMS: 2 files equal"; ok $? "mac_cook_pak: a map name with a plus sign passes the SUMS check (names are text, not patterns)"
# --- handoff_copy_check.sh (the Windows cook's check; the same rules as the Mac cook)
HW="$T/hw2/FR-W+"; CP="$T/cp2"; mkdir -p "$HW/Content/RecoveredMaps" "$CP/Content/RecoveredMaps"; echo u > "$HW/Content/RecoveredMaps/FR-W+.umap"; echo b > "$HW/Content/RecoveredMaps/FR-W+_BuiltData.uasset"; echo x > "$HW/closure.txt"
( cd "$HW" && find Content closure.txt -type f | LC_ALL=C sort | xargs shasum -a 256 > SHA256SUMS ); cp -R "$HW/Content/." "$CP/Content/"
cc() { bash "$R/handoff_copy_check.sh" "FR-W+" "$HW" "$CP" 2>&1; }
o=$(cc); [ $? = 0 ] && echo "$o" | grep -q "^OK FR-W+: the copy equals the hand-off (2 files"; ok $? "copy check: an equal copy passes (plus sign in the name)"
rm "$CP/Content/RecoveredMaps/FR-W+_BuiltData.uasset"; o=$(cc); [ $? = 5 ] && echo "$o" | grep -q "^REFUSE FR-W+: the copy differs.*BuiltData"; ok $? "copy check: BuiltData missing from the copy: refused, one line naming the map"
echo b > "$CP/Content/RecoveredMaps/FR-W+_BuiltData.uasset"; echo other > "$CP/Content/RecoveredMaps/FR-W+.umap"; o=$(cc); [ $? = 5 ]; ok $? "copy check: another checksum: refused"
echo u > "$CP/Content/RecoveredMaps/FR-W+.umap"; ( cd "$HW" && shasum -a 256 closure.txt > SHA256SUMS ); o=$(cc); [ $? = 5 ] && echo "$o" | grep -q "names no Content"; ok $? "copy check: SHA256SUMS without a Content/ line: refused (not 0 files equal)"
( cd "$HW" && shasum -a 256 Content/RecoveredMaps/FR-W+_BuiltData.uasset > SHA256SUMS ); o=$(cc); [ $? = 5 ] && echo "$o" | grep -q "level Content/RecoveredMaps/FR-W+.umap is not in SHA256SUMS"; ok $? "copy check: the level not in SHA256SUMS: refused"
( cd "$HW" && shasum -a 256 Content/RecoveredMaps/FR-W+.umap > SHA256SUMS ); o=$(cc); [ $? = 5 ] && echo "$o" | grep -q "BuiltData.uasset is in the hand-off but not in SHA256SUMS"; ok $? "copy check: an existing BuiltData not in SHA256SUMS: refused"
# --- ready_record.py / publish_ready.sh: source-level checks of the rules (they need a whole build tree to run)
grep -q "def handoff_gate" "$R/ready_record.py" && grep -q "level_of(p)" "$R/ready_record.py" && grep -q "_lin_lv" "$R/ready_record.py"; ok $? "ready_record.py: hand-off gate and the level checksum in the stale rule"
grep -q "LVBAD" "$R/publish_ready.sh" && grep -q "level checksums differ" "$R/publish_ready.sh"; ok $? "publish_ready.sh: refuses a pak of another level"
grep -q "handoff_fresh.sh" "$R/mac_cook_pak.sh" && grep -q "handoff_fresh.sh" "$R/batch59_mac.sh" && grep -q "level_sha256" "$R/rebake.sh" && grep -q "LEVEL-SHA256" "$R/rebake.sh"; ok $? "mac_cook_pak.sh, batch59_mac.sh, rebake.sh use the checksum guard"
exit $fail
