#!/usr/bin/env bash
# batch59_mac.sh <build host user@ip> <build host mapport dir> <hand-off root> <basepak-mac.txt>   (runs on the Mac)
# Mac leg of the 5.9 batch: for every map whose Linux record is READY and that
# has no Mac pak yet, cook + pak from the staged hand-off (mac_cook_pak.sh),
# copy the pak (+ its base-list hash sidecar) next to the Linux pak on the
# build host, and rewrite the record so it lists both platforms.
# One pass over the current records; run it again for the next batch.  Stop: touch $MAC_SCRATCH/MAC_STOP
set -uo pipefail
BH="$1"; BD="$2"; HAND="$3"; BASE="$4"; HERE="$(cd "$(dirname "$0")" && pwd)"
S="${MAC_SCRATCH:-/Volumes/UE59Mac/mapport-scratch}"; mkdir -p "$S"; LOG="$S/batch59_mac.tsv"
[ -f "$LOG" ] || printf 'map\tresult\tpak_bytes\tsecs\tfinished_utc\n' > "$LOG"
for M in $(ssh -n "$BH" "cd $BD/work-mapport/ready && grep -l '\"status\": \"ready\"' *.json | sed 's/\\.json\$//'"); do
  [ -f "$S/MAC_STOP" ] && break
  ssh -n "$BH" "ls $BD/recovered/$M/paks/*-MacNoEditor.pak >/dev/null 2>&1" && continue
  [ -f "$HAND/$M/STAGED" ] || { echo "$M: no staged hand-off"; continue; }
  stem=Recovered; ssh -n "$BH" "ls $BD/recovered/$M/paks/$M-LinuxNoEditor.pak >/dev/null 2>&1" && plain=1 || plain=0
  t0=$(date +%s)
  MAPPORT_PAK_PLAIN=$plain bash "$HERE/mac_cook_pak.sh" "$M" "$HAND/$M" "" "$BASE" > "$S/${M}_mac.out" 2>&1; rc=$?
  P=$(ls "$S/paks/$M"-*MacNoEditor.pak 2>/dev/null | head -1)
  if [ $rc = 0 ] && [ -s "$P" ]; then
    rsync -a "$P" "$P.base_sha256" "$BH:$BD/recovered/$M/paks/" && \
    ssh -n "$BH" "cd $BD && . ./mapport_host.env && . ut4-map-converter/mapport_env.sh && src=\$PWD/mapsrc-out/$M; [ -d \$src ] || src=\$PWD/mapsrc-src/$M; python3 ut4-map-converter/ready_record.py $M --mapsrc \$src --host $BH --checked linux >/dev/null" && \
    { printf '%s\tOK\t%s\t%s\t%s\n' "$M" "$(stat -f %z "$P")" "$(( $(date +%s)-t0 ))" "$(date -u +%FT%TZ)" >> "$LOG"; rm -f "$P" "$P.base_sha256"; continue; }
  fi
  FAILED="${FAILED:-} $M(rc=$rc)"
  printf '%s\tFAILED rc=%s\t\t%s\t%s\n' "$M" "$rc" "$(( $(date +%s)-t0 ))" "$(date -u +%FT%TZ)" >> "$LOG"
done
echo "mac pass done $(date -u +%FT%TZ)${FAILED:+; MAC-COOK FAILED:$FAILED}"
