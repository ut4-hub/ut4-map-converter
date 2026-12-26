#!/bin/bash
# dropq.sh: after a repair, one drop run per map at its lowest author path nodes, standing and crouched (coord5)
# queue lines: <Map>|<not before, epoch>|"p1"|"p2"|"p3"   (points "x y z"); a line waits until the client check of a pak newer than that time is recorded
cd /mnt/nvme/ut4/mapport/verify59-n3/floor3; Q=dropq.list; L=dropq.log; touch $Q dropq.done
while [ ! -e dropq.STOP ]; do
  while IFS='|' read -r M T A B C; do
    [ -n "$M" ] || continue; grep -qxF "$M|$T" dropq.done && continue
    P=/mnt/nvme/ut4/mapport/recovered/$M/paks/$M-Recovered-LinuxNoEditor.pak
    [ "$(stat -c %Y $P 2>/dev/null || echo 0)" -gt "$T" ] || continue
    [ -e /mnt/nvme/ut4/mapport/work-mapport/batch59/checkq/$M ] && continue
    s=$(sha256sum < $P | cut -c1-64); grep -q "$s" /mnt/nvme/ut4/mapport/work-mapport/ready/$M.json || continue
    R=rp-$(echo $M | cut -d- -f2- | tr -cd 'A-Za-z0-9' | cut -c1-14)-$(date -u +%H%M)
    CROUCH=1 GV_MEM=20g bash tools/gv3.sh $R $M $P "warm:$A" "low1:$A" "low2:$B" "low3:$C" > run_$R.out 2>&1 < /dev/null
    { echo "== $(date -u +%FT%TZ) $M $R pak=$(md5sum < $P | cut -c1-12)"; grep -a "KillZ = " view/$R/$M/stdout.log | tail -1 | grep -o "KillZ = .*"; python3 ../voltest/volume_client.py view/$R/$M/stdout.log
      grep -E "^--| f[0-9]*(20|30) " digest_$R.txt | grep -v BugIt | cut -c1-80; } >> $L
    echo "$M|$T" >> dropq.done
  done < $Q
  # walks: a map with volrisk/specs/<Map>.json (places where players walked through a dead volume in the published pak) repeats them
  # once per new pak; release_map.py asks for the result
  V=../volrisk
  for sp in $V/specs/*.json; do
    M=$(basename $sp .json); P=/mnt/nvme/ut4/mapport/recovered/$M/paks/$M-Recovered-LinuxNoEditor.pak
    [ "$(stat -c %Y $P 2>/dev/null || echo 0)" -gt 1798228453 ] || continue
    [ -e /mnt/nvme/ut4/mapport/work-mapport/batch59/checkq/$M ] && continue
    m5=$(md5sum < $P | cut -c1-12); grep -q "^== .* $M .* pak=$m5" walkq.log 2>/dev/null && continue
    s=$(sha256sum < $P | cut -c1-64); grep -q "$s" /mnt/nvme/ut4/mapport/work-mapport/ready/$M.json || continue
    R=wk-$(echo $M | cut -d- -f2- | tr -cd 'A-Za-z0-9' | cut -c1-14)-$(date -u +%H%M)
    GV_MEM=20g bash $V/vr.sh $R $M $P $V/specs/$M.json > $V/out_$R.txt 2>&1 < /dev/null
    { echo "== $(date -u +%FT%TZ) $M $R pak=$m5"; python3 -I tools/walk_judge.py $V/specs/$M.json $V/digest_$R.txt; } >> walkq.log
    break                                    # drops go first again
  done
  sleep 20
done
