#!/usr/bin/env bash
# test_script_drift.sh: script_drift.py on a throw-away repository: the total line (also at 0), a work-dir leg that is BEHIND, a twin of a clone-run file, a clone-run
# file that is missing, a check folder, the accepted list, a name with .old-* (never read), an unreadable head (NA), --short, and that nothing is written.
# bash tools/batch59/test_script_drift.sh
set -u
H="$(cd "$(dirname "$0")" && pwd)"; fail=0
ok() { if [ "$1" = 0 ]; then echo "ok   $2"; else echo "FAIL $2"; fail=$((fail+1)); fi; }
T=$(mktemp -d); trap 'rm -rf "$T"' EXIT
export GIT_CONFIG_GLOBAL=/dev/null
git init -q "$T/R"; cd "$T/R"; git config user.email t@t; git config user.name t
mkdir -p tools/batch59 gates; echo 'a=1' > leg.py; echo 'r1' > ready_record.py; echo 'm1' > mapsrc.py; echo 'g=1' > gates/g.py; echo 'h=1' > tools/batch59/reconvert_map.sh
git add -A; git commit -qm c1; git update-ref refs/remotes/origin/fidelity-v4 HEAD
echo 'a=2' > leg.py; echo 'r2' > ready_record.py; echo 'h=2' > tools/batch59/reconvert_map.sh; printf 'leg2.py\tkept back\n' > tools/batch59/drift_ok.tsv; echo 'b=2' > leg2.py
git add -A; git commit -qm c2; git update-ref refs/remotes/origin/fidelity-v4 HEAD
W="$T/work"; CL="$T/clonerun"; CK="$T/chk"; mkdir -p "$W/gates" "$CL" "$CK"
run() { python3 "$H/script_drift.py" --clone "$T/R" --work "$W" --clone-run "$CL" --host hx "$@" 2>&1; }
git show HEAD:leg.py > "$W/leg.py"; git show HEAD:tools/batch59/reconvert_map.sh > "$W/reconvert_map.sh"; git show HEAD:gates/g.py > "$W/gates/g.py"; git show HEAD:ready_record.py > "$CL/ready_record.py"; git show HEAD:mapsrc.py > "$CL/mapsrc.py"
S=$(run); echo "$S" | tail -1 | grep -q '^SCRIPT-DRIFT hx 0 files (head [0-9a-f]\{8\})$'; ok $? "everything current: the total line says 0 files"
echo 'a=1' > "$W/leg.py"; S=$(run); echo "$S" | grep -q '^BEHIND  leg.py  live = [0-9a-f]\{8\}, the head is 1 commit(s) newer' && echo "$S" | tail -1 | grep -q '^SCRIPT-DRIFT hx 1 files: leg.py '; ok $? "a leg of the work folder older than the head is BEHIND"
git show HEAD:leg.py > "$W/leg.py"
echo 'hand' > "$W/reconvert_map.sh"; S=$(run); echo "$S" | grep -q '^DIFFERS reconvert_map.sh'; ok $? "a tools/batch59 script differs (was invisible before)"
git show HEAD:tools/batch59/reconvert_map.sh > "$W/reconvert_map.sh"
echo 'old' > "$W/ready_record.py"; S=$(run); echo "$S" | grep -q '^TWIN    ready_record.py (work)' && echo "$S" | tail -1 | grep -q 'ready_record.py (work)'; ok $? "a second copy of a clone-run file in the work folder is a TWIN"
rm "$W/ready_record.py"
cp "$CL/ready_record.py" "$W/ready_record.py"; S=$(run); echo "$S" | tail -1 | grep -q ' 0 files'; ok $? "a twin equal to the head is fine"
rm "$W/ready_record.py"
echo 'old' > "$CK/mapsrc.py"; S=$(run --check-dir "$CK"); echo "$S" | grep -q '^TWIN    check1/mapsrc.py'; ok $? "a twin in a check folder is reported"
rm -f "$CK/mapsrc.py"
rm "$CL/mapsrc.py"; S=$(run); echo "$S" | grep -q '^MISSING clone/mapsrc.py'; ok $? "a clone-run file missing from the clone-run folder is MISSING"
git show HEAD:mapsrc.py > "$CL/mapsrc.py"
echo 'old' > "$W/leg2.py"; S=$(run); echo "$S" | grep -q '^ACCEPTED leg2.py (kept back)' && echo "$S" | tail -1 | grep -q ' 0 files'; ok $? "a file of drift_ok.tsv is ACCEPTED and not counted"
rm "$W/leg2.py"
echo junk > "$W/leg.py.old-20261224"; echo junk > "$W/other.new"; S=$(run); echo "$S" | tail -1 | grep -q ' 0 files'; ok $? "a kept old copy (name.old-*) and a .new file are not read as scripts"
echo 'a=1' > "$W/leg.py"; S=$(run --short); [ "$(echo "$S" | wc -l)" -eq 1 ] && echo "$S" | grep -q '^SCRIPT-DRIFT hx 1 files: leg.py'; ok $? "--short prints the one line"
git show HEAD:leg.py > "$W/leg.py"
for i in $(seq 1 40); do echo "x$i=0" > "$T/R/long_script_name_number_$i.py"; done; git add -A; git commit -qm c3; git update-ref refs/remotes/origin/fidelity-v4 HEAD
for i in $(seq 1 40); do echo "x$i=1" > "$W/long_script_name_number_$i.py"; done
S=$(run --short); [ "$(echo "$S" | tail -1 | wc -c)" -le 302 ] && echo "$S" | tail -1 | grep -q '^SCRIPT-DRIFT hx 40 files: .*\.\.\. (head'; ok $? "--short is cut to 300 characters for the event log, the count stays"
S=$(run --ref origin/nonexistent); echo "$S" | grep -q '^SCRIPT-DRIFT hx NA'; ok $? "an unreadable head gives an NA line, not a 0"
rm -f "$W"/long_script_name_number_*.py "$W/leg.py.old-20261224" "$W/other.new"
# req_sums.py check --optional / --required: a host that never gets a part of the release (the lent laptop: no tools/batch59/auto except autolib.py)
RS="$H/auto/req_sums.py"; mkdir -p "$T/ow" "$T/oc"; echo 'a=1' > "$T/ow/leg.py"; mkdir -p "$T/ow/auto"; echo 'l=1' > "$T/ow/auto/autolib.py"
sh1() { shasum -a 256 "$1" 2>/dev/null | cut -c1-64 || sha256sum "$1" | cut -c1-64; }
{ printf 'c1\tleg.py\t%s\n' "$(sh1 "$T/ow/leg.py")"; printf 'c1\ttools/batch59/auto/autolib.py\t%s\n' "$(sh1 "$T/ow/auto/autolib.py")"; printf 'c1\ttools/batch59/auto/bq.py\t%s\n' "$(printf x | shasum -a 256 | cut -c1-64)"; printf 'c1\ttools/batch59/leg_drift.py\t%s\n' "$(printf y | shasum -a 256 | cut -c1-64)"; } > "$T/o.sums"
O=$(python3 "$RS" check --sums "$T/o.sums" --work "$T/ow" --clone-run "$T/oc" --host hx); echo "$O" | grep -q ' 2 files: .*auto/bq.py (missing).*leg_drift.py (missing)'; ok $? "check: without --optional the files this host never gets count as missing"
O=$(python3 "$RS" check --sums "$T/o.sums" --work "$T/ow" --clone-run "$T/oc" --host hx --optional tools/batch59/); rc=$?; [ $rc = 0 ] && echo "$O" | grep -q ' 0 files'; ok $? "check: --optional tools/batch59/ ignores the missing ones (rc $rc)"
O=$(python3 "$RS" check --sums "$T/o.sums" --work "$T/ow" --clone-run "$T/oc" --host hx --optional tools/batch59/ --required tools/batch59/leg_drift.py); rc=$?; [ $rc = 1 ] && echo "$O" | grep -q ' 1 files: tools/batch59/leg_drift.py (missing)'; ok $? "check: --required takes one path back out (rc $rc)"
echo 'l=2' > "$T/ow/auto/autolib.py"; O=$(python3 "$RS" check --sums "$T/o.sums" --work "$T/ow" --clone-run "$T/oc" --host hx --optional tools/batch59/); rc=$?; [ $rc = 1 ] && echo "$O" | grep -q 'autolib.py'; ok $? "check: an optional file that IS present and differs still counts (rc $rc)"
echo "$fail failed"; exit $((fail>0))
