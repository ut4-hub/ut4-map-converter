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
# the second and further slots of a host (hosts.conf p3_slots > 1): their own client lock file (a client of slot 1 does not hold them back), their own container cap (H_<host>_P3MEM2, default 12g) and a start only when
# cap + P3_SLOT_KEEP_G (6) GB are available (checked before each claim).  The maps never meet: a map is claimed by one slot (bq p3-claim); containers are named by run and map.
if [ "$SLOT" -ge 2 ]; then
  export UT4_CLIENT_LOCK="${UT4_CLIENT_LOCK:-/tmp/ut4-client-p$SLOT.lock}"; export P3R_MEM="${P3R_MEM:-$(hostenv_var "$HOSTN" P3MEM2)}"; P3R_MEM="${P3R_MEM:-12g}"; export P3R_MEM
fi
slot_mem_wait() {   # slot >= 2: no claim while MemAvailable < cap + keep; the lane waits (a beat every minute is not needed: it holds no job)
  [ "$SLOT" -ge 2 ] || return 0
  local cap av; cap="${P3R_MEM%g}"; cap="${cap%%[!0-9]*}"; av="${P3_MEMAVAIL_G:-$(awk '/MemAvailable/{print int($2/1048576)}' /proc/meminfo 2>/dev/null || echo 99)}"
  [ "${av:-99}" -ge $(( ${cap:-12} + ${P3_SLOT_KEEP_G:-6} )) ] && return 0
  [ -n "${_SMW:-}" ] || say "waits for memory: ${av} GB available, the cap ${cap:-12} + keep ${P3_SLOT_KEEP_G:-6} GB needed"; _SMW=1; return 1
}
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
[ -n "${P3_ALL:-}" ] || P3_ALL="$(hostenv_var "$HOSTN" P3ALL)"; export P3_ALL      # H_<id>_P3ALL=1 in the local host file: this host claims all kinds of a map at once
# the lane runs the scripts it started with: when an installer swaps p3lane.sh / p3.conf / p3cmds*.sh under a running lane (2026-12-26 06:40Z: the old lane code with the new p3.conf failed the whole queue
# in two minutes), it ends after its job and watch.sh starts it again with the new files
sig() { cat "$0" "$P3C" "$HERE"/p3cmds*.sh 2>/dev/null | md5sum | cut -c1-12; }; SIG0=$(sig); FASTF=0
EVID=release; [ "${HOSTN}" = "$ID_BATCH" ] && EVID=looks-only; EVID="${P3_EVIDENCE:-$EVID}"
# self-test before the first claim (p3cmds_all.sh P3_SELFTEST=1): a missing tool, client or graphics device must not burn jobs
K0=$(kinds); C0=$(cmdfor "${K0%%,*}"); INFRAF=0
case "$C0" in *p3cmds_all.sh*) st=$(P3_SELFTEST=1 P3_BASE="$BASE" P3_HERE="$HERE" P3_HOST="$HOSTN" bash -c "$C0" 2>&1 | tail -1); [ "${PIPESTATUS[0]}" = 0 ] || true
    case "$st" in SELFTEST\ ok*) say "$st";; *) say "self-test failed, the lane does not start: $st"; bq alert "p3lane-$ID" "$ID does not start: $st" >/dev/null 2>&1; exit 0;; esac; bq alert-clear "p3lane-$ID" >/dev/null 2>&1;; esac
