#!/bin/bash
. "${UT_PUBLISH_ENV:-$HOME/ut4-publish/hosts.env}" || { echo "no hosts.env (see tools/publish/hosts.env.example)"; exit 1; }
# cc_admit.sh <Map> <sha12>: on the queue host; pak = current; checks the player collision of exactly this pak on the hand-off host (complete + NAV ok), then row in collision_ok.tsv,
# takes ONLY a "WAIT build cache" hold away (copy kept) and queues look, drop, walk.  Never touches another hold.
M=$1; S=$2; N3=$UT_QUEUE_SSH; N2=$UT_HANDOFF_SSH; W=/mnt/nvme/ut4/mapport/work-mapport
P=/mnt/nvme/ut4/mapport/recovered/$M/paks/$M-Recovered-LinuxNoEditor.pak
F=$(ssh -n $N3 "sha256sum '$P'" | cut -c1-64); [ "${F:0:12}" = "$S" ] || { echo "REFUSED: the queue host has ${F:0:12}"; exit 1; }
T=/mnt/nvme/ut4/ccadmit; ssh -n $N2 "mkdir -p $T/w"; scp -q -3 "$N3:$P" "$N2:$T/$M.pak" || exit 1
O=$(ssh -n $N2 "cd /tmp/ccc && CCC_TMP=$T/w timeout 50 python3 cc_check.py --map '$M' --pak '$T/$M.pak' --guard -v 2>&1; echo rc=\$?; rm -f '$T/$M.pak'"); echo "$O" | head -8 | cut -c1-200
echo "$O" | grep -q "^rc=0" && echo "$O" | grep -q "$S PLAYER-COLLISION complete" && echo "$O" | grep -q "NAV: all" || { echo "NOT ADMITTED"; exit 1; }
n=$(echo "$O" | grep -oE "complete, [0-9]+" | grep -oE "[0-9]+")
ssh -n $N3 "cd $W; grep -qP '^\Q$M\E\t$F' batch59/collision_ok.tsv || printf '%s\t%s\tcomplete\t%s\t%s\t\tnav-ok\n' '$M' $F $n \$(date -u +%F) >> batch59/collision_ok.tsv
h=batch59/claims/$M/hold; if head -c 16 \$h 2>/dev/null | grep -q '^WAIT build cache'; then mv \$h \$h.done-$S; echo 'hold WAIT build cache taken away'; else echo \"other hold stays: \$(head -c 160 \$h 2>/dev/null)\"; fi
python3 auto/bq.py --state \$PWD/batch59/auto p3-add look,drop,walk '$M' --note 'recook with private collision records $S'"
