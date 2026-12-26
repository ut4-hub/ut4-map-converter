#!/usr/bin/env bash
# bake_watchdog.sh <container> <lightmass log> <reason file> <parent pid>     (started by rebake.sh beside every bake)
# Ends a bake that cannot finish, so that one map never holds the host's bake lock for hours.  It stops exactly the
# named container and writes one line of reason; rebake.sh reports it as BAKE-CHECK FAIL.  It stops the bake when
#   crash   the log shows a Lightmass crash or assertion and the bake is still there WD_CRASH s later (default 180)
#   idle    UnrealLightmass exists but used less than WD_IDLE_CPU s of CPU over WD_IDLE s (default 30 s over 1200 s)
#   hang    no UnrealLightmass and no ShaderCompileWorker process exists and the log has been silent for WD_HANG s (default 900): the editor lost its shader
#           files and spins (FR-Villa 2026-12-26: 30 minutes, two threads at 100 %)
#   cap     the bake ran longer than WD_MAX s (default 7200; median of 60 bakes 316 s, the longest 2873 s; the clock starts after the bake lock is taken)
# It ends by itself when the container is gone or the parent is.
C="$1"; LOG="$2"; OUT="$3"; PP="$4"
P=${WD_POLL:-30}; CRASH=${WD_CRASH:-180}; IDLE=${WD_IDLE:-1200}; ICPU=${WD_IDLE_CPU:-30}; MAX=${WD_MAX:-7200}; HANG=${WD_HANG:-900}
t0=$(date +%s); seen=0; tc=0; ti=0; c0=0; id0=""
stop() { printf '%s\n' "$1" > "$OUT"; docker stop -t 10 "$id0" >/dev/null 2>&1; exit 0; }
while kill -0 "$PP" 2>/dev/null; do
  sleep "$P"; now=$(date +%s)
  id=$(docker ps -q --no-trunc --filter "name=^/$C\$")
  if [ -z "$id" ]; then { [ $seen = 1 ] || [ $((now-t0)) -gt 600 ]; } && exit 0; continue; fi
  if [ $seen = 0 ]; then seen=1; id0=$id; fi
  [ "$id" = "$id0" ] || exit 0          # another container under this name is not this bake
  # paused by the heat guard (docker pause): that time counts for no rule
  if [ "$(docker inspect -f '{{.State.Paused}}' "$id0" 2>/dev/null)" = true ]; then t0=$((t0+P)); ti=0; [ $tc = 0 ] || tc=$((tc+P)); continue; fi
  [ $((now-t0)) -ge "$MAX" ] && stop "cap: longer than ${MAX}s"
  # the ShaderCompileWorkers write to the same log: only lines a dying UnrealLightmass prints count
  if [ $tc = 0 ]; then grep -aqE "Lightmass crashed|^Assertion failed: |^Signal 11 caught|Error reentered: " "$LOG" 2>/dev/null && tc=$now
  elif [ $((now-tc)) -ge "$CRASH" ]; then stop "crash: $(grep -aE "Lightmass crashed|^Assertion failed: |Signal 11 caught" "$LOG" | head -1 | cut -c1-160)"; fi
  # CPU seconds of UnrealLightmass (docker top prints cumulative [d-]hh:mm:ss)
  cpu=$(docker top "$id0" -eo pid,cputimes,args 2>/dev/null | awk '/Binaries\/Linux\/UnrealLightmass/{s+=$2; n++} END{if(n) print s}')
  if [ -z "$cpu" ]; then ti=0
    if ! docker top "$id0" -eo pid,args 2>/dev/null | grep -q ShaderCompileWorker; then
      lt=$(stat -c %Y "$LOG" 2>/dev/null || stat -f %m "$LOG" 2>/dev/null || echo "$now"); [ "$lt" -lt "$t0" ] && lt=$t0
      [ $((now-lt)) -ge "$HANG" ] && stop "hang: log silent for $((now-lt)) s before Lightmass started, no shader worker runs"
    fi
  elif [ $ti = 0 ] || [ $((cpu-c0)) -ge "$ICPU" ] || [ "$cpu" -lt "$c0" ]; then ti=$now; c0=$cpu
  elif [ $((now-ti)) -ge "$IDLE" ]; then stop "idle: UnrealLightmass used $((cpu-c0)) s of CPU in $((now-ti)) s"; fi
done
