#!/usr/bin/env bash
# test_check_claims.sh <scratch dir> <batch59_check.sh>
# Offline test of the queue sharing of batch59_check.sh: no client, no GPU, no real queue, no real record.
# Builds a fake build-host tree in <scratch dir>/bd (checkq, recovered/<Map>, a ready_record.py that only logs its call),
# puts a stub ut4view.sh next to a copy of the script, and runs TWO loops (labels A and B, BH_LOCAL=1) against it.
#   TEST_B_EXTERNAL=1: loop B is started by the caller on ANOTHER host over ssh (the real topology: one loop on the build
#   host, one remote).  The test writes <scratch>/setup.done and waits for <scratch>/b.go; the caller copies
#   <scratch>/loopB/{batch59_check.sh,ut4view.sh} to the other host, starts there
#     CHECK_LABEL=B CHECK_IDLE_S=2 CLAIM_STALE_S=25 BVDROP=0 STUB_REQUEUE="ssh -n <user@this host> \"$(cat <scratch>/requeue.cmd)\"" \
#       bash batch59_check.sh <user@this host> <scratch>/bd <any dir>
#   and touches b.go.  When the queue is drained the test writes <scratch>/drained and waits for <scratch>/b.done: the
#   caller stops its loop (CHECK_STOP), copies its results.tsv to <scratch>/loopB/ and touches b.done.
# Checks: every queued map gets exactly one record; a map queued again during its check gets exactly two; a young foreign
# claim is left alone and taken over only after CLAIM_STALE_S; a claim of this label's dead predecessor is taken over at
# once; a map without a pak leaves the queue without a record; a failing record write keeps the entry queued (retried);
# no claim is left at the end.  Linux only (stat -c, flock, /proc).
set -u
S="${1:?scratch dir}"; SCRIPT="$(cd "$(dirname "${2:?script}")" && pwd)/$(basename "$2")"; N="${TEST_N:-30}"
rm -rf "$S"; mkdir -p "$S"; S="$(cd "$S" && pwd)"; BD="$S/bd"; B="$BD/work-mapport/batch59"; Q="$B/checkq"
mkdir -p "$Q" "$B/claims" "$BD/ut4-map-converter" "$BD/recovered" "$S/loopA" "$S/loopB" "$S/client"
: > "$BD/mapport_host.env"; : > "$BD/ut4-map-converter/mapport_env.sh"; : > "$BD/work-mapport/audit_hard.py"
cat > "$BD/ut4-map-converter/ready_record.py" <<'PY'
import os, sys, time
d = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
m = sys.argv[1]
if m == "T-RecFail" and not os.path.exists(d + "/recfail.once"):
    open(d + "/recfail.once", "w").close(); sys.exit(3)          # first record write of this map fails
