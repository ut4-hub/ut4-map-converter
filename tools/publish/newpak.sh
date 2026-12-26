#!/bin/bash
. "${UT_PUBLISH_ENV:-$HOME/ut4-publish/hosts.env}" || { echo "no hosts.env (see tools/publish/hosts.env.example)"; exit 1; }
# newpak.sh <Map> <sha12>: after a DONE: gate lines, collision admission, checks to the front
M=$1; S=$2
ssh -n $UT_QUEUE_SSH "cd /mnt/nvme/ut4/mapport/work-mapport; echo HOLD: \$(head -c 160 batch59/claims/$M/hold); cat batch59/claims/$M/require 2>/dev/null; f=\$(ls batch59/logs/$M.log 2>/dev/null); grep -ahE '^ *(GATES-FINAL|FLOORNODE-CHECK|FLOOR-CHECK|VOLUME-BODIES|BP-ACTOR-CHECK|SKIPPED|STEP-NOT-RUN|DOORS-CHECK|LIFTS?-CHECK|NAV-BOUNDS|LOSS)' \$f | tail -n 10 | cut -c1-260; grep -ahE '\[(FAIL|COULD-NOT) *' \$f | tail -n 5 | cut -c1-260; ls -d /mnt/ut4-ddc/handoff/$M"
bash $(dirname $0)/cc_admit.sh $M $S 2>&1 | grep -v '^   ok' | cut -c1-200
ssh -n $UT_QUEUE_SSH "cd /mnt/nvme/ut4/mapport/work-mapport; python3 auto/bq.py --state \$PWD/batch59/auto p3-first --add $M | tail -n 1"
