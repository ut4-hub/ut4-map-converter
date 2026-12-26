#!/usr/bin/env bash
# release_map.sh <Map> [--do] [--looked "..."] [--drop-ok "..."]: release_map.py on host-a with host-b's check rows on stdin
set -euo pipefail
_HD="$(cd "$(dirname "${BASH_SOURCE[0]:-$0}")" && pwd)"; for _p in "$_HD" "$_HD/.." "$_HD/../.." "$_HD/../../.."; do [ -f "$_p/hostenv.sh" ] && { . "$_p/hostenv.sh"; break; }; done; type hostenv_need >/dev/null 2>&1 || { echo "$0: hostenv.sh not found next to the scripts" >&2; exit 78; }
hostenv_need SSH_BATCH SSH_CHECK
M=${1:?map}; HERE=$(cd "$(dirname "$0")" && pwd); scp -q "$HERE/release_map.py" "$HERE/handoff_clear.py" $SSH_BATCH:/tmp/
R=$(ssh -n $SSH_CHECK "grep -a '^$M' /mnt/nvme/ut4/mapport/batch59check/results.tsv || true")
printf '%s\n' "$R" | ssh $SSH_BATCH "MAPPORT_DATA=/mnt/nvme/ut4/mapport MAPPORT_UE=/mnt/nvme/ut4/ue59 python3 /tmp/release_map.py --rows $(printf '%q ' "$@")"
