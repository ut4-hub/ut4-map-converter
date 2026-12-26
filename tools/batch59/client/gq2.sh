#!/bin/bash
# gq2.sh: scoring3's client queue on host-a's GPU - ONE client at a time.  Lines of gq.txt are shell commands run from the
# scoring3 dir (a line is removed when it starts); "gate <tag> <Map> <pak|-|recovered>" is the short form of a gate run.
# Stop: touch GQ_STOP.  Log gq.log.
_HD="$(cd "$(dirname "${BASH_SOURCE[0]:-$0}")" && pwd)"; for _p in "$_HD" "$_HD/.." "$_HD/../.." "$_HD/../../.."; do [ -f "$_p/hostenv.sh" ] && { . "$_p/hostenv.sh"; break; }; done; type hostenv_need >/dev/null 2>&1 || { echo "$0: hostenv.sh not found next to the scripts" >&2; exit 78; }
hostenv_need SSH_BATCH
S=/mnt/nvme/ut4/mapport/verify59/scoring3; cd $S; mkdir -p paks
gate() { local T=$1 M=$2 P=$3
  if [ "$P" = recovered ]; then local d=$S/paks/$M-tmp; mkdir -p $d      # the batch host's pak = what the checker fetches
    scp -q "$SSH_BATCH:/mnt/nvme/ut4/mapport/recovered/$M/paks/$M*-LinuxNoEditor.pak" $d/ < /dev/null
    P=$(ls $d/*.pak | head -1); local h=$(md5sum $P | cut -c1-12); mkdir -p $S/paks/$M-$h; mv $P $S/paks/$M-$h/; rmdir $d; P=$S/paks/$M-$h/$(basename $P); fi
  bash gate/g.sh $T $M $P; echo "$(date -u +%FT%TZ) RESULT $T pak=$(basename $(dirname $P)) $(head -1 score/out_$T.txt | cut -c1-420)" >> gq.log; }
while [ ! -f $S/GQ_STOP ]; do
  c=$(head -1 gq.txt 2>/dev/null); [ -z "$c" ] && { sleep 15; continue; }
  sed -i 1d gq.txt; echo "$(date -u +%FT%TZ) START $c" >> gq.log
  eval "$c"; echo "$(date -u +%FT%TZ) END $c" >> gq.log
done
