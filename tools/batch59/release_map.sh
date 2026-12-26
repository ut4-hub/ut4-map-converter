#!/usr/bin/env bash
# release_map.sh <Map> [--do] [--looked "..."] [--drop-ok "..."]: release_map.py on host-a with host-b's check rows on stdin
set -euo pipefail
_HD="$(cd "$(dirname "${BASH_SOURCE[0]:-$0}")" && pwd)"; for _p in "$_HD" "$_HD/.." "$_HD/../.." "$_HD/../../.."; do [ -f "$_p/hostenv.sh" ] && { . "$_p/hostenv.sh"; break; }; done; type hostenv_need >/dev/null 2>&1 || { echo "$0: hostenv.sh not found next to the scripts" >&2; exit 78; }
hostenv_need SSH_BATCH SSH_CHECK
M=${1:?map}; HERE=$(cd "$(dirname "$0")" && pwd); # every module release_map.py loads goes along, into a folder of this run (without killz_reach.py it refused every map with "UNREADABLE tool"; two runs in /tmp overwrote each other)
FS=(); for f in release_map.py handoff_clear.py killz_reach.py gate_check.py nologic_check.py build_file.py; do [ -f "$HERE/$f" ] && FS+=("$HERE/$f"); done
for f in "$HERE/publish_gate.py" "$HERE/../../publish_gate.py"; do [ -f "$f" ] && { FS+=("$f"); break; }; done
RD=$(ssh -n $SSH_BATCH 'mktemp -d /tmp/release_map.XXXXXX'); case "$RD" in /tmp/release_map.??????) ;; *) echo "no scratch folder on the batch host" >&2; exit 78;; esac
trap 'ssh -n $SSH_BATCH "rm -f $RD/*.py; rm -rf $RD/__pycache__; rmdir $RD"' EXIT
scp -q "${FS[@]}" "$SSH_BATCH:$RD/"
R=$(ssh -n $SSH_CHECK "grep -a '^$M' /mnt/nvme/ut4/mapport/batch59check/results.tsv || true")
printf '%s\n' "$R" | ssh $SSH_BATCH "MAPPORT_DATA=/mnt/nvme/ut4/mapport MAPPORT_UE=/mnt/nvme/ut4/ue59 python3 $RD/release_map.py --rows $(printf '%q ' "$@")"
