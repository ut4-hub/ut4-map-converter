#!/usr/bin/env bash
# test_fp_drift.sh: the hand-over to the laptop compares the frozen script copy with the release in force (req_sums.py check, exit 0 same / 1 different / 2 not checkable)
HERE="$(cd "$(dirname "$0")" && pwd)"; f="$HERE/auto/push_job_fp.sh"; fail=0; T=$(mktemp -d); trap 'rm -rf "$T"' EXIT
ok() { if eval "$2"; then echo "PASS $1"; else echo "FAIL $1"; fail=1; fi; }
. "$HERE/auto/fp_drift.sh"
ok "same (0): hand over" '[ "$(drift_verdict 0 1)" = go ] && [ "$(drift_verdict 0 0)" = go ]'
ok "different (1): no hand-over" '[ "$(drift_verdict 1 1)" = back ] && [ "$(drift_verdict 1 0)" = back ]'
ok "not checkable (2/3), required.sums never written: hand over" '[ "$(drift_verdict 2 0)" = go ] && [ "$(drift_verdict 3 0)" = go ]'
ok "not checkable (2/3) after required.sums was written (#armed): no hand-over" '[ "$(drift_verdict 2 1)" = back ] && [ "$(drift_verdict 3 1)" = back ]'
ok "the job reads the #armed first line of bq req-sums" 'grep -q "#armed" "$f"'
ok "the job runs req_sums.py check on the laptop with the sums of bq req-sums" 'grep -q "req_sums.py check --sums state/req.sums --work" "$f" && grep -q "req-sums" "$f"'
ok "a different copy exits 254 (the row goes back without a try) after ONE event" 'grep -A4 "drift_verdict \"\$drc\"" "$f" | grep -q "event" && grep -A5 "drift_verdict \"\$drc\"" "$f" | grep -q "exit 254"'
ok "the event is written once per message (message file)" 'grep -q "RMSG" "$f"'
ok "the comparison stands before the laptop is touched (source transfer, cleanup)" 'a=$(grep -n "^\. .*fp_drift.sh" "$f" | head -1 | cut -d: -f1); b=$(grep -n "^# ---- leftovers of an earlier lost job" "$f" | head -1 | cut -d: -f1); [ -n "$a" ] && [ "$a" -lt "$b" ]'
# a real run of req_sums.py check on a laptop-shaped folder (top-level files, gates/, only autolib.py in auto/, the five tools flat) with the options the push job passes
R="$HERE/auto/req_sums.py"; W="$T/w"; mkdir -p "$W/gates" "$W/auto"; echo a > "$W/a.py"; echo g > "$W/gates/g.py"; echo ld > "$W/leg_drift.py"; echo al > "$W/auto/autolib.py"
sh() { shasum -a 256 "$1" | cut -c1-64; }
{ printf '#armed\n'; for x in "a.py a.py" "gates/g.py gates/g.py" "tools/batch59/leg_drift.py leg_drift.py" "tools/batch59/auto/autolib.py auto/autolib.py"; do set -- $x; printf 'c1\t%s\t%s\n' "$1" "$(sh "$W/$2")"; done
  printf 'c1\ttools/batch59/auto/bq.py\t%064d\nc1\ttools/batch59/walk_judge.py\t%064d\n' 1 2; } > "$T/sums"
