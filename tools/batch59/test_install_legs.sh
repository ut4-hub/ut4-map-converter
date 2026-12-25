#!/usr/bin/env bash
# test_install_legs.sh: install_legs.sh on a fake host (ssh replaced by a local shim): clone-run files land in the clone and are
# logged, work-dir legs in the work dir, --status lists BEHIND / DIFFERS / MISSING.  bash tools/batch59/test_install_legs.sh
set -u
H="$(cd "$(dirname "$0")" && pwd)"; fail=0
ok() { if [ "$1" = 0 ]; then echo "ok   $2"; else echo "FAIL $2"; fail=$((fail+1)); fi; }
T=$(mktemp -d); trap 'rm -rf "$T"' EXIT
mkdir -p "$T/bin" "$T/work" "$T/hostclone"
printf '#!/bin/sh\nshift\nexec "$@"\n' > "$T/bin/ssh"; chmod +x "$T/bin/ssh"
export PATH="$T/bin:$PATH"
git init -q --bare "$T/origin.git"; git clone -q "$T/origin.git" "$T/L" 2>/dev/null; cd "$T/L"
git config user.email t@t; git config user.name t; git checkout -q -b fidelity-v4
mkdir -p gates; echo 'x=1' > leg.py; echo 'echo one' > ready_record.py; echo '#!/bin/bash' > batch59_worker.sh; echo 'echo $W/gone.py' > convert_map.sh; echo 'y=1' > gone.py
git add -A; git commit -q -m c1; git push -q origin fidelity-v4 2>/dev/null
echo 'x=2' > leg.py; echo 'print(2)' > ready_record.py; git commit -qam c2; git push -q origin fidelity-v4 2>/dev/null
C2=$(git rev-parse HEAD)
git clone -q "$T/origin.git" "$T/hostclone/c" 2>/dev/null; git -C "$T/hostclone/c" checkout -q fidelity-v4 2>/dev/null
git -C "$T/hostclone/c" checkout -q HEAD~1 2>/dev/null     # the host's clone checkout is old, as on the real hosts
echo 'x=1' > "$T/work/leg.py"; echo 'hand edit' > "$T/work/convert_map.sh"
export INSTALL_CLONE="$T/hostclone/c" INSTALL_DEST="$T/work" INSTALL_CLONE_DEST="$T/hostclone/c"
S=$(bash "$H/install_legs.sh" node3 --status 2>&1)
echo "$S" | grep -q 'BEHIND  leg.py'; ok $? "--status: leg.py in the work dir is BEHIND the tip"
echo "$S" | grep -q 'DIFFERS convert_map.sh'; ok $? "--status: a hand-edited convert_map.sh DIFFERS"
echo "$S" | grep -q 'MISSING gone.py'; ok $? "--status: a script the tip calls and the work dir lacks is MISSING"
echo "$S" | grep -q 'BEHIND  ready_record.py'; ok $? "--status: the clone-run ready_record.py is BEHIND too"
out=$(bash "$H/install_legs.sh" node3 "$C2" ready_record.py batch59_worker.sh 2>&1); rc=$?
[ $rc = 0 ] && [ "$(cat "$T/hostclone/c/ready_record.py")" = 'print(2)' ]; ok $? "a clone-run file is installed into the CLONE ($rc)"
[ ! -f "$T/work/ready_record.py" ]; ok $? "... and not into the work dir"
grep -q 'clone:ready_record.py' "$T/work/install.log"; ok $? "... and logged as clone:ready_record.py"
out=$(bash "$H/install_legs.sh" node3 "$C2" leg.py 2>&1); [ "$(cat "$T/work/leg.py")" = 'x=2' ]; ok $? "a work-dir leg is installed into the work dir"
S=$(bash "$H/install_legs.sh" node3 --status 2>&1); echo "$S" | grep -q 'BEHIND  leg.py\|BEHIND  ready_record.py'; [ $? != 0 ]; ok $? "--status after the installs: those two are no longer listed"
unset INSTALL_CLONE_DEST; out=$(bash "$H/install_legs.sh" nixtop "$C2" ready_record.py 2>&1); echo "$out" | grep -q 'REFUSED: ready_record.py runs from the clone'; ok $? "nixtop without INSTALL_CLONE_DEST: a clone-run file is refused"
echo "$fail failed"; exit $((fail>0))
