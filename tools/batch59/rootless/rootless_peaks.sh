#!/usr/bin/env bash
# rootless_peaks.sh <base dir> [interval s]      per-leg memory peaks of a rootless worker's containers (read-only sampler).
#   (setsid nohup bash rootless_peaks.sh <base> 5 > /dev/null 2>&1 < /dev/null &)    stop: touch <base>/PEAKS_STOP
# Every interval, one line per running container of this worker into <base>/state/peaks.tsv:
#   utc, container, current MiB, peak MiB (the kernel's own high-water mark of the container's cgroup, memory.peak; "-"
#   when not readable, then use the maximum of the current column), newest leg log in the work dir (= the leg that runs),
#   host memavail MiB, swap used MiB, hottest CPU sensor C, GPU memory MiB (amdgpu vram+gtt; "-" without such files),
#   work MiB (= current minus inactive page cache, the number `docker stats` shows) and anon MiB (memory.stat).
#   NOTE: current and the kernel peak INCLUDE page cache; a cook that reads and writes GBs of files reaches the cap
#   with cache alone (reclaimable, no OOM).  Size a host by the work / anon columns, not by peak_mib.
# rootless_peaks.sh <base dir> --summary [<Map>]: per (container, leg log): samples, first and last utc, seconds,
#   peak MiB (with cache), min memavail, max swap, max temp, max GPU memory, max work MiB, max anon MiB.  It touches nothing but its own two files.
set -u
RL_BASE="${1:?base dir}"; . "$(dirname "$(readlink -f "$0")")/rootless_lib.sh"
O="$RL_STATE/peaks.tsv"; W="$RL_BASE/work-mapport"
if [ "${2:-}" = "--summary" ]; then
  awk -F'\t' -v m="${3:-}" 'NR>1 && (m=="" || index($5,m"_")==1 || index($5,m".")==1 || index($5,m"-")==1) {
      k=$2"\t"$5; if(!(k in n)){ord[++c]=k; f[k]=$1; mina[k]=$6}
      n[k]++; l[k]=$1; p=($4=="-"?$3:$4); if($3>p)p=$3; if(p>pk[k])pk[k]=p; if($6<mina[k])mina[k]=$6; if($7>sw[k])sw[k]=$7; if($8>t[k])t[k]=$8; if($9!="-"&&$9>g[k])g[k]=$9; if($10+0>wk[k])wk[k]=$10+0; if($11+0>an[k])an[k]=$11+0 }
    function ep(s){gsub(/[-:TZ]/," ",s); return mktime(s)}
    END{print "container\tleg log\tsamples\tfirst\tlast\tseconds\tpeak_mib\tmin_memavail\tmax_swap\tmax_temp\tmax_gpumem\tmax_work_mib\tmax_anon_mib"
        for(i=1;i<=c;i++){k=ord[i]; printf "%s\t%d\t%s\t%s\t%d\t%d\t%d\t%d\t%d\t%d\t%d\t%d\n",k,n[k],f[k],l[k],ep(l[k])-ep(f[k]),pk[k],mina[k],sw[k],t[k],g[k],wk[k],an[k]}}' "$O"
  exit 0
fi
IV="${2:-5}"; echo $$ > "$RL_STATE/peaks.pid"; rm -f "$RL_BASE/PEAKS_STOP"
[ -s "$O" ] || printf 'utc\tcontainer\tcur_mib\tpeak_mib\tleg_log\tmemavail_mib\tswap_used_mib\ttemp_c\tgpumem_mib\twork_mib\tanon_mib\n' > "$O"
# cgs <container id>: "<work MiB> <anon MiB>" from memory.current and memory.stat; "- -" when not readable
cgs() { local d; for d in "/sys/fs/cgroup/system.slice/docker-$1.scope" "/sys/fs/cgroup/docker/$1"; do
    [ -r "$d/memory.stat" ] && { awk -v c="$(cat "$d/memory.current" 2>/dev/null)" '$1=="anon"{a=$2}$1=="inactive_file"{i=$2}END{printf "%d %d\n",(c-i)/1048576,a/1048576}' "$d/memory.stat" 2>/dev/null && return; }; done; echo "- -"; }
temp() { local h n t m=0; for h in /sys/class/hwmon/hwmon*; do n=$(cat "$h/name" 2>/dev/null); case "$n" in k10temp|coretemp|zenpower|cpu_thermal)
    for t in "$h"/temp*_input; do t=$(cat "$t" 2>/dev/null || echo 0); [ "$t" -gt "$m" ] && m=$t; done;; esac; done; echo $((m/1000)); }
gpumem() { local f s=0 n=0; for f in /sys/class/drm/card*/device/mem_info_vram_used /sys/class/drm/card*/device/mem_info_gtt_used; do [ -r "$f" ] && { s=$((s + $(cat "$f"))); n=1; }; done; [ $n = 1 ] && echo $((s/1048576)) || echo -; }
cg() {   # cg <container id> <file>: a value of the container's cgroup (v2), in MiB; "-" when not readable
  local d v; for d in "/sys/fs/cgroup/system.slice/docker-$1.scope" "/sys/fs/cgroup/docker/$1"; do
    [ -r "$d/$2" ] && { v=$(cat "$d/$2" 2>/dev/null) && [ -n "$v" ] && { echo $((v/1048576)); return; }; }; done; echo -; }
while [ ! -f "$RL_BASE/PEAKS_STOP" ]; do
  cs=$(docker ps --no-trunc --format '{{.ID}} {{.Names}}' | grep -E -- "(-w${RL_WORKER_ID}\$|^[0-9a-f]+ ${RL_PREFIX}-)" || true)
  if [ -n "$cs" ]; then
    leg=$(ls -t "$W" 2>/dev/null | grep -m1 -E '\.log$' || true)
    ma=$(awk '/MemAvailable/{print int($2/1024)}' /proc/meminfo); sw=$(awk '/SwapTotal/{t=$2}/SwapFree/{f=$2}END{print int((t-f)/1024)}' /proc/meminfo); tc=$(temp); gm=$(gpumem); now=$(rl_now)
    while read -r id name; do
      cur=$(cg "$id" memory.current); pk=$(cg "$id" memory.peak)
      [ "$cur" = - ] && cur=$(docker stats --no-stream --format '{{.MemUsage}}' "$name" 2>/dev/null | awk '{v=$1; if(v~/GiB/){sub("GiB","",v); v*=1024} else if(v~/MiB/){sub("MiB","",v)} else v=0; print int(v)}')
      read -r wk an <<< "$(cgs "$id")"
      printf '%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\n' "$now" "$name" "${cur:-0}" "$pk" "${leg:--}" "$ma" "$sw" "$tc" "$gm" "${wk:--}" "${an:--}" >> "$O"
    done <<< "$cs"
  fi
  sleep "$IV"
done
rm -f "$RL_STATE/peaks.pid"
