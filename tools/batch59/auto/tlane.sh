#!/usr/bin/env bash
# tlane.sh <host> <slot>      One headless-test slot on a host that is not host-c (host-d, host-e, ...): claim ONE test from S/test.queue (bq.py test-claim: the map's
# current pak, no verdict yet, nobody else on it, not just pushed to host-c's runner), run the standard headless set on it with the SAME runner as host-c
# (tools/gametest/headless_daemon.py --once, a private home, --jobs 1), send its routing lines back (bq.py test-done: S/pull/remote_*.tsv, read by route.py),
# next.  No test = the slot ends (the watch starts it again when one is waiting).  Needs no GPU; about 0.3 GB and one CPU.
#   - TESTS_PAUSED (written by the health guard's soft stage, younger than 10 min), GUARD_TRIPPED, or <LD>/t<slot>.stop: no new test.
#   - every minute a test-beat; a slot that vanishes (host down, process gone) stops beating: after 15 minutes the test is free again.
#   - an infrastructure problem (no gametest tools, no image, no pak copy, no routing line) = bq.py test-fail: after 2 of those host-c's runner keeps the test.
# Env: AUTO_S, BASE (default: from lanes.conf), BQ (local | user@host-a), BQ_REMOTE, GAMETEST (dir with headless_daemon.py), HL_IMAGE (docker image), TLANE_SECS (per run, default 600),
#      TLANE_CMD (test hook: replaces the daemon command; it must leave routing lines in $HOME_DIR/routing).
set -u
_HD="$(cd "$(dirname "${BASH_SOURCE[0]:-$0}")" && pwd)"; for _p in "$_HD" "$_HD/.." "$_HD/../.." "$_HD/../../.."; do [ -f "$_p/hostenv.sh" ] && { . "$_p/hostenv.sh"; break; }; done; type hostenv_need >/dev/null 2>&1 || { echo "$0: hostenv.sh not found next to the scripts" >&2; exit 78; }
hostenv_need ID_BATCH
HERE="$(cd "$(dirname "$(readlink -f "$0")")" && pwd)"
HOSTN="${1:?host}"; SLOT="${2:?slot}"
CONF="${AUTO_LANES_CONF:-$(hostenv_conf lanes.conf "$HERE")}"
S="${AUTO_S:-/mnt/nvme/ut4/mapport/work-mapport/batch59/auto}"
BASE="${BASE:-$(grep -v '^#' "$CONF" | awk -F'\t' -v h="$HOSTN" '$2==h{print $5; exit}')}"
BQ="${BQ:-$(grep -v '^#' "$CONF" | awk -F'\t' -v h="$HOSTN" '$2==h{print $6; exit}')}"
BQ_REMOTE="${BQ_REMOTE:-/mnt/nvme/ut4/mapport/work-mapport/auto/bq.py}"
GAMETEST="${GAMETEST:-$BASE/gametest/tools/gametest}"
HL_IMAGE="${HL_IMAGE:-$(head -n 1 "$BASE/gametest/IMAGE" 2>/dev/null)}"      # the server image this host tests with; no file = the runner's default
LD="$BASE/work-mapport/batch59/auto-lanes"; mkdir -p "$LD"; ID="$HOSTN-t$SLOT"
LOG="$LD/t$SLOT.log"; PIDF="$LD/t$SLOT.pid"; STOPF="$LD/t$SLOT.stop"
say() { echo "$(date -u +%FT%TZ) tlane $ID $*" >> "$LOG"; }
bq() {
  if [ "$BQ" = local ]; then python3 "$HERE/bq.py" --state "$S" "$@"; return $?; fi
  local a="" x; for x in "$@"; do a="$a $(printf '%q' "$x")"; done
  ssh -o BatchMode=yes -o ConnectTimeout=20 "$BQ" "python3 $(printf '%q' "$BQ_REMOTE") --state $(printf '%q' "$S")$a"
}
case "${3:-run}" in
  start) SID=""; command -v setsid >/dev/null 2>&1 && SID=setsid
         nohup $SID bash "$0" "$HOSTN" "$SLOT" run >> "$LOG" 2>&1 < /dev/null & echo $! > "$PIDF"; echo "$ID started (pid $!)"; exit 0;;
  stop)  touch "$STOPF"; echo "$ID ends after its test"; exit 0;;
