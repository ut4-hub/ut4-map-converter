#!/usr/bin/env bash
# utcc_status.sh   one-command status of the engine-free UTCC stage on this host (writes nothing).
# done / failed by class / remaining / last-hour rate, plus running workers and free memory/disk.
# With "records" as the first argument it also writes the mapsrc-only publish records for newly verified maps.
HERE="$(cd "$(dirname "$(readlink -f "$0")")" && pwd)"
: "${UTCC_DATA:=/mnt/nvme/ut4/mapport}"; [ -f "$UTCC_DATA/mapport_host.env" ] && . "$UTCC_DATA/mapport_host.env"
W=""; [ "${1:-}" = records ] && W=--write
python3 "$HERE/utcc_records.py" "$UTCC_DATA" $W --host "${UTCC_HOST:-$(id -un)@$(hostname -I | awk '{print $1}')}" \
  --exclude "$UTCC_DATA/utcc-stage/done_elsewhere.txt" --defer "$UTCC_DATA/utcc-stage/redump_maps.txt" --manifest "${MAPPORT_MANIFEST:-}" --paks "${MAPPORT_PAKS:-}"
echo "  workers: $(pgrep -af 'utcc_[w]orker.sh|relay_[w]orker.sh|extract_[b]atch.sh|mapsrc_[b]atch.py|retry_[o]om.sh|utcc_[r]edump.sh' | awk '{print $1":"$3}' | tr '\n' ' ')"
echo "  mem available: $(awk '/MemAvailable/{print int($2/1048576)}' /proc/meminfo)G   disk: $(df -h --output=avail,pcent "$UTCC_DATA" | tail -1)   stop file: $([ -f "$UTCC_DATA/WORKER_STOP" ] && echo present || echo absent)"
