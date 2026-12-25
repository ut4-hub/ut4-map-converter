#!/usr/bin/env bash
# sweep_stale_containers.sh [--rm] [hours]: converter containers (names ut4-mapport*, ut4-rebake*, ut4-takeover*, ut4-t3dexp*)
# that have run longer than <hours> (default 3) AND whose `docker run` client is gone or orphaned (parent pid 1: the leg's launcher timed
# out or died; the editor hangs in its exit at 200% CPU).  Lists them; with --rm removes them and logs to $SWEEP_LOG.
# Never looks at containers with other names.  A long leg that still has its launcher is left alone.
RM=0; [ "${1:-}" = "--rm" ] && { RM=1; shift; }
H="${1:-3}"; LOG="${SWEEP_LOG:-/mnt/nvme/ut4/mapport/work-mapport/takeover/sweep.log}"; now=$(date +%s)
docker ps --format '{{.Names}}' | grep -E '^ut4-(mapport|rebake|takeover|t3dexp)' | while read -r n; do
  st=$(date -d "$(docker inspect -f '{{.State.StartedAt}}' "$n")" +%s 2>/dev/null) || continue
  age=$(( (now - st) / 60 )); [ "$age" -ge $(( H * 60 )) ] || continue
  # the launcher: a `docker run ... --name <n> ...` client whose parent is still a leg script.  A client re-parented to
  # init (ppid 1) lost its script (timeout killed it): that is the orphan case, same as no client at all.
  pp=$(ps -eo ppid,args | grep -E "^ *[0-9]+ docker run .*--name $n( |\$)" | awk '{print $1}' | head -1)
  if [ -n "$pp" ] && [ "$pp" != 1 ]; then echo "keep  $n (${age} min, launcher alive under pid $pp)"; continue; fi
  if [ $RM = 1 ]; then docker rm -f "$n" >/dev/null 2>&1 && echo "$(date -u +%FT%TZ) removed $n (ran ${age} min, no launcher)" | tee -a "$LOG"
  else echo "stale $n (${age} min, no launcher)  -- rerun with --rm to remove"; fi
done
