#!/usr/bin/env bash
# rootless_measure.sh <base dir> [interval s]    disk + memory sampler of a rootless worker (for sizing a folder cap).
#   (setsid nohup bash rootless_measure.sh <base> 15 > /dev/null 2>&1 < /dev/null &)   stop: touch <base>/MEASURE_STOP
# Appends to <base>/state/measure.tsv, MB per item: the two Saved dirs (EngSaved holds the Lightmass/Swarm cache), the
# five engine-dir copies, uehome (the editor's home: local caches, config), ddc-local, work dir, cooked-rebake (inside
# the work dir, also shown alone), recovered, mapsrc-out, files added/changed in Content since the tree copy (= what
# an overlay upper dir would hold), the whole base dir, then container memory MiB (sum and names).
set -u
RL_BASE="${1:?base dir}"; IV="${2:-15}"; . "$(dirname "$(readlink -f "$0")")/rootless_lib.sh"
O="$RL_STATE/measure.tsv"; echo $$ > "$RL_STATE/measure.pid"; rm -f "$RL_BASE/MEASURE_STOP"
mb() { du -sm "$1" 2>/dev/null | cut -f1 || echo 0; }
[ -s "$O" ] || printf 'utc\tProjSaved\tEngSaved\tInt\tBin\tProg\tDdc\tUdp\tuehome\tddc_local\twork\tcooked_rebake\trecovered\tmapsrc\tcontent_delta\tbase_total\tctr_mem_mib\tctrs\n' > "$O"
n=0; cd_=0; tot=0
while [ ! -f "$RL_BASE/MEASURE_STOP" ]; do
  if [ $((n % 8)) = 0 ]; then   # the two expensive walks every 8th sample
    cd_=$(find "$RL_BASE/Content" -type f -newer "$RL_BASE/Content/.rootless-content-complete" -printf '%s\n' 2>/dev/null | awk '{s+=$1}END{print int(s/1048576)}')
    tot=$(mb "$RL_BASE")
  fi
  c=$(rl_containers | tr '\n' ' '); m=0
  [ -n "$c" ] && m=$(docker stats --no-stream --format '{{.MemUsage}}' $c 2>/dev/null | awk '{v=$1; if(v~/GiB/){sub("GiB","",v); v*=1024} else if(v~/MiB/){sub("MiB","",v)} else v=0; s+=v}END{print int(s)}')
  printf '%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\n' "$(rl_now)" "$(mb "$RL_S/ProjSaved")" "$(mb "$RL_S/EngSaved")" "$(mb "$RL_S/Int")" "$(mb "$RL_S/Bin")" "$(mb "$RL_S/Prog")" "$(mb "$RL_S/Ddc")" "$(mb "$RL_S/Udp")" \
    "$(mb "$RL_BASE/uehome")" "$(mb "$RL_BASE/ddc-local")" "$(mb "$RL_BASE/work-mapport")" "$(mb "$RL_BASE/work-mapport/cooked-rebake")" "$(mb "$RL_BASE/recovered")" "$(mb "$RL_BASE/mapsrc-out")" "$cd_" "$tot" "${m:-0}" "${c:-}" >> "$O"
  n=$((n+1)); sleep "$IV"
done
rm -f "$RL_STATE/measure.pid"
