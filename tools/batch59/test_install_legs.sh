#!/usr/bin/env bash
# test_install_legs.sh: install_legs.sh on a fake host (ssh replaced by a local shim): clone-run files land in the clone and are
# logged, work-dir legs in the work dir, --status lists BEHIND / DIFFERS / MISSING.  bash tools/batch59/test_install_legs.sh
set -u
H="$(cd "$(dirname "$0")" && pwd)"; fail=0
ok() { if [ "$1" = 0 ]; then echo "ok   $2"; else echo "FAIL $2"; fail=$((fail+1)); fi; }
T=$(mktemp -d); trap 'rm -rf "$T"' EXIT
mkdir -p "$T/bin" "$T/work" "$T/hostclone"
# the ssh shim joins its arguments into ONE command line that a shell splits again, as the real ssh does (a space inside an argument splits it)
printf '#!/bin/sh\nshift\nexec sh -c "$*"\n' > "$T/bin/ssh"; chmod +x "$T/bin/ssh"
mkdir -p "$T/local"; export MAPPORT_LOCAL="$T/local"      # a local host file as the real one, with example ids
printf 'H_host_a_SSH=u@h\nH_host_a_CLONE=%s\nH_host_a_WORK=%s\nH_host_d_SSH=u@h\nH_host_d_CLONE=%s\nH_host_d_WORK=%s\nH_host_d_BUNDLE=1\n' "$T/hostclone/c" "$T/work" "$T/x/clone" "$T/x/work" > "$T/local/hosts.local.env"
printf 'a1\thost-a\tlocal\n' > "$T/local/lanes.conf"
export PATH="$T/bin:$PATH" REGRESS_INNER=1     # the gate is tested below with env -u
git init -q --bare "$T/origin.git"; git clone -q "$T/origin.git" "$T/L" 2>/dev/null; cd "$T/L"
git config user.email t@t; git config user.name t; git checkout -q -b fidelity-v4
mkdir -p gates; echo 'x=1' > leg.py; echo 'echo one' > ready_record.py; echo '#!/bin/bash' > batch59_worker.sh; echo 'echo $W/gone.py' > convert_map.sh; echo 'y=1' > gone.py; mkdir -p tools/batch59; cp "$H/script_drift.py" tools/batch59/
git add -A; git commit -q -m c1; git push -q origin fidelity-v4 2>/dev/null
echo 'x=2' > leg.py; echo 'print(2)' > ready_record.py; git commit -qam c2; git push -q origin fidelity-v4 2>/dev/null
C2=$(git rev-parse HEAD)
git clone -q "$T/origin.git" "$T/hostclone/c" 2>/dev/null; git -C "$T/hostclone/c" checkout -q fidelity-v4 2>/dev/null
git -C "$T/hostclone/c" checkout -q HEAD~1 2>/dev/null     # the host's clone checkout is old, as on the real hosts
echo 'x=1' > "$T/work/leg.py"; echo 'hand edit' > "$T/work/convert_map.sh"
export INSTALL_CLONE="$T/hostclone/c" INSTALL_DEST="$T/work" INSTALL_CLONE_DEST="$T/hostclone/c"
S=$(bash "$H/install_legs.sh" host-a --status 2>&1)
echo "$S" | grep -q 'BEHIND  leg.py'; ok $? "--status: leg.py in the work dir is BEHIND the tip"
echo "$S" | grep -q 'DIFFERS convert_map.sh'; ok $? "--status: a hand-edited convert_map.sh DIFFERS"
echo "$S" | grep -q 'MISSING gone.py'; ok $? "--status: a script the tip calls and the work dir lacks is MISSING"
echo "$S" | grep -q 'BEHIND  clone/ready_record.py'; ok $? "--status: the clone-run ready_record.py is BEHIND too"
echo "$S" | grep -q '^SCRIPT-DRIFT host-a [0-9]* files: .*convert_map.sh' && [ "$(echo "$S" | grep -c '^SCRIPT-DRIFT')" = 1 ]; ok $? "--status: ONE total line per host, naming the files"
out=$(bash "$H/install_legs.sh" host-a "$C2" ready_record.py batch59_worker.sh 2>&1); rc=$?
[ $rc = 0 ] && [ "$(cat "$T/hostclone/c/ready_record.py")" = 'print(2)' ]; ok $? "a clone-run file is installed into the CLONE ($rc)"
[ ! -f "$T/work/ready_record.py" ]; ok $? "... and not into the work dir"
grep -q 'clone:ready_record.py' "$T/work/install.log"; ok $? "... and logged as clone:ready_record.py"
out=$(bash "$H/install_legs.sh" host-a "$C2" leg.py 2>&1); [ "$(cat "$T/work/leg.py")" = 'x=2' ]; ok $? "a work-dir leg is installed into the work dir"
S=$(bash "$H/install_legs.sh" host-a --status 2>&1); echo "$S" | grep -q 'BEHIND  leg.py\|BEHIND  ready_record.py'; [ $? != 0 ]; ok $? "--status after the installs: those two are no longer listed"
unset INSTALL_CLONE_DEST; out=$(bash "$H/install_legs.sh" host-d "$C2" ready_record.py 2>&1); echo "$out" | grep -q 'REFUSED: ready_record.py runs from the clone'; ok $? "host-d without INSTALL_CLONE_DEST: a clone-run file is refused"
# the regression gate: no stamp and no run_regress.py in the commit -> refused; a stamp -> installed; an override -> installed and logged
export REGRESS_STAMPS="$T/stamps"; echo 'x=3' > "$T/L/leg.py"; git -C "$T/L" commit -qam c3; git -C "$T/L" push -q origin fidelity-v4 2>/dev/null; C3=$(git -C "$T/L" rev-parse HEAD)
out=$(env -u REGRESS_INNER bash "$H/install_legs.sh" host-a "$C3" leg.py 2>&1); rc=$?
[ $rc = 8 ] && echo "$out" | grep -q 'REFUSED: regression level A did not pass' && [ "$(cat "$T/work/leg.py")" = 'x=2' ]; ok $? "gate: a commit without a passed level A is refused, nothing installed ($rc)"
mkdir -p "$T/stamps"; date > "$T/stamps/$C3.A"
out=$(env -u REGRESS_INNER bash "$H/install_legs.sh" host-a "$C3" leg.py 2>&1); [ "$(cat "$T/work/leg.py")" = 'x=3' ]; ok $? "gate: with a stamp the install goes through"
rm -f "$T/stamps/$C3.A"; echo 'x=4' > "$T/L/leg.py"; git -C "$T/L" commit -qam c4; git -C "$T/L" push -q origin fidelity-v4 2>/dev/null; C4=$(git -C "$T/L" rev-parse HEAD)
out=$(env -u REGRESS_INNER REGRESS_OVERRIDE="test override" bash "$H/install_legs.sh" host-a "$C4" leg.py 2>&1); [ "$(cat "$T/work/leg.py")" = 'x=4' ]; ok $? "gate: REGRESS_OVERRIDE installs"
grep -q 'test override' "$T/stamps/override.log" && tail -1 "$T/work/install.log" | grep -q 'REGRESS-OVERRIDE: test override'; ok $? "gate: the override is logged (override.log and install.log)"
# the local files: copied beside the legs with their sha256 (outside the commit check); --local copies only them; a missing local file stops
want=$(shasum -a 256 "$T/local/hosts.local.env" | cut -c1-64)
echo "$out" | grep -q . ; out=$(bash "$H/install_legs.sh" host-a "$C2" leg.py 2>&1); echo "$out" | grep -q "local file hosts.local.env -> .*/work/local/hosts.local.env sha256 $want"; ok $? "an install prints the local files with their sha256"
[ "$(shasum -a 256 "$T/work/local/hosts.local.env" | cut -c1-64)" = "$want" ] && [ -f "$T/work/local/lanes.conf" ] && [ -f "$T/hostclone/c/tools/batch59/local/hosts.local.env" ]; ok $? "... and the files are in <work dir>/local and <clone>/tools/batch59/local"
rm -f "$T/work/local/lanes.conf"; out=$(bash "$H/install_legs.sh" host-a --local 2>&1); [ -f "$T/work/local/lanes.conf" ]; ok $? "--local copies only the local files"
# a host's own setting survives an install; --local refuses while the master lacks it, and copies when the master has it
echo 'H_host_a_OWN=1' >> "$T/work/local/hosts.local.env"; out=$(bash "$H/install_legs.sh" host-a "$C2" leg.py 2>&1); grep -q '^H_host_a_OWN=1$' "$T/work/local/hosts.local.env" && echo "$out" | grep -q 'hosts.local.env KEPT on the host .*the master lacks: H_host_a_OWN'; ok $? "an install keeps the host's own local file and names what the master lacks"
out=$(bash "$H/install_legs.sh" host-a --local 2>&1); rc=$?; [ $rc = 9 ] && echo "$out" | grep -q 'REFUSED: .*H_host_a_OWN' && grep -q '^H_host_a_OWN=1$' "$T/work/local/hosts.local.env"; ok $? "--local refuses to drop a setting of the host ($rc)"
cp "$T/local/hosts.local.env" "$T/master.bak"; printf 'H_host_a_OWN=1\nH_host_a_NEW=2\n' >> "$T/local/hosts.local.env"; bash "$H/install_legs.sh" host-a --local > /dev/null 2>&1 && grep -q '^H_host_a_NEW=2$' "$T/work/local/hosts.local.env"; ok $? "--local copies a master that has everything"; cp "$T/master.bak" "$T/local/hosts.local.env"; cp "$T/master.bak" "$T/work/local/hosts.local.env"; cp "$T/master.bak" "$T/hostclone/c/tools/batch59/local/hosts.local.env"
mkdir -p "$T/s" "$T/nohome"; cp "$H/install_legs.sh" "$H/../../hostenv.sh" "$T/s/"
out=$(env -u MAPPORT_LOCAL HOME="$T/nohome" bash "$T/s/install_legs.sh" host-a "$C2" leg.py 2>&1); rc=$?; [ $rc = 78 ] && echo "$out" | grep -q 'hosts.local.env is missing'; ok $? "no local file: stops with a clear message ($rc)"
out=$(bash "$H/install_legs.sh" nohost "$C2" leg.py 2>&1); echo "$out" | grep -q "unknown host id"; ok $? "an id that is not in the local file is refused"
# second copies (twins) of clone-run files: only the clone's copy is valid.  --status reports a twin that differs, the installer replaces it and keeps the old one under a name
mkdir -p "$T/chk"; echo 'stale twin' > "$T/work/ready_record.py"; echo 'stale twin' > "$T/chk/ready_record.py"; echo 'echo mine' > "$T/chk/other.sh"
S=$(INSTALL_CHECKDIRS="$T/chk" bash "$H/install_legs.sh" host-a --status 2>&1)
echo "$S" | grep -q '^TWIN    ready_record.py (work)'; ok $? "twin: --status reports the stale second copy in the work dir"
echo "$S" | grep -q '^TWIN    check1/ready_record.py'; ok $? "twin: ... and in a check folder"
echo "$S" | grep -q '^SCRIPT-DRIFT host-a [0-9]* files: .*ready_record.py (work)'; ok $? "twin: ... and the total line names it"
out=$(INSTALL_CHECKDIRS="$T/chk" bash "$H/install_legs.sh" host-a "$C4" ready_record.py 2>&1); rc=$?
[ $rc = 0 ] && cmp -s "$T/work/ready_record.py" "$T/hostclone/c/ready_record.py" && cmp -s "$T/chk/ready_record.py" "$T/hostclone/c/ready_record.py"; ok $? "twin: the installer replaces both twins by the clone's version ($rc)"
[ "$(cat "$T"/work/ready_record.py.old-* | head -1)" = 'stale twin' ] && ls "$T"/chk/ready_record.py.old-* > /dev/null 2>&1; ok $? "twin: the old copies are kept under a name (nothing deleted)"
grep -q 'twin:' "$T/work/install.log"; ok $? "twin: the replacement is logged in install.log"
S=$(INSTALL_CHECKDIRS="$T/chk" bash "$H/install_legs.sh" host-a --status 2>&1)
echo "$S" | grep -q 'TWIN'; [ $? != 0 ]; ok $? "twin: --status no longer lists a twin, and the kept .old copies are not read as scripts"
# an editor leg in gates/ may import a module that lies beside it (staged with it, or live in gates/)
mkdir -p "$T/L/gates"; printf 'import unreal\nimport gh_x as gh\n' > "$T/L/gates/ge.py"; echo 'y=1' > "$T/L/gates/gh_x.py"; git -C "$T/L" add gates; git -C "$T/L" commit -qm c5; git -C "$T/L" push -q origin fidelity-v4 2>/dev/null; C5=$(git -C "$T/L" rev-parse HEAD)
out=$(bash "$H/install_legs.sh" host-a "$C5" gates/ge.py 2>&1); [ $? = 6 ] && echo "$out" | grep -q 'imports gh_x'; ok $? "gates: a neighbour that is nowhere is still refused"
out=$(bash "$H/install_legs.sh" host-a "$C5" gates/ge.py gates/gh_x.py 2>&1) && [ -f "$T/work/gates/gh_x.py" ]; ok $? "gates: a neighbour staged with it is found"
# a clone-run file the clone lacks, and a check folder that does not exist
mv "$T/hostclone/c/batch59_worker.sh" "$T/bw.keep"; S=$(bash "$H/install_legs.sh" host-a --status 2>&1); mv "$T/bw.keep" "$T/hostclone/c/batch59_worker.sh"
echo "$S" | grep -q '^MISSING clone/batch59_worker.sh'; ok $? "missing: a clone-run file the clone lacks is reported"
S=$(INSTALL_CHECKDIRS="$T/nodir" bash "$H/install_legs.sh" host-a --status 2>&1)
echo "$S" | grep -q 'MISSING check1'; ok $? "missing: a check folder that does not exist is reported"
# the accepted list: a differing file named in drift_ok.tsv is shown as ACCEPTED and not counted
git -C "$T/L" show HEAD:tools/batch59/script_drift.py > /dev/null; mkdir -p "$T/L/tools/batch59"; printf 'leg.py\theld back on purpose\n' > "$T/L/tools/batch59/drift_ok.tsv"; echo 'x=9' > "$T/L/leg.py"; git -C "$T/L" add -A; git -C "$T/L" commit -qm c5; git -C "$T/L" push -q origin fidelity-v4 2>/dev/null
echo 'x=1' > "$T/work/leg.py"
S=$(bash "$H/install_legs.sh" host-a --status 2>&1); echo "$S" | grep -q '^ACCEPTED leg.py (held back on purpose)' && ! echo "$S" | grep '^SCRIPT-DRIFT' | grep -q 'leg.py'; ok $? "accepted: a file in drift_ok.tsv is listed as ACCEPTED and not counted"
# a commit with folders (runtime.sh names them): a file is named by its bare name or its path, lands FLAT in the work dir, --status finds the flat copy in line with the head
mkdir -p "$T/L/conv" "$T/L/batch"; printf 'FOLDERS="conv batch"\n' > "$T/L/runtime.sh"; echo 'f=1' > "$T/L/conv/fl.py"; echo 'echo rr' > "$T/L/batch/stage_handoff.sh"; echo 'y=1' > "$T/L/conv/gone.py"
git -C "$T/L" add -A; git -C "$T/L" commit -qm cfold; git -C "$T/L" push -q origin fidelity-v4 2>/dev/null; CF=$(git -C "$T/L" rev-parse HEAD)
out=$(bash "$H/install_legs.sh" host-a "$CF" fl.py 2>&1); rc=$?; [ $rc = 0 ] && [ "$(cat "$T/work/fl.py")" = 'f=1' ] && [ ! -e "$T/work/conv" ]; ok $? "folders: a bare name is found in its folder and installed flat ($rc)"
echo 'f=2' > "$T/L/conv/fl.py"; git -C "$T/L" commit -qam cfold2; git -C "$T/L" push -q origin fidelity-v4 2>/dev/null; CF2=$(git -C "$T/L" rev-parse HEAD)
out=$(bash "$H/install_legs.sh" host-a "$CF2" conv/fl.py 2>&1); rc=$?; [ $rc = 0 ] && [ "$(cat "$T/work/fl.py")" = 'f=2' ]; ok $? "folders: the repository path works too ($rc)"
out=$(bash "$H/install_legs.sh" host-a "$CF2" nosuch.py 2>&1); echo "$out" | grep -q 'REFUSED: nosuch.py not in'; ok $? "folders: a name that is in no folder is refused"
out=$(bash "$H/install_legs.sh" host-a "$CF2" stage_handoff.sh 2>&1); rc=$?; [ $rc = 0 ] && grep -q 'clone:' "$T/work/install.log" && [ -f "$T/hostclone/c/stage_handoff.sh" ] && [ ! -e "$T/hostclone/c/batch" ]; ok $? "folders: a clone-run file in a folder lands flat in the clone ($rc)"
S=$(bash "$H/install_legs.sh" host-a --status 2>&1); echo "$S" | grep -q '^SCRIPT-DRIFT host-a'; ok $? "folders: --status reads the head"
echo "$S" | grep -q ' fl.py\|clone/stage_handoff.sh'; [ $? != 0 ]; ok $? "folders: the installed flat copies are in line with the head"
echo "$S" | grep -q 'MISSING gone.py'; [ $? != 0 ] || true
echo 'f=1' > "$T/work/fl.py"; S=$(bash "$H/install_legs.sh" host-a --status 2>&1); echo "$S" | grep -q 'BEHIND  fl.py'; ok $? "folders: an older flat copy is BEHIND the file in the folder"
[ -d /proc/self ] || { echo "SKIP the lane restart tests (no /proc on this host)"; echo "$fail failed"; exit $((fail>0)); }
# a phase 3 lane that ends itself because the install replaced a file must run again after the install (the install waits INSTALL_LANE_WAIT_S, then starts it from the start line it saved)
mkdir -p "$T/lanedir"; printf '#!/bin/bash\no=$(cat %s/work/leg.py); while [ "$(cat %s/work/leg.py)" = "$o" ] && [ ! -f %s/lane.done ]; do sleep 1; done\n' "$T" "$T" "$T" > "$T/lanedir/p3lane.sh"
echo 'x=1' > "$T/work/leg.py"; ( cd "$T/lanedir" && LANE_TESTVAR=kept bash "$T/lanedir/p3lane.sh" host-a 3 start </dev/null >/dev/null 2>&1 & ); sleep 1
lane_n() { ps -u "$(id -u)" -o args= | grep -c "[b]ash $T/lanedir/p3lane.sh host-a 3 start"; }
[ "$(lane_n)" = 1 ]; ok $? "test lane runs before the install"
git -C "$T/L" checkout -q fidelity-v4; echo 'x=11' > "$T/L/leg.py"; git -C "$T/L" commit -qam c6; git -C "$T/L" push -q origin fidelity-v4 2>/dev/null; C6=$(git -C "$T/L" rev-parse HEAD)
out=$(INSTALL_ACK="$(git -C "$T/L" log --format=%h -8 | tr "\n" " ")" INSTALL_LANE_WAIT_S=3 bash "$H/install_legs.sh" host-a "$C6" leg.py 2>&1); rc=$?
[ $rc = 0 ] && echo "$out" | grep -q 'lane p3 .*started by the install' && [ "$(lane_n)" = 1 ] && grep -q 'LANE_TESTVAR=kept' "$T/work/batch59/auto-lanes/restart-p3.sh"; ok $? "a lane that ended with the install runs again, with its environment ($rc: $(echo "$out" | grep lane | tr '\n' ' '))"
touch "$T/lane.done"; sleep 3
[ "$(lane_n)" = 0 ]; ok $? "the test lane ended (done file)"
rm -f "$T/lane.done"; ( cd "$T/lanedir" && bash "$T/lanedir/p3lane.sh" host-a 3 start </dev/null >/dev/null 2>&1 & ); sleep 1; mkdir -p "$T/work/batch59/auto-lanes"; touch "$T/work/batch59/auto-lanes/p3.stop"
echo 'x=12' > "$T/L/leg.py"; git -C "$T/L" commit -qam c7; git -C "$T/L" push -q origin fidelity-v4 2>/dev/null; C7=$(git -C "$T/L" rev-parse HEAD)
out=$(INSTALL_ACK="$(git -C "$T/L" log --format=%h -8 | tr "\n" " ")" INSTALL_LANE_WAIT_S=3 bash "$H/install_legs.sh" host-a "$C7" leg.py 2>&1); rc=$?
sleep 3; [ $rc = 0 ] && echo "$out" | grep -q 'stopped on purpose' && [ "$(lane_n)" = 0 ]; ok $? "a lane with its stop file is not started ($rc)"
# a lane with a job child (same command line, other pid) is ONE lane: the install reports it once
rm -f "$T/lane.done" "$T/work/batch59/auto-lanes/p3.stop"; printf '#!/bin/bash\n[ "${4:-}" = start ] && { bash "$0" host-a 3 run & }\no=$(cat %s/work/leg.py); while [ "$(cat %s/work/leg.py)" = "$o" ] && [ ! -f %s/lane.done ]; do sleep 1; done\n' "$T" "$T" "$T" > "$T/lanedir/p3lane.sh"
sed -i 's/\${4:-}/${3:-}/' "$T/lanedir/p3lane.sh" 2>/dev/null; ( cd "$T/lanedir" && bash "$T/lanedir/p3lane.sh" host-a 3 start </dev/null >/dev/null 2>&1 & ); sleep 2
echo 'x=13' > "$T/L/leg.py"; git -C "$T/L" commit -qam c8; git -C "$T/L" push -q origin fidelity-v4 2>/dev/null; C8=$(git -C "$T/L" rev-parse HEAD)
out=$(INSTALL_ACK="$(git -C "$T/L" log --format=%h -9 | tr "\n" " ")" INSTALL_LANE_WAIT_S=3 bash "$H/install_legs.sh" host-a "$C8" leg.py 2>&1); rc=$?
[ "$(echo "$out" | grep -c 'runs again')" = 1 ] && [ "$(echo "$out" | grep -c 'did not come back')" = 1 ]; ok $? "a lane with a job child is reported once ($rc: $(echo "$out" | grep '^lane' | tr '\n' ' '))"
touch "$T/lane.done"; sleep 3
echo "$fail failed"; exit $((fail>0))
