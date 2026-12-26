#!/usr/bin/env bash
# rootless_worker_teardown.sh <base dir> [--purge]
# Removes ONLY what rootless_worker_setup.sh created: this worker's containers (exact names: *-w<RL_WORKER_ID>,
# <RL_PREFIX>-*), the docker volumes listed in state/created.volumes, the image listed in state/created.images (an image
# that was there before the set-up is left), and with --purge the base dir itself.  Stops the guard and the sampler by
# their recorded pids.  Prints before/after: df, du of the base dir, the editor image repository's images, our volumes.
# The read-only NFS export on the source host is not ours to remove from here: see README.md.
set -u
RL_BASE="${1:?base dir}"; PURGE=0; [ "${2:-}" = "--purge" ] && PURGE=1
. "$(dirname "$(readlink -f "$0")")/rootless_lib.sh"
repo="${RL_IMAGE%%:*}"
show() { echo "== $1 $(rl_now)"; df -h "$RL_BASE" /var/lib/docker 2>/dev/null | sed 's/^/  /'; [ -d "$RL_BASE" ] && echo "  du $RL_BASE: $(du -sh "$RL_BASE" 2>/dev/null | cut -f1)"
  echo "  images of $repo:"; docker images --format '    {{.Repository}}:{{.Tag}} {{.ID}} {{.Size}}' "$repo"; echo "  images total: $(docker images -q | wc -l)"
  echo "  volumes $RL_PREFIX-*: $(docker volume ls -q | grep "^$RL_PREFIX-" | tr '\n' ' ') (total volumes: $(docker volume ls -q | wc -l))"
  echo "  our containers: $(docker ps -a --format '{{.Names}}' | grep -E -- "(-w$RL_WORKER_ID\$|^$RL_PREFIX-)" | tr '\n' ' ')"; }
show BEFORE
if [ -s "$RL_STATE/before.txt" ]; then echo "== state before the set-up"; sed 's/^/  /' "$RL_STATE/before.txt"; fi
touch "$RL_BASE/GUARD_STOP" "$RL_BASE/MEASURE_STOP"
if [ -s "$RL_STATE/build.pgid" ]; then kill -TERM -- "-$(cat "$RL_STATE/build.pgid")" 2>/dev/null; fi
for n in $(docker ps -a --format '{{.Names}}' | grep -E -- "(-w$RL_WORKER_ID\$|^$RL_PREFIX-)"); do docker rm -f "$n" >/dev/null && echo "removed container $n"; done
for p in guard measure; do f="$RL_STATE/$p.pid"; if [ -s "$f" ]; then i=0; while kill -0 "$(cat "$f")" 2>/dev/null && [ $i -lt 20 ]; do sleep 1; i=$((i+1)); done; [ -s "$f" ] && kill "$(cat "$f")" 2>/dev/null; fi; done
while read -r v; do [ -n "$v" ] && docker volume rm "$v" >/dev/null && echo "removed volume $v"; done < <(sort -u "$RL_STATE/created.volumes" 2>/dev/null)
while read -r i; do [ -n "$i" ] && docker rmi "$i" >/dev/null && echo "removed image $i"; done < <(sort -u "$RL_STATE/created.images" 2>/dev/null)
: > "$RL_STATE/created.volumes"; : > "$RL_STATE/created.images"
if [ $PURGE = 1 ]; then
  case "$RL_BASE" in /|/home|/home/*/|/mnt|/mnt/*/|"$HOME") echo "refusing to purge $RL_BASE"; exit 2;; esac
  [ -f "$RL_BASE/rootless_host.env" ] && rm -rf "$RL_BASE" && echo "removed $RL_BASE"
fi
show AFTER