while :; do
  [ -f "$STOPF" ] && { say "stop file: ending"; break; }
  [ -e "$BASE/GUARD_TRIPPED" ] && { say "guard tripped: ending"; break; }
  [ "$(sig)" = "$SIG0" ] || { say "p3lane.sh / p3.conf / p3cmds*.sh were replaced: ending, watch.sh starts the lane again with the new files"; break; }
  K=$(kinds); [ -n "$K" ] || { say "no command in $P3C for this host's kinds: ending"; break; }
  if ! slot_mem_wait; then sleep "${P3_SLOT_WAIT_S:-60}"; continue; fi; _SMW=""
  # the queue's priority list (named maps first) for this host's client lock queue (client_queue.sh reads <lock>.first), refreshed at every claim; a failed copy keeps the old list
  { if [ "$BQ" = local ]; then cat "$S/p3first.list"; else ssh -o BatchMode=yes -o ConnectTimeout=20 "$BQ" "cat $(printf '%q' "$S")/p3first.list"; fi > "${UT4_CLIENT_LOCK:-/tmp/ut4-client.lock}.first.new" && mv -f "${UT4_CLIENT_LOCK:-/tmp/ut4-client.lock}.first.new" "${UT4_CLIENT_LOCK:-/tmp/ut4-client.lock}.first"; } 2>/dev/null || true
  line=$(bq p3-claim "$ID" "$K" ${P3_ALL:+--all-kinds}) || { say "no job: ending"; break; }
  IFS=$'\t' read -r MAP KINDS PAK SHA <<< "$line"
  # several kinds of one map claimed at once (P3_ALL=1, p3-claim --all-kinds): ONE command ("all" in p3.conf) does them in one client start and writes <P3_OUT>/<kind>.rc per kind
  # (a kind without a .rc file gets the command's own rc); each kind has its own result directory, beat and p3-done
  KIND="${KINDS%%,*}"; MULTI=0; case "$KINDS" in *,*) MULTI=1; KIND=all;; esac
  BASEOUT="$BASE/work-mapport/batch59/p3prep/$MAP-${SHA:0:12}"; OUT="$BASEOUT/$KIND"; rm -rf "$OUT"; mkdir -p "$OUT"
  [ "$MULTI" = 1 ] && for k in ${KINDS//,/ }; do rm -rf "$BASEOUT/$k"; mkdir -p "$BASEOUT/$k"; done
  CMD=$(cmdfor "$KIND")
  if [ -z "$CMD" ]; then   # no combined command on this host: the kinds go back (not a try), and the lane ends
    for k in ${KINDS//,/ }; do bq p3-done "$ID" "$MAP" "$k" 79 "no all command: later" >/dev/null 2>&1; done; say "no 'all' command in $P3C: ending"; break; fi
  say "JOB $MAP $KINDS sha ${SHA:0:12} evidence=$EVID"
  ( while sleep 60; do for k in ${KINDS//,/ }; do bq p3-beat "$ID" "$MAP" "$k" >/dev/null 2>&1 || exit 0; done; done ) >/dev/null 2>&1 & BEAT=$!
  T0=$(date +%s)
  P3_BASE="$BASE" P3_HERE="$HERE" P3_MAP="$MAP" P3_PAK="$PAK" P3_SHA="$SHA" P3_OUT="$OUT" P3_KINDS_CLAIMED="$KINDS" P3_HOST="$HOSTN" P3_EVIDENCE="$EVID" bash -c "$CMD" > "$OUT/run.log" 2>&1; rc=$?
  kill "$BEAT" 2>/dev/null; wait "$BEAT" 2>/dev/null
  FAST=0; [ $(( $(date +%s) - T0 )) -lt "${P3_FAST_S:-30}" ] && [ "$rc" != 0 ] && [ "$rc" != 78 ] && [ "$rc" != 79 ] && [ "$rc" != 76 ] && [ "$rc" != 77 ] && [ "$rc" != 74 ] && FAST=1; case "$rc" in 2|126|127) FAST=1;; esac   # a client job cannot fail for a real reason in under 30 s
  for k in ${KINDS//,/ }; do
    KO="$BASEOUT/$k"; krc=$rc; [ "$MULTI" = 1 ] && { cp "$OUT/run.log" "$KO/run.log" 2>/dev/null; krc=$(cat "$OUT/$k.rc" 2>/dev/null || echo "$rc"); }
    printf 'host=%s\nkind=%s\nrc=%s\nutc=%s\nsha256=%s\nevidence=%s\n' "$HOSTN" "$k" "$krc" "$(date -u +%FT%TZ)" "$SHA" "$EVID" > "$KO/RESULT.txt"
    [ "$EVID" = looks-only ] && echo "looks only: this host's run is for the reviewer's eye, not release evidence" >> "$KO/RESULT.txt"
    NOTE="$(tail -1 "$OUT/run.log" | cut -c1-150)"; [ "$FAST" = 1 ] && [ "$krc" != 0 ] && [ "$krc" != 78 ] && { krc=79; NOTE="fast failure (rc=$rc in under ${P3_FAST_S:-30} s, try not counted): $NOTE"; }
    bq p3-done "$ID" "$MAP" "$k" "$krc" "$NOTE" >/dev/null 2>&1; say "END $MAP $k rc=$krc"; [ "$krc" = 79 ] && [ "$FAST" = 0 ] && sleep "${P3_LATER_S:-120}"
  done
  INFRA=0; case "$rc" in 2|126|127) INFRA=1;; esac
  if [ "$INFRA" = 1 ]; then INFRAF=$((INFRAF+1)); else INFRAF=0; fi
  if [ "$INFRAF" -ge 2 ]; then say "2 jobs in a row ended with a missing tool (rc=$rc): the lane stops, the jobs went back without a try"; bq alert "p3lane-$ID" "$ID stopped: 2 jobs in a row ended rc=$rc ($(tail -1 "$OUT/run.log" | cut -c1-100)); jobs went back, no try counted" >/dev/null 2>&1; bq event "P3-LANE-STOP $ID: 2 jobs in a row rc=$rc (tool missing)" >/dev/null 2>&1; touch "$STOPF"; break; fi
  if [ "$FAST" = 1 ]; then FASTF=$((FASTF+1)); else FASTF=0; fi
  if [ "$FASTF" -ge 3 ]; then say "3 jobs in a row failed in under ${P3_FAST_S:-30} s: the lane stops, the jobs went back without a try"; bq event "P3-LANE-STOP $ID: 3 jobs in a row failed in under ${P3_FAST_S:-30} s (last $MAP rc=$rc); jobs back in the queue, no try counted" >/dev/null 2>&1; bq alert "p3lane-$ID" "$ID STOPPED: 3 jobs in a row failed in under ${P3_FAST_S:-30} s (last $MAP rc=$rc: $(tail -1 "$OUT/run.log" | cut -c1-100)); jobs went back with a cool-down; rm the p1.stop file to start it again" >/dev/null 2>&1; touch "$STOPF"; break; fi
done
