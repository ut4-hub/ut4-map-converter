#!/usr/bin/env bash
# p3lane.sh <host> <slot> [run|start|stop]     Phase 3 preparation: client look pictures, drop and walk runs for the maps on phase3.list that are NOT in build.queue,
# unpublished maps first, so the reviewer finds everything ready.  One slot = one client at a time, back to back: claim (bq.py p3-claim), run the command of that
# kind from p3.conf, p3-done, next; no job left = the slot ends (the watch starts it again).  The commands are NOT guessed here: p3.conf names them
# (kind <TAB> command; variables P3_MAP P3_PAK P3_SHA P3_OUT P3_HOST P3_EVIDENCE); a kind without a command is never claimed.
#   P3_EVIDENCE = release (host-b) or looks-only (host-a: its look pictures are for the reviewer's eye, NOT release evidence; RESULT.txt says so).
# Output: <base>/work-mapport/batch59/p3prep/<Map>-<sha12>/<kind>/ (one directory per map and pak hash) with RESULT.txt (host, rc, utc, evidence).  A beat every minute; a vanished slot returns the job after 15 min.
# Env: AUTO_S, BASE, BQ, BQ_REMOTE, AUTO_P3_CONF, AUTO_HOSTS_CONF, P3_KINDS (override), P3_TIMEOUT_S (default 3600; no `timeout` on a Mac: the command's own limits apply there)
set -u
_HD="$(cd "$(dirname "${BASH_SOURCE[0]:-$0}")" && pwd)"; for _p in "$_HD" "$_HD/.." "$_HD/../.." "$_HD/../../.."; do [ -f "$_p/hostenv.sh" ] && { . "$_p/hostenv.sh"; break; }; done; type hostenv_need >/dev/null 2>&1 || { echo "$0: hostenv.sh not found next to the scripts" >&2; exit 78; }
hostenv_need ID_BATCH
HERE="$(cd "$(dirname "$(readlink -f "$0")")" && pwd)"
HOSTN="${1:?host}"; SLOT="${2:?slot}"
CONF="${AUTO_LANES_CONF:-$(hostenv_conf lanes.conf "$HERE")}"; HC="${AUTO_HOSTS_CONF:-$(hostenv_conf hosts.conf "$HERE")}"; P3C="${AUTO_P3_CONF:-$HERE/p3.conf}"
S="${AUTO_S:-/mnt/nvme/ut4/mapport/work-mapport/batch59/auto}"
BASE="${BASE:-$(grep -v '^#' "$CONF" | awk -F'\t' -v h="$HOSTN" '$2==h{print $5; exit}')}"
BQ="${BQ:-$(grep -v '^#' "$CONF" | awk -F'\t' -v h="$HOSTN" '$2==h{print $6; exit}')}"
BQ_REMOTE="${BQ_REMOTE:-/mnt/nvme/ut4/mapport/work-mapport/auto/bq.py}"
LD="$BASE/work-mapport/batch59/auto-lanes"; mkdir -p "$LD"; ID="$HOSTN-p$SLOT"
LOG="$LD/p$SLOT.log"; PIDF="$LD/p$SLOT.pid"; STOPF="$LD/p$SLOT.stop"
say() { echo "$(date -u +%FT%TZ) p3lane $ID $*" >> "$LOG"; }
bq() {
  if [ "$BQ" = local ]; then python3 "$HERE/bq.py" --state "$S" "$@"; return $?; fi
  local a="" x; for x in "$@"; do a="$a $(printf '%q' "$x")"; done
  ssh -o BatchMode=yes -o ConnectTimeout=20 "$BQ" "python3 $(printf '%q' "$BQ_REMOTE") --state $(printf '%q' "$S")$a"
}
hostcol() { grep -v '^#' "$HC" 2>/dev/null | awk -F'\t' -v h="$HOSTN" -v c="$1" '$1==h{print $c; exit}'; }
# kinds this host may run AND that p3.conf has a command for
# p3.conf: kind <TAB> command [<TAB> ID_xxx]; a line with a third column (the name of a host id variable of hosts.local.env, e.g. ID_ROOTLESS) is for that host only and wins over the plain line
cmdfor() { local k="$1" kk cc hh want cmd=""; while IFS=$'\t' read -r kk cc hh; do [ "$kk" = "$k" ] && [ -n "$cc" ] || continue
    if [ -z "$hh" ]; then [ -n "$cmd" ] || cmd="$cc"; else case "$hh" in ID_[A-Z]*) want=$(eval "echo \"\${$hh:-}\""); [ "$want" = "$HOSTN" ] && { cmd="$cc"; break; };; esac; fi
  done < <(grep -v '^#' "$P3C" 2>/dev/null); echo "$cmd"; }
