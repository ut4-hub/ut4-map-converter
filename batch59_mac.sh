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
for M in $(ssh -n "$BH" "cd $BD/work-mapport/ready && grep -l '\"status\": \"ready\"' *.json | sed 's/\\.json\$//'" | sort -t- -k1,1 -s | awk '/^FR-/{print;next}{r[++n]=$0}END{for(i=1;i<=n;i++)print r[i]}'); do
  [ -f "$S/MAC_STOP" ] && break
  ssh -n "$BH" "ls $BD/recovered/$M/paks/*-MacNoEditor.pak >/dev/null 2>&1" && continue
  ssh -n "$BH" "test -f '$HAND/$M/STAGED'" || { echo "$M: no staged hand-off"; continue; }
  # the hand-off must be the level of the Linux pak: its level checksum and mtime come from the build host, handoff_fresh.sh decides (one line, refused = no cook)
  lv=$(ssh -n "$BH" "cat $BD/recovered/$M/paks/*-LinuxNoEditor.pak.level_sha256 $BD/recovered/$M/paks/$M-LinuxNoEditor.pak.level_sha256 2>/dev/null | head -n 1; ls -t $BD/recovered/$M/paks/*LinuxNoEditor.pak 2>/dev/null | head -n 1 | xargs -r stat -c %Y" 2>/dev/null)
  export LINUX_LEVEL_SHA=$(printf '%s\n' "$lv" | grep -E '^[0-9a-f]{64}$' | head -n 1); LINUX_LEVEL_SHA=${LINUX_LEVEL_SHA:--}; export LINUX_PAK_EPOCH=$(printf '%s\n' "$lv" | grep -E '^[0-9]+$' | tail -n 1); LINUX_PAK_EPOCH=${LINUX_PAK_EPOCH:--}
  stem=Recovered; ssh -n "$BH" "ls $BD/recovered/$M/paks/$M-LinuxNoEditor.pak >/dev/null 2>&1" && plain=1 || plain=0
  t0=$(date +%s)
  MAPPORT_PAK_PLAIN=$plain MAC_BUILD_SSH="$BH" MAC_BUILD_HANDOFF="$HAND" bash "$HERE/mac_cook_remote.sh" "$M" "$BASE" > "$S/${M}_mac.out" 2>&1; rc=$?   # the hand-off comes by rsync over ssh; <hand-off root> is a path on the build host
  if [ $rc = 4 ]; then tail -n 1 "$S/${M}_mac.out"; printf '%s\tREFUSED stale hand-off\t\t0\t%s\n' "$M" "$(date -u +%FT%TZ)" >> "$LOG"; continue; fi
  P=$(ls "$S/paks/$M"-*MacNoEditor.pak 2>/dev/null | head -1)
  if [ $rc = 0 ] && [ -s "$P" ]; then
    rsync -a "$P" "$P.base_sha256" $( [ -f "$P.level_sha256" ] && echo "$P.level_sha256" ) "$BH:$BD/recovered/$M/paks/" && \
    ssh -n "$BH" "cd $BD && . ./mapport_host.env && . ut4-map-converter/mapport_env.sh && src=\$PWD/mapsrc-out/$M; [ -d \$src ] || src=\$PWD/mapsrc-src/$M; python3 ut4-map-converter/ready_record.py $M --mapsrc \$src --host $BH --checked linux >/dev/null" && \
    ssh -n "$BH" "cd $BD/work-mapport/batch59/auto && [ -f cookfail.tsv ] && { grep -v -P '^$M\tmac\t' cookfail.tsv > cookfail.tsv.new; mv cookfail.tsv.new cookfail.tsv; }" 2>/dev/null || :
    { printf '%s\tOK\t%s\t%s\t%s\n' "$M" "$(stat -f %z "$P")" "$(( $(date +%s)-t0 ))" "$(date -u +%FT%TZ)" >> "$LOG"; rm -f "$P" "$P.base_sha256" "$P.level_sha256"; continue; }
  fi
  FAILED="${FAILED:-} $M(rc=$rc)"
  # a failed cook is visible on UNPUBLISHED.md (cookfail.tsv beside it: <map> TAB mac TAB <reason> TAB <time>), not only in the drain log
  why=$(grep -a "FATAL\|REFUSED\|rc=" "$S/${M}_mac.out" 2>/dev/null | tail -n 1 | cut -c1-120 | tr '\t|' '  '); why=${why:-cook failed (rc=$rc)}
  ssh -n "$BH" "cd $BD/work-mapport/batch59/auto && { grep -v -P '^$M\tmac\t' cookfail.tsv 2>/dev/null; printf '%s\tmac\t%s\t%s\n' '$M' '$(printf %s "$why" | tr -d "'")' '$(date -u +%FT%TZ)'; } > cookfail.tsv.new && mv cookfail.tsv.new cookfail.tsv" 2>/dev/null || :
  printf '%s\tFAILED rc=%s\t\t%s\t%s\n' "$M" "$rc" "$(( $(date +%s)-t0 ))" "$(date -u +%FT%TZ)" >> "$LOG"
done
echo "mac pass done $(date -u +%FT%TZ)${FAILED:+; MAC-COOK FAILED:$FAILED}"
