#!/bin/bash
. "${UT_PUBLISH_ENV:-$HOME/ut4-publish/hosts.env}" || { echo "no hosts.env (see tools/publish/hosts.env.example)"; exit 1; }
# cc_look.sh <Map> ... : read only; player collision and nav part of the current pak on the queue host, checked on the hand-off host. Changes nothing.
N3=$UT_QUEUE_SSH; N2=$UT_HANDOFF_SSH; T=/mnt/nvme/ut4/ccadmit/look; ssh -n $N2 "mkdir -p $T/w"
for M in "$@"; do P=/mnt/nvme/ut4/mapport/recovered/$M/paks/$M-Recovered-LinuxNoEditor.pak
scp -q -3 "$N3:$P" "$N2:$T/$M.pak" && ssh -n $N2 "cd /tmp/ccc && CCC_TMP=$T/w timeout 90 python3 cc_check.py --map '$M' --pak '$T/$M.pak' --guard -v 2>&1 | grep -v ' ok  *ok ' | head -7 | cut -c1-230; rm -f '$T/$M.pak'"; done