open(d + "/records.log", "a").write("%s\t%.3f\t%s\n" % (m, time.time(), " ".join(sys.argv[2:])))
PY
NJ=0; [ -f "$(dirname "$SCRIPT")/batch59_notjudged.sh" ] && NJ=1      # the not-judged cases run when the script has its helper beside it
DF=0; [ -f "$(dirname "$SCRIPT")/batch59_score_decide.sh" ] && [ "${TEST_B_EXTERNAL:-0}" != 1 ] && DF=1   # deferred bot match: loop A runs with SCORECHECK=defer
for d in loopA loopB; do cp "$SCRIPT" "$S/$d/batch59_check.sh"; [ $NJ = 1 ] && cp "$(dirname "$SCRIPT")/batch59_notjudged.sh" "$S/$d/"; [ $DF = 1 ] && cp "$(dirname "$SCRIPT")/batch59_score_decide.sh" "$S/$d/"
cat > "$S/$d/ut4view.sh" <<'STUB'
#!/usr/bin/env bash
# stub client: a passing run of random length; T-Requeue queues itself again once, mid-check
while getopts "P:p:m:o:r:R:S:w:i:" o; do case $o in o) OUT="$OPTARG";; r) RUN="$OPTARG";; esac; done; shift $((OPTIND-1)); M="$2"
mkdir -p "$OUT/$RUN/$M"; sleep "0.$((RANDOM % 9))"
[ -n "${STUB_LOG:-}" ] && echo "$M $(hostname) $$ $(date +%s.%N)" >> "$STUB_LOG"
[ "$M" = T-Requeue ] && eval "${STUB_REQUEUE:-}"
echo "LogX: Primitives with unbuilt interactions: 0" > "$OUT/$RUN/$M/stdout.log"
# T-Oom: the client is killed by the memory cap in every run; T-Crash: it crashes before the map loads in its first two runs
if [ "$M" = T-Oom ]; then echo "[ut4view] client rc=137 oom=true wall=1s"; echo "$M: FAIL (0/1 shots, map loaded=True, crashed=True)"; exit 1; fi
if [ "$M" = T-Crash ] && [ "$(grep -c "^T-Crash " "${STUB_LOG:-/dev/null}")" -le 2 ]; then echo "[ut4view] client rc=139 oom=false wall=1s"; echo "$M: FAIL (0/1 shots, map loaded=False, crashed=True)"; exit 1; fi
echo "[ut4view] client rc=0 oom=false wall=1s"
echo '{"viewpoints":[{"name":"a","index":0,"metrics":{"dark_frac":0.01},"problems":[],"warnings":[]}]}' > "$OUT/$RUN/$M/index.json"
echo "$M: PASS (1/1 shots, map loaded=True, crashed=False)"
STUB
done
mk() { mkdir -p "$BD/recovered/$1/paks"; echo pak > "$BD/recovered/$1/paks/$1-Recovered-LinuxNoEditor.pak"; echo '[{"name":"a","loc":[0,0,0]}]' > "$BD/recovered/$1/viewpoints.json"; : > "$Q/$1"; }
for i in $(seq 1 "$N"); do mk "T-Map$i"; done
mk T-Requeue; mk T-RecFail; mk T-Young; mk T-DeadA
[ $NJ = 1 ] && { mk T-Oom; mk T-Crash; }
[ $DF = 1 ] && { for i in 1 2 3 4 5 6; do mk "FR-T$i"; done; }
: > "$Q/T-NoPak"                                                                   # queued, nothing to fetch
STALE="${TEST_STALE_S:-25}"
echo "[ -f $B/requeue.once ] || { : > $B/requeue.once; sleep 1.1; : > $Q/T-Requeue; }" > "$S/requeue.cmd"
now=$(date +%s); mkdir -p "$B/checkclaims/T-Young" "$B/checkclaims/T-DeadA"
echo "ghost 1 $now x" > "$B/checkclaims/T-Young/owner"                              # young claim of some other loop
echo "A 999999 $now x" > "$B/checkclaims/T-DeadA/owner"                             # label A's dead predecessor
run() { ( cd "$S/loop$1" && { [ $DF = 1 ] && [ $1 = A ] && export SCORECHECK=defer; true; } && CHECK_LABEL=$1 BH_LOCAL=1 CHECK_IDLE_S=2 CLAIM_STALE_S=$STALE STUB_REQUEUE="$(cat "$S/requeue.cmd")" STUB_LOG="$S/stub.log" BVDROP=0 exec bash batch59_check.sh local "$BD" "$S/client" > loop.out 2>&1 ) & }
if [ "${TEST_B_EXTERNAL:-0}" = 1 ]; then : > "$S/setup.done"; t0=$(date +%s); while [ ! -f "$S/b.go" ] && [ $(( $(date +%s) - t0 )) -lt 120 ]; do sleep 1; done; [ -f "$S/b.go" ] || { echo "FAIL: no external loop B"; exit 1; }; fi
run A; [ "${TEST_B_EXTERNAL:-0}" = 1 ] || run B
# the young foreign claim must survive its first STALE seconds
w=$((now + STALE - 8 - $(date +%s))); [ $w -gt 0 ] && sleep $w
if [ $(date +%s) -lt $((now + STALE - 2)) ]; then young_early=$(grep -c "^T-Young	" "$BD/records.log" 2>/dev/null); else young_early=late; fi
t0=$(date +%s); while [ -n "$(ls "$Q")$(ls "$B/scoreq" 2>/dev/null)" ] && [ $(( $(date +%s) - t0 )) -lt 180 ]; do sleep 2; done; sleep 3
touch "$S/loopA/CHECK_STOP" "$S/loopB/CHECK_STOP"
if [ "${TEST_B_EXTERNAL:-0}" = 1 ]; then : > "$S/drained"; t0=$(date +%s); while [ ! -f "$S/b.done" ] && [ $(( $(date +%s) - t0 )) -lt 120 ]; do sleep 1; done; fi
wait; sleep 3
fail=0; say() { echo "FAIL: $*"; fail=1; }
[ -z "$(ls "$Q")" ] || say "queue not drained: $(ls "$Q" | tr '\n' ' ')"
[ -z "$(ls "$B/checkclaims" | grep -v takeover.log)" ] || say "claims left: $(ls "$B/checkclaims" | tr '\n' ' ')"
for i in $(seq 1 "$N"); do c=$(grep -c "^T-Map$i	" "$BD/records.log"); [ "$c" = 1 ] || say "T-Map$i has $c records"; done
c=$(grep -c "^T-Requeue	" "$BD/records.log"); [ "$c" = 2 ] || say "T-Requeue has $c records (queued again during its check: 2 expected)"
c=$(grep -c "^T-RecFail	" "$BD/records.log"); [ "$c" = 1 ] || say "T-RecFail has $c records (first write fails, retried: 1 expected)"
c=$(grep -c "^T-NoPak	" "$BD/records.log"); [ "$c" = 0 ] || say "T-NoPak has a record"
[ "${young_early:-0}" = 0 ] || say "T-Young was checked while its foreign claim was young (or the test looked too late: $young_early)"
c=$(grep -c "^T-Young	" "$BD/records.log"); [ "$c" = 1 ] || say "T-Young has $c records after the claim went stale"
grep -q "takes over the claim of T-Young (ghost pid 1 since $now): older than" "$B/checkclaims/takeover.log" || say "no takeover line for T-Young"
grep -q "^.* A pid [0-9]* takes over the claim of T-DeadA .*is gone" "$B/checkclaims/takeover.log" || say "T-DeadA not taken over by A as a dead predecessor"
grep -q "B pid [0-9]* takes over the claim of T-DeadA" "$B/checkclaims/takeover.log" && say "B took over A's young claim"
a=$(awk -F'\t' '$12 == "A"' "$S/loopA/results.tsv" | wc -l); b=$(awk -F'\t' '$12 == "B"' "$S/loopB/results.tsv" | wc -l)   # label = column 12 (13 = bot match)
[ "$a" -ge 1 ] && [ "$b" -ge 1 ] || say "one loop did nothing (A=$a B=$b)"
# deferred bot match (loop A: SCORECHECK=defer, loop B: 1): a FR- map that A passed is pending "awaiting the bot match" and
# goes through batch59/scoreq to B, whose record is the ready one; a map B took first has one record; A never makes one ready
if [ $DF = 1 ]; then nd=0
  for i in 1 2 3 4 5 6; do m="FR-T$i"; c=$(grep -c "^$m	" "$BD/records.log"); l=$(grep "^$m	" "$BD/records.log" | tail -1)
    case "$c" in 1|2) ;; *) say "$m has $c records (1 or 2 expected)";; esac
    echo "$l" | grep -q -- "--from-checker.*checked with client .* on B" || say "$m: last record is not B's ready one: $(echo "$l" | cut -f3 | cut -c1-140)"
    [ "$c" = 2 ] && { nd=$((nd+1)); grep "^$m	" "$BD/records.log" | head -1 | grep -q -- "--hold check passed on A .*awaiting the bot match" || say "$m: first record is not A's deferral"; }
    grep "^$m	" "$BD/records.log" | grep -- "--from-checker" | grep -q "on A" && say "$m was made ready by the deferring loop"
  done
  [ -z "$(ls "$B/scoreq" 2>/dev/null)" ] || say "scoreq not drained: $(ls "$B/scoreq" | tr '\n' ' ')"
  echo "deferred through scoreq: $nd of 6"
