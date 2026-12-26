#!/usr/bin/env bash
# test_remote_loss.sh: the loss guard in remote_push (batch59_remote_lib.sh): the pak lying on the batch host against the new one before the new one is copied over it.  rsh/rcopy are stand-ins,
# the comparison is a stand-in (LOSS_CHECK); no ssh, no engine.
H="$(cd "$(dirname "$0")" && pwd)"; T=$(mktemp -d); trap 'rm -rf "$T"' EXIT; n=0; bad=0
ok() { n=$((n+1)); if [ "$1" = 0 ]; then echo "ok $n - $2"; else bad=$((bad+1)); echo "NOT OK $n - $2"; fi; }
export BH=u@h BD=/bd MAPPORT_WORK="$T/w" MAPPORT_RECOVERED="$T/rec"; mkdir -p "$T/w" "$T/rec/M/paks" "$T/remote"
. "$H/batch59_remote_lib.sh"
HAVEOLD=1; LOG="$T/calls"
rsh() { case "$1" in "[ -s '/bd/recovered/M/paks/"*) [ "$HAVEOLD" = 1 ];; *) :;; esac; }
rcopy() { echo "rcopy $*" >> "$LOG"; case "$*" in *old.pak*) [ "$HAVEOLD" = 1 ] && printf 'old\n' > "${@: -1}";; esac; return 0; }
printf 'new\n' > "$T/rec/M/paks/M-Recovered-LinuxNoEditor.pak"
loss() { printf '#!/bin/bash\necho "stand-in"; %s\n' "$1" > "$T/loss.sh"; }
run() { : > "$LOG"; LOSS_CHECK="bash $T/loss.sh" remote_push M > "$T/out" 2>&1; r=$?; }
HAVEOLD=0; loss 'exit 0'; run; [ "$r" = 0 ] && grep -q "LOSS-GUARD NOT-RUN no old pak here" "$T/out" && [ -z "$REMOTE_LOSS_FAIL" ] && ! grep -q -- "--exclude=paks" "$LOG"; ok $? "no old pak on the batch host: the NOT-RUN line, the new pak is copied"
HAVEOLD=1; loss 'exit 0'; run; [ "$r" = 0 ] && grep -q "LOSS-GUARD PASS" "$T/out" && ! grep -q -- "--exclude=paks" "$LOG"; ok $? "nothing lost: PASS line, the new pak is copied"
loss 'echo "  LOSS actor X gone"; exit 1'; run; [ "$r" = 0 ] && grep -q "LOSS-GUARD FAIL" "$T/out" && echo "$REMOTE_LOSS_FAIL" | grep -q "LOSS actor X gone" && grep -q -- "--exclude=paks/\*.pak" "$LOG"; ok $? "a loss: FAIL line in REMOTE_LOSS_FAIL, the pak is excluded from the copy (the old pak stays)"
loss 'echo "  LOSS actor X gone"; exit 1'; REMOTE_LOSS_REPORT_ONLY=1 run; [ -z "$REMOTE_LOSS_FAIL" ] && grep -q "LOSS-GUARD REPORT" "$T/out" && ! grep -q -- "--exclude=paks" "$LOG"; ok $? "a full build: the loss is reported, not holding"
echo "$n tests, $bad failed"; [ $bad = 0 ]
