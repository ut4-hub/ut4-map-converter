#!/usr/bin/env bash
# rerunq.sh: the single rerun slot of picknode-02 (installed as /mnt/nvme/ut4/mapport-w/rerunq.sh; node3's is
# work-mapport/takeover/rerunq.sh).  Runs the lines of work-mapport/rerun.queue one at a time, in order (append one
# shell command per line; a line is removed when it starts; the command runs in the base dir).  For reruns of maps
# built on this host:   bash ut4-map-converter/tools/batch59/finish_map_remote.sh <Map> prep,bake,closure,cook,pak
# Log work-mapport/rerunq.log (START / END rc=), pid in work-mapport/rerunq.pid, stop: touch work-mapport/RERUNQ_STOP
# (the running job finishes).  Before each job the mount preflight runs; while it fails the job stays queued.
D="${MAPPORT_DATA:-/mnt/nvme/ut4/mapport-w}"; cd "$D" || exit 1
Q=work-mapport/rerun.queue; L=work-mapport/rerunq.log; touch $Q; echo $$ > work-mapport/rerunq.pid
while [ ! -f work-mapport/RERUNQ_STOP ]; do
  c=$(head -n 1 $Q)
  if [ -z "$c" ]; then [ -s $Q ] && sed -i 1d $Q; sleep 30; continue; fi
  if [ -x ./mapport_mounts.sh ] && ! ( . ./mapport_host.env; ./mapport_mounts.sh ) >> $L 2>&1; then
    echo "$(date -u +%FT%TZ) PREFLIGHT FAILED: job stays queued, retry in 120 s: $c" >> $L; sleep 120; continue; fi
  sed -i 1d $Q; echo "$(date -u +%FT%TZ) START $c" >> $L
  bash -c "$c" >> $L 2>&1 < /dev/null; echo "$(date -u +%FT%TZ) END rc=$? $c" >> $L
done
echo "$(date -u +%FT%TZ) RERUNQ_STOP seen" >> $L