kinds() { local k out=""; for k in $(echo "${P3_KINDS:-$(hostcol 5)}" | tr ',' ' '); do [ -n "$(cmdfor "$k")" ] && out="$out${out:+,}$k"; done; echo "$out"; }
case "${3:-run}" in
  start) SID=""; command -v setsid >/dev/null 2>&1 && SID=setsid
         nohup $SID bash "$0" "$HOSTN" "$SLOT" run >> "$LOG" 2>&1 < /dev/null & echo $! > "$PIDF"; echo "$ID started (pid $!)"; exit 0;;
  stop)  touch "$STOPF"; echo "$ID ends after its job"; exit 0;;
esac
echo $$ > "$PIDF"; trap 'rm -f "$PIDF"' EXIT
EVID=release; [ "${HOSTN}" = "$ID_BATCH" ] && EVID=looks-only; EVID="${P3_EVIDENCE:-$EVID}"
while :; do
  [ -f "$STOPF" ] && { say "stop file: ending"; break; }
  [ -e "$BASE/GUARD_TRIPPED" ] && { say "guard tripped: ending"; break; }
  K=$(kinds); [ -n "$K" ] || { say "no command in $P3C for this host's kinds: ending"; break; }
  line=$(bq p3-claim "$ID" "$K") || { say "no job: ending"; break; }
  IFS=$'\t' read -r MAP KIND PAK SHA <<< "$line"
  OUT="$BASE/work-mapport/batch59/p3prep/$MAP-${SHA:0:12}/$KIND"; rm -rf "$OUT"; mkdir -p "$OUT"
  CMD=$(cmdfor "$KIND")
  say "JOB $MAP $KIND sha ${SHA:0:12} evidence=$EVID"
  ( while sleep 60; do bq p3-beat "$ID" "$MAP" "$KIND" >/dev/null 2>&1 || break; done ) >/dev/null 2>&1 & BEAT=$!
  P3_BASE="$BASE" P3_HERE="$HERE" P3_MAP="$MAP" P3_PAK="$PAK" P3_SHA="$SHA" P3_OUT="$OUT" P3_HOST="$HOSTN" P3_EVIDENCE="$EVID" bash -c "$CMD" > "$OUT/run.log" 2>&1; rc=$?
  kill "$BEAT" 2>/dev/null; wait "$BEAT" 2>/dev/null
  printf 'host=%s\nkind=%s\nrc=%s\nutc=%s\nsha256=%s\nevidence=%s\n' "$HOSTN" "$KIND" "$rc" "$(date -u +%FT%TZ)" "$SHA" "$EVID" > "$OUT/RESULT.txt"
  [ "$EVID" = looks-only ] && echo "looks only: this host's run is for the reviewer's eye, not release evidence" >> "$OUT/RESULT.txt"
  bq p3-done "$ID" "$MAP" "$KIND" "$rc" "$(tail -1 "$OUT/run.log" | cut -c1-150)" >/dev/null 2>&1; say "END $MAP $KIND rc=$rc"; [ "$rc" = 79 ] && sleep "${P3_LATER_S:-120}"
done
