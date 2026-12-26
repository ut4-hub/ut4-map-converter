#!/bin/bash
# g.sh <tag> <Map> <pak|-> : one gate run from scoring3/gate with a 5 s memory trace of its container (scoring3 agent)
S=/mnt/nvme/ut4/mapport/verify59/scoring3; T=$1; M=$2; P=$3; mkdir -p $S/score
( while sleep 5; do c=$(docker ps --format '{{.Names}}' | grep "^ut4view-score-$M-" | head -1); [ -n "$c" ] && echo "$(date -u +%T) $(docker stats --no-stream --format '{{.MemUsage}}' $c 2>/dev/null) others=$(docker ps --format '{{.Names}}' | grep -E '^ut4(view|ct)-' | grep -v "^$c\$" | tr '\n' ' ')"; done ) > $S/score/mem_$T.log 2>&1 & MP=$!
SCORE_GATE_WAIT_S=${SCORE_GATE_WAIT_S:-1800} SCORE_DOCKER_ARGS="--memory 12g --memory-swap 12g --cpu-shares 256" bash $S/gate/batch59_score_check.sh $M $P /mnt/nvme/ut4/checker-client/Linux $S/score > $S/score/out_$T.txt 2>&1
echo "rc=$? $(date -u +%FT%TZ)" >> $S/score/out_$T.txt; kill $MP