fi
# not judged: T-Oom = 2 results lines "NOTJUDGED client-oom" without a record, the 3rd run makes it pending with the reason;
# T-Crash = 1 line "NOTJUDGED client-crash" (after the in-check retry: 2 client runs), then a normal check; counts cleared
xr=0; xc=0
if [ $NJ = 1 ]; then xr=3; xc=4
  c=$(grep -c "^T-Oom	" "$BD/records.log"); [ "$c" = 1 ] || say "T-Oom has $c records (1 expected: pending after 3 not-judged runs)"
  grep "^T-Oom	" "$BD/records.log" | grep -q -- "--hold client killed for memory during the check, 3 times in a row (not a map verdict)" || say "T-Oom record is not the not-a-map-verdict hold: $(grep "^T-Oom	" "$BD/records.log" | cut -f3 | cut -c1-120)"
  grep "^T-Oom	" "$BD/records.log" | grep -q -- "--fail\|--from-checker\|--checked" && say "T-Oom was failed or passed"
  c=$(cat "$S"/loop?/results.tsv | awk -F'\t' '$1 == "T-Oom" && $8 == "NOTJUDGED client-oom"' | wc -l); [ "$c" = 2 ] || say "T-Oom has $c NOTJUDGED client-oom results lines (2 expected)"
  c=$(cat "$S"/loop?/results.tsv | awk -F'\t' '$1 == "T-Crash" && $8 == "NOTJUDGED client-crash"' | wc -l); [ "$c" = 1 ] || say "T-Crash has $c NOTJUDGED client-crash results lines (1 expected)"
  c=$(grep -c "^T-Crash	" "$BD/records.log"); [ "$c" = 1 ] || say "T-Crash has $c records (1 expected, from its second check)"
  grep "^T-Crash	" "$BD/records.log" | grep -q -- "--fail" && say "T-Crash was failed"
  [ -z "$(ls "$B/checknotjudged" 2>/dev/null)" ] || say "not-judged counts left: $(ls "$B/checknotjudged" | tr '\n' ' ')"
fi
tot=$(grep -c . "$BD/records.log"); [ $((a + b)) = $((tot + 1 + xr)) ] || say "results lines A+B=$((a + b)) vs records $tot + 1 failed write + $xr not judged"
# the stub ran once per record (+1 for the failed write): no map was ever in two clients
if [ "${TEST_B_EXTERNAL:-0}" != 1 ]; then r=$(grep -c . "$S/stub.log"); [ "$r" = $((tot + 1 + xc)) ] || say "client runs $r vs records $tot + 1 + $xc not judged"; fi
echo "records=$tot loopA=$a loopB=$b young_early=$young_early; takeover.log:"; cat "$B/checkclaims/takeover.log"
[ $fail = 0 ] && echo "CLAIM TEST OK" || echo "CLAIM TEST FAILED"
exit $fail
