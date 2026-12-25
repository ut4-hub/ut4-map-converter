#!/usr/bin/env bash
# release_map.sh <Map> [--do] [--looked "..."] [--drop-ok "..."]: release_map.py on node3 with node2's check rows on stdin
set -euo pipefail
M=${1:?map}; HERE=$(cd "$(dirname "$0")" && pwd); scp -q "$HERE/release_map.py" pick@192.168.69.3:/tmp/
R=$(ssh -n pick@192.168.69.2 "grep -a '^$M' /mnt/nvme/ut4/mapport/batch59check/results.tsv || true")
printf '%s\n' "$R" | ssh pick@192.168.69.3 "MAPPORT_DATA=/mnt/nvme/ut4/mapport MAPPORT_UE=/mnt/nvme/ut4/ue59 python3 /tmp/release_map.py --rows $(printf '%q ' "$@")"