chk() { python3 "$R" check --sums "$T/sums" --work "$W" --host hx --optional tools/batch59/ --required tools/batch59/leg_drift.py --required tools/batch59/reconvert_map.sh --required tools/batch59/resume_level.sh --required tools/batch59/mat_upgrade2.sh --required tools/batch59/killz_reach.py --required tools/batch59/auto/autolib.py 2>&1; }
o=$(chk); rc=$?; ok "real check, laptop layout, the other tools/batch59 files missing: same (rc $rc)" '[ "$rc" = 0 ]'
echo stale > "$W/leg_drift.py"; o=$(chk); rc=$?; ok "real check: a stale leg_drift.py is drift and named (rc $rc)" '[ "$rc" = 1 ] && echo "$o" | grep -q leg_drift.py'
echo ld > "$W/leg_drift.py"; rm "$W/auto/autolib.py"; o=$(chk); rc=$?; ok "real check: a missing required tool counts (rc $rc)" '[ "$rc" = 1 ] && echo "$o" | grep -q autolib.py'
echo al > "$W/auto/autolib.py"; echo x > "$W/a.py"; o=$(chk); rc=$?; ok "real check: a changed top-level file is drift (rc $rc)" '[ "$rc" = 1 ] && echo "$o" | grep -q "a.py"'
: > "$T/sums"; o=$(chk); rc=$?; ok "real check: empty sums are not checkable (rc $rc)" '[ "$rc" = 2 ]'
# the cleanup guard: nothing of a map is deleted while a package of it is not on the batch host with the same checksum (2026-12-26 FR-Heist+: SS_FR_Heist+ existed only on the laptop)
. "$HERE/auto/fp_scratch_guard.sh"
G="$T/g"; mkdir -p "$G/lap/Content/RecoveredMaps/MatFix" "$G/hand/Content/RecoveredMaps/MatFix" "$G/rec" "$G/tree/RecoveredMaps"
for r in M.umap M_BuiltData.uasset MatFix/m1.uasset; do echo "data-$r" > "$G/lap/Content/RecoveredMaps/$r"; done
cp -R "$G/lap/Content/RecoveredMaps/." "$G/hand/Content/RecoveredMaps/"
lst() { (cd "$G/lap/Content/RecoveredMaps" && find . -type f -print0 | xargs -0 sha256sum 2>/dev/null || (find . -type f -print0 | xargs -0 shasum -a 256)); }
gm() { lst | guard_missing "$G/hand/Content/RecoveredMaps" "$G/rec" "$G/tree/RecoveredMaps"; }
ok "guard: every file of the laptop is on the batch host with the same checksum: nothing missing" '[ -z "$(gm)" ]'
echo "screenshot" > "$G/lap/Content/RecoveredMaps/SS_M.uasset"
ok "guard: a package that exists only on the laptop is named (the scratch would be kept)" '[ "$(gm)" = "SS_M.uasset" ]'
cp "$G/lap/Content/RecoveredMaps/SS_M.uasset" "$G/rec/SS_M.uasset"
ok "guard: the same file in the map's recovered folder counts" '[ -z "$(gm)" ]'
echo other > "$G/rec/SS_M.uasset"
ok "guard: a file of that name with ANOTHER checksum does not count" '[ "$(gm)" = "SS_M.uasset" ]'
rm "$G/rec/SS_M.uasset"; cp "$G/lap/Content/RecoveredMaps/SS_M.uasset" "$G/tree/RecoveredMaps/"
ok "guard: the batch host's content tree counts too" '[ -z "$(gm)" ]'
echo master > "$G/lap/Content/RecoveredMaps/M_RecoveredPBR.uasset"; mkdir -p "$G/lap/Content/RecoveredMaps/CollFix"; echo cf > "$G/lap/Content/RecoveredMaps/CollFix/SM_X.uasset"
ok "guard: a shared master is missing on the batch host: named" '[ "$(gm | sort | tr "\n" " ")" = "CollFix/SM_X.uasset M_RecoveredPBR.uasset " ]'
echo older > "$G/tree/RecoveredMaps/M_RecoveredPBR.uasset"; mkdir -p "$G/tree/RecoveredMaps/CollFix"; echo cf0 > "$G/tree/RecoveredMaps/CollFix/SM_X.uasset"
ok "guard: a shared master whose name is in the batch host's tree counts although its bytes differ" '[ -z "$(gm)" ]'
ok "the job runs the guard before it deletes the map scratch, keeps it and marks it" 'a=$(grep -n "guard_missing\|GUARD_LOOP" "$f" | head -1 | cut -d: -f1); b=$(grep -n "^fp \"cd .\$WB. && rm -rf mapsrc-out/.\$M." "$f" | head -1 | cut -d: -f1); [ -n "$a" ] && [ -n "$b" ] && [ "$a" -lt "$b" ] && grep -q "KEPT-\$M" "$f"'
ok "the job ships the work files (actor dump) to the batch host before the scratch is deleted, without overwriting, and keeps the scratch when the dump is not there" 'a=$(grep -n "keep-old-files" "$f" | head -1 | cut -d: -f1); b=$(grep -n "^fp \"cd .\$WB. && rm -rf mapsrc-out/.\$M." "$f" | head -1 | cut -d: -f1); [ -n "$a" ] && [ -n "$b" ] && [ "$a" -lt "$b" ] && grep -q "actor dump of .*not on the batch host" "$f"'
ok "a repair compares the hand-off LEVEL_SHA256 with the record's Linux pak level_sha256 first (equal = start, different = refuse); the time rule is only the fallback" 'a=$(grep -n "hl=\$(bh" "$f" | head -1 | cut -d: -f1); b=$(grep -n "is not newer than the last build" "$f" | head -1 | cut -d: -f1); [ -n "$a" ] && [ -n "$b" ] && [ "$a" -lt "$b" ] && grep -q "is not the level of the last Linux pak" "$f"'
ok "a row may say REPAIR_HANDOFF_OK=1 where neither level checksum is known (the time rule then does not apply)" 'grep -q "REPAIR_HANDOFF_OK" "$f" && [ "$(grep -n "REPAIR_HANDOFF_OK" "$f" | head -1 | cut -d: -f1)" -lt "$(grep -n "is not newer than the last build" "$f" | head -1 | cut -d: -f1)" ]'
ok "the delivery runs the loss guard (loss_handin.sh) before the old pak is backed up and replaced; FAIL = the new pak is not handed in and the job fails; the loss-ok list travels with the legs" 'a=$(grep -n "loss_handin.sh" "$f" | head -1 | cut -d: -f1); b=$(grep -n "BK=.*reconvert-backup" "$f" | head -1 | cut -d: -f1); [ -n "$a" ] && [ -n "$b" ] && [ "$a" -lt "$b" ] && grep -q "LOSS-GUARD-FAIL" "$f" && grep -q -- "-loss-ok" "$f"'
M='FR-Heist+'; q=$(printf %s "$M" | sed 's/[][+.*^$?(){}|\\]/\\&/g'); mkdir -p "$T/wf"; : > "$T/wf/FR-Heist+-actors.json"; : > "$T/wf/FR-Heists-x.txt"
ok "work-file list: a map name with a regex character (FR-Heist+) matches its own files only" '[ "$(cd "$T/wf" && ls | grep -E "^${q}[-_]")" = "FR-Heist+-actors.json" ]'
ok "a kept scratch stops the next preflight from wiping it" 'a=$(grep -n "state/KEPT-" "$f" | head -1 | cut -d: -f1); b=$(grep -n "^if \[ -z \"\$have_rc\" \]" "$f" | head -1 | cut -d: -f1); [ -n "$a" ] && [ "$a" -lt "$b" ]'
S="$HERE/auto/fp_sync.sh"
ok "fp_sync installs the tools/batch59 scripts a lent job runs (leg_drift.py, reconvert_map.sh ...) and auto/autolib.py" 'grep -q "^LAPTOP_TOOLS=.*leg_drift.py" "$S" && grep -q "reconvert_map.sh" "$S" && grep -q "auto/autolib.py" "$S"'
ok "the import check knows the auto/ folder of the set" 'grep -q "\"auto\"" "$HERE/auto/fp_import_check.py"'
ok "a build that needs writes in the shared tree goes back with not-on (refuse), no try, and is entered in matfix.tsv" 'grep -A3 "MATSTANDIN-FIX-CHECK FAIL.*2>/dev/null" "$f" | grep -q "matfix.tsv" && grep -A4 "MATSTANDIN-FIX-CHECK FAIL.*2>/dev/null" "$f" | grep -q "refuse"'
exit $fail
