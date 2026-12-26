#!/usr/bin/env bash
# mem_admit.sh <expected_gb> [label]    the shared start check of a host: exit 0 = the start may go, 1 = wait (one line says why).
# Rule (coordinator, 2026-12-26 after a host-wide out-of-memory): the sum of the EXPECTED peaks of the running containers plus the new one must stay below
# the host's RAM minus MEM_ADMIT_KEEP_G (8).  Expected peak of a running container = its cap, except a client (name ut4view-*, ut4ct-*) = min(cap, MEM_ADMIT_CLIENT_G (8));
# a container without a cap counts its current use; its current use counts when it is higher.  A granted start leaves a reservation for MEM_ADMIT_RES_S (120) s, so two
# starts in the same minute do not both pass on the same free memory.  The check runs under a lock (flock on MEM_ADMIT_LOCK, default /tmp/mem-admit.lock).
# Env: MEM_ADMIT_RAM_G (test hook: RAM), MEM_ADMIT_DIR (reservations, default /tmp/mem-admit.res), MEM_ADMIT_DOCKER (command, default docker).
# Use:  mem_admit.sh 12 p3-slot2 && start the container;  a caller that loops sleeps and asks again.
set -u
NEED="${1:?expected GB}"; LBL="${2:-start}"; KEEP="${MEM_ADMIT_KEEP_G:-8}"; CG="${MEM_ADMIT_CLIENT_G:-8}"; RES="${MEM_ADMIT_RES_S:-120}"; D="${MEM_ADMIT_DIR:-/tmp/mem-admit.res}"; DK="${MEM_ADMIT_DOCKER:-docker}"
mkdir -p "$D" 2>/dev/null; chmod a+rwx "$D" 2>/dev/null
exec 7>>"${MEM_ADMIT_LOCK:-/tmp/mem-admit.lock}"; flock -w 30 7 || { echo "mem_admit: lock busy"; exit 1; }
RAM="${MEM_ADMIT_RAM_G:-$(awk '/MemTotal/{print int($2/1048576)}' /proc/meminfo)}"; now=$(date +%s); sum=0; why=""
for id in $($DK ps -q 2>/dev/null); do
  r=$($DK inspect -f '{{.Name}} {{.HostConfig.Memory}}' "$id" 2>/dev/null) || continue; n=${r%% *}; n=${n#/}; lim=${r##* }
  cur=0; for cgp in /sys/fs/cgroup/system.slice/docker-$id*.scope; do [ -r "$cgp/memory.current" ] && cur=$(( $(cat "$cgp/memory.current") / 1073741824 )); done
  [ -n "${MEM_ADMIT_CUR_G:-}" ] && cur="$MEM_ADMIT_CUR_G"
  cap=$(( ${lim:-0} / 1073741824 )); e=$cap; [ "$cap" -gt 0 ] || e=$cur
  case "$n" in ut4view-*|ut4ct-*) [ "$cap" -gt 0 ] && [ "$cap" -gt "$CG" ] && e=$CG;; esac
  [ "$cur" -gt "$e" ] && e=$cur; sum=$((sum + e)); why="$why $n=${e}G"
done
for f in "$D"/*; do [ -f "$f" ] || continue; read -r ts g l < "$f"; if [ $((now - ${ts:-0})) -gt "$RES" ]; then rm -f "$f"; else sum=$((sum + g)); why="$why res:$l=${g}G"; fi; done
if [ $((sum + NEED)) -le $((RAM - KEEP)) ]; then echo "$now $NEED $LBL" > "$D/$$.$now"; echo "mem_admit: ok $LBL needs ${NEED}G; running+reserved ${sum}G, limit $((RAM - KEEP))G of ${RAM}G"; exit 0; fi
echo "mem_admit: wait $LBL needs ${NEED}G; running+reserved ${sum}G ($why) would pass $((RAM - KEEP))G of ${RAM}G minus ${KEEP}G"; exit 1
