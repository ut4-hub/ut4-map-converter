#!/usr/bin/env bash
# preview_worker.sh <work-dir> - the batch runner of one GPU host.  Works through <work-dir>/todo.tsv
# (key <tab> map <tab> pak sha256 <tab> pak url, written by preview_step.py; re-read between maps),
# leaves out/<key>.{mp4,jpg,sha} for the publisher and exits when nothing is left.  Resumable: a map
# whose out/<key>.sha is the listed sha is done; two failures of the same pak are kept in failed.tsv
# and not tried again.  Stop: touch <work-dir>/STOP.  The client is <work-dir>/client (kept current).
set -u
HERE="$(cd "$(dirname "$0")" && pwd)"; D="$(cd "$1" && pwd)"; cd "$D" || exit 1
mkdir -p out paks logs; touch failed.tsv
exec 8>worker.lock; flock -n 8 || exit 0
sync_client() {
  while pgrep -f -- "--dir $D/client" > /dev/null; do sleep 30; done      # an installer is at work: never two, never a half client
  [ -n "$(find .client-synced -mmin -720 2>/dev/null)" ] && return 0
  XDG_DATA_HOME="$D/xdg" XDG_CONFIG_HOME="$D/xdg" bash -c 'set -o pipefail; curl -fsSL https://ut4-hub.github.io/ut4-install/install.sh | bash -s -- --line 5.9 --nightly --no-maps --dir "$0"' "$D/client" > client_sync.log 2>&1 < /dev/null && touch .client-synced
}
next() {
  local key map sha url
  while IFS=$'\t' read -r key map sha url; do
    [ "$(cat "out/$key.sha" 2>/dev/null)" = "$sha" ] && continue
    [ "$(grep -cF -- "$key	$sha	" failed.tsv)" -ge 2 ] && continue
    printf '%s\t%s\t%s\t%s\n' "$key" "$map" "$sha" "$url"; return
  done < todo.tsv
}
while [ ! -e STOP ]; do
  IFS=$'\t' read -r KEY MAP SHA URL <<<"$(next)"
  [ -n "${KEY:-}" ] || break
  sync_client || echo "$(date -u +%FT%TZ) client sync failed (client_sync.log)" >> worker.log
  [ -x client/Linux/UnrealTournament.sh ] || [ -d client/Linux/UnrealTournament/Binaries ] || { echo "$(date -u +%FT%TZ) no client" >> worker.log; sleep 300; continue; }
  echo "$KEY" > current; t0=$(date +%s); LOG="logs/$KEY.log"; PAK="paks/$KEY.pak"
  # a stalled or failed download is the network's fault, not the map's: try again later
  if ! curl -fsSL --retry 3 --speed-limit 100000 --speed-time 45 -o "$PAK" "$URL"; then
    echo "$(date -u +%FT%TZ) download failed or stalled ($KEY), again in a minute" >> worker.log; rm -f "$PAK" current; sleep 60; continue
  fi
  if echo "$SHA  $PAK" | sha256sum -c --quiet > "$LOG" 2>&1; then
    rm -f "out/$KEY.sha"
    bash "$HERE/preview_map.sh" client/Linux "$MAP" "$PAK" "out/$KEY" >> "$LOG" 2>&1; rc=$?
  else echo "FAIL: pak checksum" >> "$LOG"; rc=1; fi
  rm -f "$PAK" current; rm -rf "out/$KEY.work"
  s=$(( $(date +%s) - t0 ))
  if [ $rc = 0 ]; then echo "$SHA" > "out/$KEY.sha"; rm -f "out/$KEY".*.log; echo "$(date -u +%FT%TZ) OK $KEY ${s}s $(grep -a '^plan:' "$LOG" | tail -1)" >> worker.log
  elif [ $rc = 75 ]; then echo "$(date -u +%FT%TZ) waiting for memory ($KEY)" >> worker.log; sleep 300
  else
    why=$(grep -a '^FAIL' "$LOG" | tail -1); [ -n "$why" ] || why=$(tail -1 "$LOG" | cut -c1-200)
    printf '%s\t%s\t%s\t%s\n' "$KEY" "$SHA" "$(date -u +%FT%TZ)" "$why" >> failed.tsv
    echo "$(date -u +%FT%TZ) FAIL $KEY ${s}s $why" >> worker.log
  fi
done
