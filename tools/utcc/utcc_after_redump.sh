#!/usr/bin/env bash
# utcc_after_redump.sh [interval seconds, default 900]
# Keeps the mapsrc-only records right WHILE utcc_redump.sh runs from an older checkout, and finishes after it:
#   1. utcc_pairs.py --apply      same-name pairs whose first member was waiting for its re-dump (rename + export, no dump
#                                 unless a member was never extracted)
#   2. utcc_regametype.py --apply re-dumped maps the old checkout exported with a raw gametype token (BT, CL, ELI, AS2)
#   3. utcc_status.sh records     records of the newly finished maps with the fields the publisher needs
# every <interval> while the pid in utcc-stage/redump.pid is alive, then once more after it has exited, then exits.
# Run it from a checkout that the re-dump does NOT run from (utcc-stage/pub-tools).  Light: one export at a time, nice.
# Log utcc-stage/after_redump.log, pid utcc-stage/after_redump.pid, stop: touch utcc-stage/AFTER_REDUMP_STOP.
set -uo pipefail
HERE="$(cd "$(dirname "$(readlink -f "$0")")" && pwd)"; REPO="$(dirname "$(dirname "$HERE")")"
: "${UTCC_DATA:=/mnt/nvme/ut4/mapport}"; cd "$UTCC_DATA" && . ./mapport_host.env
S="$UTCC_DATA/utcc-stage"; INT="${1:-900}"; C=$(git -C "$REPO" rev-parse --short HEAD 2>/dev/null || echo unknown)
: "${REDUMP_DLL:=$S/dumper-build/publish/umapdump.dll}"
log() { echo "$(date -u +%FT%TZ) $*"; }
alive() { local p; p=$(cat "$S/redump.pid" 2>/dev/null); [ -n "$p" ] && kill -0 "$p" 2>/dev/null && grep -q utcc_redump "/proc/$p/cmdline" 2>/dev/null; }
pass() {
  nice -n 12 python3 "$HERE/utcc_pairs.py" . --apply --manifest "$MAPPORT_MANIFEST" --paks "$MAPPORT_PAKS" ${MAPPORT_CATALOG:+--catalog "$MAPPORT_CATALOG"} \
      --defer "$S/redump_maps.txt" --commit "$C" --dumper-dll "$REDUMP_DLL" --mem 4g --mem-big 12g 2>&1 | grep -v " done$\| wait (" | cut -c1-200
  nice -n 12 python3 "$HERE/utcc_regametype.py" . --apply --manifest "$MAPPORT_MANIFEST" ${MAPPORT_CATALOG:+--catalog "$MAPPORT_CATALOG"} \
      --defer "$S/redump_maps.txt" --commit "$C" --chunk 12 2>&1 | grep "^REGAMETYPE\|^FAIL" | cut -c1-200
  nice -n 12 bash "$HERE/utcc_status.sh" records 2>&1 | grep "record \|AWAITING\|stale\|SAME-NAME  \|TAG-COLL" | tr -s ' ' | tr '\n' ';'; echo
}
log "after-redump start commit=$C interval=${INT}s"
while alive && [ ! -f "$S/AFTER_REDUMP_STOP" ]; do
  log "pass (re-dump running)"; pass
  n=0; while alive && [ ! -f "$S/AFTER_REDUMP_STOP" ] && [ $n -lt "$INT" ]; do sleep 15; n=$((n+15)); done
done
if [ -f "$S/AFTER_REDUMP_STOP" ]; then log "stop file: exit"; exit 0; fi
sleep 30; log "final pass (re-dump exited)"; pass
log "after-redump exit: pairs waiting=$(python3 "$HERE/utcc_pairs.py" . --manifest "$MAPPORT_MANIFEST" --paks "$MAPPORT_PAKS" --defer "$S/redump_maps.txt" 2>/dev/null | grep -c ' wait (the old') records=$(ls "$S/ready" | wc -l)"