esac
echo $$ > "$PIDF"; trap 'rm -f "$PIDF"' EXIT
paused() { local t; t=$(cat "$BASE/TESTS_PAUSED" 2>/dev/null || echo 0); [ $(( $(date +%s) - t )) -lt 600 ] || [ -e "$BASE/GUARD_TRIPPED" ] || [ -f "$STOPF" ]; }
while :; do
  paused && { say "paused or stopped: ending"; break; }
  # the tools first: a host without them claims nothing (a missing tool is not a failed test) and raises one alert
  if [ -z "${TLANE_CMD:-}" ] && [ ! -f "$GAMETEST/headless_daemon.py" ]; then
    say "no $GAMETEST/headless_daemon.py: no test is claimed, ending"; bq alert "tests-tools-$HOSTN" "$HOSTN: no $GAMETEST/headless_daemon.py; its test slots claim nothing until the gametest tools are installed there" >/dev/null 2>&1; break
  fi
  bq alert-clear "tests-tools-$HOSTN" >/dev/null 2>&1
  line=$(bq test-claim "$ID") || { say "no test waits: ending"; break; }
  IFS=$'\t' read -r MAP PAK SHA COMMIT <<< "$line"
  say "TEST $MAP sha ${SHA:0:12} (pak $PAK)"
  HOME_DIR="$BASE/work-mapport/batch59/auto-tests/$ID"; rm -rf "$HOME_DIR"; mkdir -p "$HOME_DIR/inbox" "$HOME_DIR/queue"
  fail() { say "FAIL $MAP: $*"; bq test-fail "$ID" "$MAP" "$SHA" "$*" >/dev/null 2>&1; rm -rf "$HOME_DIR"; }
  if [ "$BQ" = local ]; then cp -f "$PAK" "$HOME_DIR/inbox/$MAP-${SHA:0:12}.pak" || { fail "cannot copy the pak"; continue; }
  else scp -q -o BatchMode=yes -o ConnectTimeout=20 "$BQ:$PAK" "$HOME_DIR/inbox/$MAP-${SHA:0:12}.pak" || { fail "cannot copy the pak from $BQ"; continue; }; fi
  [ "$(sha256sum "$HOME_DIR/inbox/$MAP-${SHA:0:12}.pak" | cut -d' ' -f1)" = "$SHA" ] || { fail "pak sha256 differs after the copy"; continue; }
  printf '{"map":"%s","pak":"%s","sha256":"%s","converter":"%s","src":"%s","ts":"%s","prio":0}\n' "$MAP" "$HOME_DIR/inbox/$MAP-${SHA:0:12}.pak" "$SHA" "$COMMIT" "$ID_BATCH:$PAK" "$(date -u +%FT%TZ)" > "$HOME_DIR/queue/queue.jsonl"
  bq test-beat "$ID" "$MAP" "$SHA" >/dev/null 2>&1 || { say "LOST $MAP: the claim was dropped (someone else has the pak)"; rm -rf "$HOME_DIR"; continue; }
  ( while sleep 60; do bq test-beat "$ID" "$MAP" "$SHA" >/dev/null 2>&1 || break; done ) >/dev/null 2>&1 & BEAT=$!
  if [ -n "${TLANE_CMD:-}" ]; then HOME_DIR="$HOME_DIR" MAP="$MAP" SHA="$SHA" bash -c "$TLANE_CMD" >> "$LOG" 2>&1; rc=$?
  else
    ( cd "$GAMETEST" && python3 headless_daemon.py --home "$HOME_DIR" --once --jobs 1 ${HL_IMAGE:+--image "$HL_IMAGE"} --secs "${TLANE_SECS:-600}" ) >> "$LOG" 2>&1; rc=$?
  fi
  kill "$BEAT" 2>/dev/null; wait "$BEAT" 2>/dev/null
  js=$(python3 - "$HOME_DIR" "$MAP" "$SHA" <<'PY'
import json, os, sys
h, m, sha = sys.argv[1:4]
def rows(rel, n):
    p = os.path.join(h, rel)
    try:
        return [l.rstrip("\n").split("\t") for l in open(p) if l.strip() and not l.startswith("#")]
    except OSError:
        return []
p3 = [r for r in rows("routing/phase3.tsv", 5) if r[:2] == [m, sha]]
tr = [r for r in rows("routing/trouble.tsv", 6) if r[:2] == [m, sha]]
hl = [r for r in rows("headless.tsv", 1) if m in r[:1]]
print(json.dumps({"phase3": p3, "trouble": tr, "headless": hl}) if p3 or tr else "")
PY
)
  [ -n "$js" ] || { fail "the runner left no routing line (rc=$rc)"; continue; }
  if printf '%s' "$js" | bq test-done "$ID" "$MAP" "$SHA" >/dev/null 2>&1; then say "DONE $MAP: $(printf '%s' "$js" | cut -c1-120)"; else fail "test-done was refused"; continue; fi
  mkdir -p "$BASE/work-mapport/batch59/auto-tests/logs/$MAP-${SHA:0:12}" && cp -r "$HOME_DIR/res" "$BASE/work-mapport/batch59/auto-tests/logs/$MAP-${SHA:0:12}/" 2>/dev/null; rm -rf "$HOME_DIR"
done
