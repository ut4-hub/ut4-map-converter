#!/usr/bin/env bash
# rootless_guard.sh <base dir>      health guard of a rootless worker; start it BEFORE a build:
#   (setsid nohup bash rootless_guard.sh <base> >> <base>/state/guard.out 2>&1 < /dev/null &)
# Every 5 s it reads memory available, memory PSI "full" avg10 and the hottest CPU sensor (from /proc and /sys, and
# from the newest line of the external health log when RL_HEALTH_GLOB is set).  On memavail < RL_GUARD_MIN_AVAIL_MB,
# PSI full > RL_GUARD_MAX_PSI_FULL %, temperature > RL_GUARD_MAX_TEMP_C, or that log silent > RL_HEALTH_SILENT_S, it
#   1. writes <base>/GUARD_TRIPPED (reason, time, the log's last 30 lines): preflight then refuses further builds,
#   2. ends the build driver (process group in state/build.pgid, written by rootless_run_map.sh),
#   3. stops this worker's containers by exact name (names ending -w<RL_WORKER_ID> or starting <RL_PREFIX>-),
# Soft stage first (see the loop): headless test containers ut4hl-* are stopped, and <base>/TESTS_PAUSED written, before any of the trips above.
# GPU bake watch: while <base>/state/watch.log names a log file (rootless_run_map.sh writes it for the bake leg when the
# bake container gets the host render node), that log silent > RL_GUARD_LOG_SILENT_S (default 900) while the container uses
# < RL_GUARD_IDLE_CPU % CPU (default 25) also trips: a GPU driver hang shows as a live container that neither writes nor works.  Every sample also records GPU memory in use
# (amdgpu mem_info_vram_used + mem_info_gtt_used from sysfs, MiB; "-" when the driver has no such files).
# and exits.  It touches nothing else.  Stop it: touch <base>/GUARD_STOP (or kill the pid in state/guard.pid).
set -u
RL_BASE="${1:?base dir}"; . "$(dirname "$(readlink -f "$0")")/rootless_lib.sh"
mkdir -p "$RL_STATE"; echo $$ > "$RL_STATE/guard.pid"; rm -f "$RL_BASE/GUARD_STOP"
MINA="${RL_GUARD_MIN_AVAIL_MB:-2000}"; MAXP="${RL_GUARD_MAX_PSI_FULL:-5}"; MAXT="${RL_GUARD_MAX_TEMP_C:-95}"; SIL="${RL_HEALTH_SILENT_S:-60}"
hlog() { [ -n "${RL_HEALTH_GLOB:-}" ] && ls -t $RL_HEALTH_GLOB 2>/dev/null | head -1; }
temp() {  # hottest of k10temp / coretemp / zenpower, whole degrees
  local h n t m=0
  for h in /sys/class/hwmon/hwmon*; do n=$(cat "$h/name" 2>/dev/null); case "$n" in k10temp|coretemp|zenpower|cpu_thermal)
    for t in "$h"/temp*_input; do t=$(cat "$t" 2>/dev/null || echo 0); [ "$t" -gt "$m" ] && m=$t; done;; esac; done
  echo $((m/1000))
}
gpumem() {  # MiB in use on the GPU(s): vram+gtt (integrated GPUs take both from system RAM, outside any container cap)
  local f s=0 n=0
  for f in /sys/class/drm/card*/device/mem_info_vram_used /sys/class/drm/card*/device/mem_info_gtt_used; do [ -r "$f" ] && { s=$((s + $(cat "$f"))); n=1; }; done
  [ $n = 1 ] && echo $((s/1048576)) || echo -
}
trip() {
  local why="$1" f n i
  { echo "GUARD TRIPPED $(rl_now): $why"; echo "thresholds: memavail<${MINA}M psi_full>${MAXP}% temp>${MAXT}C silent>${SIL}s"
    f=$(hlog); [ -n "$f" ] && { echo "--- last 30 lines of $f"; tail -30 "$f"; }
    echo "--- last guard samples"; tail -12 "$RL_STATE/guard.samples" 2>/dev/null; } > "$RL_BASE/GUARD_TRIPPED"
  if [ -s "$RL_STATE/build.pgid" ]; then n=$(cat "$RL_STATE/build.pgid"); kill -TERM -- "-$n" 2>/dev/null && echo "ended build process group $n" >> "$RL_BASE/GUARD_TRIPPED"; fi
  for i in 1 2 3 4 5 6; do          # a leg may be starting its container right now: look again for 30 s
    for n in $(rl_containers); do docker stop -t 5 "$n" >/dev/null 2>&1 && echo "stopped container $n $(rl_now)" >> "$RL_BASE/GUARD_TRIPPED"; done
    sleep 5
  done
  echo "guard: tripped ($why)"; rm -f "$RL_STATE/guard.pid"; exit 3
}
# RL_TESTS_PAUSED_FILE: ONE file for every worker of the host (default <base>/TESTS_PAUSED); RL_BAKE_LOCK_FILE: the host's bake lock - while a bake holds it the
# file is renewed every cycle (the bake heats the same chip: no tests beside it)
PF="${RL_TESTS_PAUSED_FILE:-$RL_BASE/TESTS_PAUSED}"; BL="${RL_BAKE_LOCK_FILE:-}"
idle_since=""
echo "guard: started $(rl_now) pid $$ thresholds memavail<${MINA}M psi_full>${MAXP}% temp>${MAXT}C health=${RL_HEALTH_GLOB:-none}"
while :; do
  [ -f "$RL_BASE/GUARD_STOP" ] && { echo "guard: stop file, exiting $(rl_now)"; rm -f "$RL_STATE/guard.pid"; exit 0; }
  ma=$(awk '/MemAvailable/{print int($2/1024)}' /proc/meminfo); psi=$(awk '/^full/{sub("avg10=","",$2); print $2}' /proc/pressure/memory 2>/dev/null); psi=${psi:-0}; tc=$(temp)
  why=""
  f=$(hlog)
  if [ -n "$f" ]; then
    age=$(( $(date +%s) - $(stat -c %Y "$f") )); [ "$age" -gt "$SIL" ] && why="health log $f silent for ${age}s"
    l=$(tail -1 "$f"); hm=$(echo "$l" | sed -n 's/.*memavail=\([0-9]*\)M.*/\1/p'); hp=$(echo "$l" | sed -n 's/.*psi_mem_full=avg10=\([0-9.]*\).*/\1/p'); ht=$(echo "$l" | sed -n 's/.* cpu=\([0-9]*\)C.*/\1/p')
    [ -n "$hm" ] && [ "$hm" -lt "$ma" ] && ma=$hm; [ -n "$ht" ] && [ "$ht" -gt "$tc" ] && tc=$ht
    [ -n "$hp" ] && awk -v a="$hp" -v b="$psi" 'BEGIN{exit !(a>b)}' && psi=$hp
  fi
  wl=$(cat "$RL_STATE/watch.log" 2>/dev/null || true); wa=-
  if [ -n "$wl" ] && [ -f "$wl" ]; then wa=$(( $(date +%s) - $(stat -c %Y "$wl") )); if [ "$wa" -gt "${RL_GUARD_LOG_SILENT_S:-900}" ]; then
      # silent AND idle = hang; silent but busy (shader compiles, Lightmass) is normal work
      cpu=$(docker stats --no-stream --format '{{.CPUPerc}}' $(rl_containers) 2>/dev/null | tr -d '%' | awk '{s+=$1}END{print int(s)}')
      [ "${cpu:-0}" -lt "${RL_GUARD_IDLE_CPU:-25}" ] && why="bake log $wl silent for ${wa}s and the container idle (${cpu:-0}% CPU) with the render node in use (GPU hang?)"
    fi; fi
  # idle watch (any leg, also under batch59_worker_remote.sh, which writes no watch.log): one of our containers alive
  # but using < RL_GUARD_IDLE_CPU % CPU for RL_GUARD_IDLE_S (default 900 s) in a row = hung (GPU driver, NFS)
  cs=$(rl_containers | tr '\n' ' ')
  if [ -n "$cs" ]; then
    icpu=$(docker stats --no-stream --format '{{.CPUPerc}}' $cs 2>/dev/null | tr -d '%' | awk '{s+=$1}END{print int(s)}')
    if [ "${icpu:-0}" -lt "${RL_GUARD_IDLE_CPU:-25}" ]; then idle_since=${idle_since:-$(date +%s)}; else idle_since=""; fi
    [ -n "$idle_since" ] && [ $(( $(date +%s) - idle_since )) -gt "${RL_GUARD_IDLE_S:-900}" ] && why="container(s) $cs idle (<${RL_GUARD_IDLE_CPU:-25}% CPU) for $(( $(date +%s) - idle_since ))s: hung leg?"
  else idle_since=""; fi
  echo "$(rl_now) memavail=${ma}M psi_full=$psi temp=${tc}C gpumem=$(gpumem)M bakelog_age=${wa}" >> "$RL_STATE/guard.samples"
  # soft stage, BEFORE any trip: headless tests (containers ut4hl-*, started by headless.py, no GPU, about 0.3 GB each) are the first thing to go.  Below RL_GUARD_SOFT_AVAIL_MB
  # (default 4000: the host keeps 4 GB), above RL_GUARD_SOFT_PSI_FULL % memory PSI (default 2) or above RL_GUARD_SOFT_TEMP_C (default 88) they are stopped and
  # <base>/TESTS_PAUSED is written; the test lanes (auto/tlane.sh) start nothing while it is younger than 10 minutes.  A build is not touched here.
  if [ "$ma" -lt "${RL_GUARD_SOFT_AVAIL_MB:-4000}" ] || [ "$tc" -gt "${RL_GUARD_SOFT_TEMP_C:-88}" ] || awk -v a="$psi" -v b="${RL_GUARD_SOFT_PSI_FULL:-2}" 'BEGIN{exit !(a>b)}'; then
    tcs=$(docker ps --format '{{.Names}}' | grep -E '^ut4hl-' || true)
    date +%s > "$PF"
    [ -n "$tcs" ] && { for n in $tcs; do docker stop -t 3 "$n" >/dev/null 2>&1; done; echo "guard: soft limit (memavail=${ma}M psi=$psi temp=${tc}C): stopped tests $tcs $(rl_now)" >> "$RL_STATE/guard.samples"; }
  fi
  [ "$ma" -lt "$MINA" ] && why="memavail ${ma}M < ${MINA}M"
  awk -v a="$psi" -v b="$MAXP" 'BEGIN{exit !(a>b)}' && why="memory PSI full avg10 $psi% > $MAXP%"
  [ "$tc" -gt "$MAXT" ] && why="CPU temperature ${tc}C > ${MAXT}C"
  if [ -n "$why" ]; then          # a hard limit stops a BUILD; with none running there is nothing to stop (no trip file: it would only block the next start)
    if [ -s "$RL_STATE/build.pgid" ] || [ -n "$(rl_containers)" ]; then trip "$why"; else echo "$(rl_now) hard limit reached with no build running ($why): nothing to stop" >> "$RL_STATE/guard.samples"; fi
  fi
  if [ -n "$BL" ] && [ -e "$BL" ] && ! ( flock -n 7 ) 7>"$BL" 2>/dev/null; then date +%s > "$PF"; fi
  sleep 5
done
