#!/usr/bin/env bash
# watch.sh <host name> [once]     one per host, single instance by lock.  Every minute:
#   - mounts: while the host's mapport_mounts.sh fails (after a reboot) no lane is started; the check repeats every minute
#   - lanes of this host (lanes.conf): the first starts when the queue has a job this host can take; more up to hosts.conf max by measurement (10 min < 80 % busy, memory rule), one ends after its job above 95 %
#   - stale claims: bq.py release-stale (heartbeats + container + log times; a live build is never touched, only the queue row is released)
#   - host-a (WATCH_SYNC=1): keeps sync_tests.py (push to / pull from the test runner) running;  WATCH_STATUS=1: status.py every 10 minutes
#   - every host: status.py --check, a stale STATUS.md becomes S/alerts/status-stale
# Nothing is killed here, ever.  Log: <base>/work-mapport/batch59/auto-lanes/watch.log.
# AFTER A REBOOT the watch has to be started again.  Least invasive way per host (proposal; nothing here installs it): a line in the pick user's own crontab,
#   @reboot cd <base> && nohup bash ut4-map-converter/tools/batch59/auto/watch.sh <host> >> work-mapport/batch59/auto-lanes/watch.out 2>&1 &
# (host-a: WATCH_SYNC=1 WATCH_STATUS=1 in front).  The watch waits for the mounts, then starts the lanes the queue needs.  No system service, no root.
set -u
_HD="$(cd "$(dirname "${BASH_SOURCE[0]:-$0}")" && pwd)"; for _p in "$_HD" "$_HD/.." "$_HD/../.." "$_HD/../../.."; do [ -f "$_p/hostenv.sh" ] && { . "$_p/hostenv.sh"; break; }; done; type hostenv_need >/dev/null 2>&1 || { echo "$0: hostenv.sh not found next to the scripts" >&2; exit 78; }
hostenv_need 
HERE="$(cd "$(dirname "$(readlink -f "$0")")" && pwd)"
HOSTN="${1:?host name}"; MODE="${2:-loop}"
CONF="${AUTO_LANES_CONF:-$(hostenv_conf lanes.conf "$HERE")}"
S="${AUTO_S:-/mnt/nvme/ut4/mapport/work-mapport/batch59/auto}"
BASE="${WATCH_BASE:-$(grep -v '^#' "$CONF" | awk -F'\t' -v h="$HOSTN" '$2==h{print $5; exit}')}"
BQ="${WATCH_BQ:-$(grep -v '^#' "$CONF" | awk -F'\t' -v h="$HOSTN" '$2==h{print $6; exit}')}"
BQ_REMOTE="${BQ_REMOTE:-/mnt/nvme/ut4/mapport/work-mapport/auto/bq.py}"
LD="$BASE/work-mapport/batch59/auto-lanes"; mkdir -p "$LD"; LOG="$LD/watch.log"
say() { echo "$(date -u +%FT%TZ) watch $HOSTN $*" >> "$LOG"; }
if command -v flock >/dev/null 2>&1; then exec 8> "$LD/watch.lock"; flock -n 8 || { echo "watch for $HOSTN runs already"; exit 0; }
else mkdir "$LD/watch.lockdir" 2>/dev/null || { echo "watch for $HOSTN runs already (lock dir)"; exit 0; }; trap 'rmdir "$LD/watch.lockdir" 2>/dev/null' EXIT; fi      # no flock (a Mac in the tests)
# whatever is started here must not inherit fd 8 (8>&-): a lane kept the lock, and a stopped watch could not be started again while that lane built (2026-12-25)
echo $$ > "$LD/watch.pid"
bq() {
  if [ "$BQ" = local ]; then python3 "$HERE/bq.py" --state "$S" "$@"; return $?; fi
  local a="" x; for x in "$@"; do a="$a $(printf '%q' "$x")"; done
  ssh -o BatchMode=yes -o ConnectTimeout=20 "$BQ" "python3 $(printf '%q' "$BQ_REMOTE") --state $(printf '%q' "$S")$a"
}
alive() { local p; p=$(cat "$1" 2>/dev/null); [ -n "$p" ] && kill -0 "$p" 2>/dev/null; }
running_n() { local n=0 lane h; while IFS=$'\t' read -r lane h _; do [ "$h" = "$HOSTN" ] && alive "$LD/$lane.pid" && n=$((n+1)); done < <(grep -v '^#' "$CONF"); echo $n; }
# lanes of this host: the first one starts whenever a job waits; more lanes (up to hosts.conf max) only by measurement (bq.py scale: 10 minutes below 80 % busy,
# memory rule holds); above 95 % busy for 10 minutes the newest lane gets the stop file and ends after its job (a scale-down stop is cleared again by a later
# scale-up; a guard or hand stop stays).  A lane that died and is not stopped is restarted as before while it is the first one.  Nothing is killed.
MAXL="${WATCH_MAX_LANES:-$(grep -v '^#' "${AUTO_HOSTS_CONF:-$(hostenv_conf hosts.conf "$HERE")}" 2>/dev/null | awk -F'\t' -v h="$HOSTN" '$1==h{print $2; exit}')}"; MAXL="${MAXL:-1}"
scale_lanes() {
  local run lane h last first="" newest="" x dec act why
  run=$(running_n); last=$(cat "$LD/scale.last" 2>/dev/null || echo 0)
  local extra; extra=$(grep -v '^#' "$CONF" | awk -F'\t' -v h="$HOSTN" '$2==h{print $11; exit}' | tr ';' '\n')
  local step bake res ram; step=$(echo "$extra" | sed -n 's/^STEP_MEM=//p'); bake=$(echo "$extra" | sed -n 's/^BAKE_MEM=//p'); res=$(echo "$extra" | sed -n 's/^RESERVE_GB=//p')
  ram=$(awk '/MemTotal/{print int($2/1048576)}' /proc/meminfo 2>/dev/null || echo 0)
  dec=$(bq scale "$HOSTN" "$MAXL" "$run" "$last" --ram "${AUTO_RAM_GB:-$ram}" --step "${step:-10g}" --bake "${bake:-16g}" --reserve "${res:-6}" 2>/dev/null) || return 0
  act="${dec%% *}"; why="${dec#* }"
  case "$act" in
    up)
      # a host with a client slot (hosts.conf p3 slots + kinds): while passed maps wait for it, no ADDITIONAL builder lane starts (the first lane always runs); the client waits for memory
      # budget and the bake lock, and a second builder would take both (host-d, 2026-12-26)
      if [ "$run" -ge 1 ] && [ "$P3SL" -gt 0 ] && [ "$(hcol 5)" != "-" ] && bq wants-p3 "$(hcol 5)" >/dev/null 2>&1; then say "scale up held ($why): client jobs wait for this host"; return 0; fi
      while IFS=$'\t' read -r lane h _; do
        [ "$h" = "$HOSTN" ] || continue; alive "$LD/$lane.pid" && continue
        if [ -f "$LD/$lane.stop" ]; then [ "$(cat "$LD/$lane.stopwhy" 2>/dev/null)" = scale ] || continue; rm -f "$LD/$lane.stop" "$LD/$lane.stopwhy"; fi
        first="$lane"; break
      done < <(grep -v '^#' "$CONF")
      [ -n "$first" ] || return 0
      say "scale up ($why): starting $first"; date +%s > "$LD/scale.last"; AUTO_S="$S" bash "$HERE/lane.sh" "$first" start >> "$LOG" 2>&1 8>&-;;
    down)
      while IFS=$'\t' read -r lane h _; do [ "$h" = "$HOSTN" ] && alive "$LD/$lane.pid" && [ ! -f "$LD/$lane.stop" ] && newest="$lane"; done < <(grep -v '^#' "$CONF")
      [ -n "$newest" ] || return 0
      say "scale down ($why): $newest ends after its job"; date +%s > "$LD/scale.last"; echo scale > "$LD/$newest.stopwhy"; touch "$LD/$newest.stop";;
  esac
}
# headless test slots (hosts.conf column 3): after the builds, free CPUs run tests (tlane.sh).  One more slot per minute while a test waits, the host below 80 % busy
# (its last report), RAM available >= reserve + 1 GB per slot, no guard trip and no TESTS_PAUSED (the guard's soft stage) younger than 10 minutes.
TESTSL="${WATCH_TEST_SLOTS:-$(grep -v '^#' "${AUTO_HOSTS_CONF:-$(hostenv_conf hosts.conf "$HERE")}" 2>/dev/null | awk -F'\t' -v h="$HOSTN" '$1==h{print $3; exit}')}"; TESTSL="${TESTSL:-0}"
test_slots() {
  [ "$TESTSL" -gt 0 ] || return 0
  local n=0 i free_slot="" t cpu avail res
  for i in $(seq 1 "$TESTSL"); do if alive "$LD/t$i.pid"; then n=$((n+1)); elif [ -z "$free_slot" ] && [ ! -f "$LD/t$i.stop" ]; then free_slot=$i; fi; done
  [ -n "$free_slot" ] || return 0
  [ -e "$BASE/GUARD_TRIPPED" ] && return 0
  [ -f "${GAMETEST:-$BASE/gametest/tools/gametest}/headless_daemon.py" ] || return 0        # no gametest tools on this host: no slot (the test lane raises the alert)
  t=$(cat "$BASE/TESTS_PAUSED" 2>/dev/null || echo 0); [ $(( $(date +%s) - t )) -lt 600 ] && return 0
  bq wants-test >/dev/null 2>&1 || return 0
  cpu=$(cat "$LD/cpu.last" 2>/dev/null || echo 0); [ "${cpu%.*}" -lt 80 ] || return 0
  res=$(grep -v '^#' "$CONF" | awk -F'\t' -v h="$HOSTN" '$2==h{print $11; exit}' | tr ';' '\n' | sed -n 's/^RESERVE_GB=//p'); res="${res:-4}"
  avail=$(awk '/MemAvailable/{print int($2/1048576)}' /proc/meminfo 2>/dev/null || echo 99)
  [ "$avail" -ge $(( res + 1 + n )) ] || return 0
  say "a test waits: starting test slot $free_slot ($n running, cpu ${cpu}%, ${avail} GB available)"
  AUTO_S="$S" BQ="$BQ" BASE="$BASE" bash "$HERE/tlane.sh" "$HOSTN" "$free_slot" start >> "$LOG" 2>&1 8>&-
}
# phase 3 preparation (hosts.conf columns 4-6): when no build job and no test waits for this host, p3lane.sh slots run client jobs back to back (p3.conf has the commands)
hcol() { grep -v '^#' "${AUTO_HOSTS_CONF:-$(hostenv_conf hosts.conf "$HERE")}" 2>/dev/null | awk -F'\t' -v h="$HOSTN" -v c="$1" '$1==h{print $c; exit}'; }
P3SL="${WATCH_P3_SLOTS:-$(hcol 4)}"; P3SL="${P3SL:-0}"
p3_slots() {
  [ "$P3SL" -gt 0 ] || return 0
  local n=0 i free_slot="" kinds cpu cmax
  kinds="${WATCH_P3_KINDS:-$(hcol 5)}"; cmax="${WATCH_P3_CPU_MAX:-$(hcol 6)}"; cmax="${cmax:-100}"
  for i in $(seq 1 "$P3SL"); do if alive "$LD/p$i.pid"; then n=$((n+1)); elif [ -z "$free_slot" ] && [ ! -f "$LD/p$i.stop" ]; then free_slot=$i; fi; done
  [ -n "$free_slot" ] || return 0
  [ -e "$BASE/GUARD_TRIPPED" ] && return 0
  # p3_cpu_max 100 = the host's GPU slots belong to phase 3 (host-b): they do not wait for an empty build queue; elsewhere builds first
  [ "${cmax%.*}" -ge 100 ] || { bq wants "$HOSTN" >/dev/null 2>&1 && return 0; }
  [ "$TESTSL" -gt 0 ] && bq wants-test >/dev/null 2>&1 && return 0                    # then tests
  bq wants-p3 "$kinds" >/dev/null 2>&1 || return 0
  cpu=$(cat "$LD/cpu.last" 2>/dev/null || echo 0); [ "${cpu%.*}" -lt "$cmax" ] || return 0
  say "phase 3 preparation waits: starting client slot $free_slot ($n running, cpu ${cpu}%, kinds $kinds)"
  AUTO_S="$S" BQ="$BQ" BASE="$BASE" bash "$HERE/p3lane.sh" "$HOSTN" "$free_slot" start >> "$LOG" 2>&1 8>&-
}
# a live file that is not the installed one (last line of install.log for that file): somebody wrote past the installer.  On 2026-12-26 a script copied five
# unreleased files over symlinks; two maps lost their Blueprint actors before anybody saw it.
drift_check() {
  # an install is running: the files are swapped before their lines stand in install.log (host-b 2026-12-26, a false alert); the next round looks again
  if command -v flock >/dev/null 2>&1 && [ -e "${DRIFT_DIR:-$HERE/..}/.scripts.lock" ] && ! flock -s -n "${DRIFT_DIR:-$HERE/..}/.scripts.lock" true; then return 0; fi
  local w="${DRIFT_DIR:-$HERE/..}" bad; [ -s "$w/install.log" ] || return 0
  bad=$(awk -F'\t' '$3 !~ /^clone:/ {h[$3]=$4} END{for(f in h) print f"\t"h[f]}' "$w/install.log" | while IFS=$'\t' read -r f h; do
    for p in "$w/$f" "$w/auto/${f##*/}" "$w/${f##*/}"; do [ -f "$p" ] || continue; s=$(sha256sum "$p"); [ "${s:0:${#h}}" = "$h" ] || printf '%s ' "$f"; break; done; done)
  if [ -n "$bad" ]; then [ "$(cat "$LD/drift.alert" 2>/dev/null)" = "$bad" ] || { echo "$bad" > "$LD/drift.alert"; say "live files changed past the installer: $bad"; bq alert "drift-$HOSTN" "$HOSTN: live files are not the installed ones: $bad(install them again and find out who wrote them)" >/dev/null 2>&1; }
  elif [ -f "$LD/drift.alert" ]; then rm -f "$LD/drift.alert"; bq alert-clear "drift-$HOSTN" >/dev/null 2>&1; fi
}

# who holds the host's bake lock?  A holder that is no living build (no owner file, or its pid is gone) for 10 minutes, or one that holds it for 3 hours: an alert.
# Nothing is killed: a person decides.
BLK="$BASE/work-mapport/batch59/bake.lock"
bake_lock_check() {
  command -v flock >/dev/null 2>&1 && [ -e "$BLK" ] || return 0
  local now o p since bad=""; now=$(date +%s)
  if flock -n "$BLK" true 8>&-; then rm -f "$LD/bakelock.bad" "$LD/bakelock.since"; [ -f "$LD/bakelock.alert" ] && { rm -f "$LD/bakelock.alert"; bq alert-clear "bakelock-$HOSTN" >/dev/null 2>&1; }; return 0; fi
  o=$(cat "$BLK.owner" 2>/dev/null); p="${o%% *}"
  if [ -z "$o" ] || ! kill -0 "$p" 2>/dev/null; then [ -f "$LD/bakelock.bad" ] || echo "$now" > "$LD/bakelock.bad"; [ $(( now - $(cat "$LD/bakelock.bad") )) -ge "${BAKELOCK_BAD_S:-600}" ] && bad="its holder is not a living build (owner file: ${o:-none})"
  else rm -f "$LD/bakelock.bad"; [ "$(cut -d' ' -f1-3 "$LD/bakelock.since" 2>/dev/null)" = "$(echo "$o" | cut -d' ' -f1-3)" ] || echo "$(echo "$o" | cut -d' ' -f1-3) $now" > "$LD/bakelock.since"
    since=$(awk '{print $4}' "$LD/bakelock.since"); [ $(( now - since )) -ge "${BAKELOCK_LONG_S:-10800}" ] && bad="held for more than 3 hours by $o"; fi
  [ -n "$bad" ] && [ ! -f "$LD/bakelock.alert" ] && { touch "$LD/bakelock.alert"; say "bake lock: $bad"; bq alert "bakelock-$HOSTN" "$HOSTN: the bake lock $BLK: $bad; bakes there wait" >/dev/null 2>&1; }
  return 0
}
last_status=0
while :; do
  bake_lock_check; drift_check
  mounts_ok=1
  if [ -x "$BASE/mapport_mounts.sh" ] && ! ( cd "$BASE"; . ./mapport_host.env 2>/dev/null; ./mapport_mounts.sh ) >> "$LOG" 2>&1; then mounts_ok=0; say "mounts not ready: no lane is started"; fi
  [ $mounts_ok = 1 ] && scale_lanes
  [ $mounts_ok = 1 ] && test_slots
  [ $mounts_ok = 1 ] && p3_slots
  # a rootless host (host-d) runs a second builder only while its health guard has not tripped and RAM is not short: a trip, or less than the host's
  # reserve available, puts every lane but the first on its stop file (it ends AFTER its job: nothing is killed) and raises an alert
  rl=$(grep -v '^#' "$CONF" | awk -F'\t' -v h="$HOSTN" '$2==h && $3=="rootless"{print $1}')
  if [ -n "$rl" ] && [ "$(echo "$rl" | wc -l)" -gt 1 ]; then
    avail=$(awk '/MemAvailable/{print int($2/1048576)}' /proc/meminfo 2>/dev/null || echo 99); res=$(grep -v '^#' "$CONF" | awk -F'\t' -v h="$HOSTN" '$2==h{print $11; exit}' | tr ';' '\n' | sed -n 's/^RESERVE_GB=//p')
    why=""; [ -e "$BASE/GUARD_TRIPPED" ] && why="the health guard tripped"; [ -z "$why" ] && [ "${avail:-99}" -lt "${res:-4}" ] && why="only ${avail} GB RAM available (reserve ${res:-4})"
    if [ -n "$why" ]; then
      for l in $(echo "$rl" | tail -n +2); do [ -f "$LD/$l.stop" ] || { echo guard > "$LD/$l.stopwhy"; touch "$LD/$l.stop"; say "$HOSTN back to one builder ($why): $l ends after its job"; }; done
      bq alert "$HOSTN-one-builder" "$HOSTN back to one builder: $why (start the second lane again with lane.sh <lane> start once it is clear)" >/dev/null 2>&1
    elif ! ls $(for l in $(echo "$rl" | tail -n +2); do echo "$LD/$l.stop"; done) >/dev/null 2>&1; then bq alert-clear "$HOSTN-one-builder" >/dev/null 2>&1; fi
  fi
  out=$(bq release-stale 2>&1) && [ -n "$out" ] && say "release-stale: $(echo "$out" | tr '\n' ' ')"
  if [ "${WATCH_SYNC:-0}" = 1 ] && ! alive "$LD/sync.pid"; then
    say "starting sync_tests.py"; ( SID=""; command -v setsid >/dev/null 2>&1 && SID=setsid; nohup $SID python3 "$HERE/sync_tests.py" --state "$S" >> "$LD/sync.log" 2>&1 < /dev/null 8>&- & echo $! > "$LD/sync.pid" )
  fi
  now=$(date +%s)
  # the test runner on host-c does not come back after a reboot by itself: when its pulled heartbeat is older than 5 minutes, start it over ssh (its own lock
  # keeps it single).  HL_START_CMD = the full ssh command line, e.g. ssh -o BatchMode=yes user@host-c 'bash <clone>/tools/gametest/headless_daemon.sh start /mnt/nvme/ut4/gametest-srv/hl/daemon'
  if [ "${WATCH_SYNC:-0}" = 1 ] && [ -n "${HL_START_CMD:-}" ]; then
    hbf="$S/pull/heartbeat.json"; hage=$(( now - $(stat -c %Y "$hbf" 2>/dev/null || echo 0) )); lastst=$(cat "$LD/hl.start" 2>/dev/null || echo 0)
    if [ "$hage" -gt 300 ] && [ $((now-lastst)) -gt 600 ]; then say "test runner heartbeat is ${hage}s old: starting it ($HL_START_CMD)"; echo "$now" > "$LD/hl.start"; bash -c "$HL_START_CMD" >> "$LOG" 2>&1 8>&-; fi
  fi
  if [ "${WATCH_STATUS:-0}" = 1 ] && [ $((now-last_status)) -ge 600 ]; then python3 "$HERE/status.py" --state "$S" >> "$LOG" 2>&1; last_status=$now; fi
  if [ "${WATCH_STATUS:-0}" != 1 ] && [ "$BQ" = local ]; then :; fi
  # script drift, at most hourly, read-only: every script this host runs against the head of origin/fidelity-v4 (script_drift.py, the check behind install_legs.sh --status);
  # ONE line in the event log, also when it is 0:  SCRIPT-DRIFT <host> <n> files: <names> (head <hash>).  Nothing is changed, installed or killed here.
  if [ $((now-$(cat "$LD/script_drift.last" 2>/dev/null || echo 0))) -ge "${WATCH_DRIFT_SECS:-3600}" ] && [ -f "$HERE/../script_drift.py" ]; then
    echo "$now" > "$LD/script_drift.last"
    cda=(); for d in $(hostenv_var "$HOSTN" CHECKDIRS); do cda+=(--check-dir "$d"); done
    crd=$(hostenv_var "$HOSTN" CLONE_RUN); cl=$(hostenv_var "$HOSTN" CLONE); wk=$(hostenv_var "$HOSTN" WORK)
    sd=$(timeout 120 python3 "$HERE/../script_drift.py" --clone "${cl:-$BASE/ut4-map-converter}" --work "${wk:-$BASE/work-mapport}" ${crd:+--clone-run "$crd"} ${cda[@]+"${cda[@]}"} --host "$HOSTN" --short 2>&1 8>&- | tail -n 1)
    case "$sd" in "SCRIPT-DRIFT "*) bq event "$sd" >/dev/null 2>&1;; *) bq event "SCRIPT-DRIFT $HOSTN NA check did not run: ${sd:0:120}" >/dev/null 2>&1;; esac
  fi
  if st=$(python3 "$HERE/status.py" --state "$S" --check 2>&1); then rm -f "$S/alerts/status-stale" 2>/dev/null; else mkdir -p "$S/alerts" 2>/dev/null; echo "$st" > "$S/alerts/status-stale" 2>/dev/null; fi
  # this host's load: 20 s of /proc/stat, free RAM, lanes, tests -> S/hosts/<host>.json (status.py: the 10-minute rules)
  hi=$(python3 "$HERE/hostinfo.py" --seconds "${WATCH_CPU_SECS:-20}" "$HOSTN" 2>/dev/null 8>&-) && [ -n "$hi" ] && { bq host-report $hi >/dev/null 2>&1; read -r _h cpu _ <<< "$hi"; echo "$cpu" > "$LD/cpu.last"; }
  # a host whose check loop results.tsv the batch host cannot read by ssh pushes a copy to the batch host's state dir (p3stats.cache/<name>.tsv, read by status.py; CHECK_RESULTS names it as a plain path):
  # local host file: H_<id>_RESULTSFILE=<results.tsv here>  H_<id>_RESULTSAS=<name>
  rf=$(hostenv_var "$HOSTN" RESULTSFILE); ra=$(hostenv_var "$HOSTN" RESULTSAS)
  if [ -n "$rf" ] && [ -n "$ra" ] && [ -f "$rf" ] && [ "$BQ" != local ] && [ "$(cat "$LD/results.push" 2>/dev/null)" != "$(stat -c %Y "$rf" 2>/dev/null)" ]; then
    timeout 40 ssh -o BatchMode=yes -o ConnectTimeout=15 "$BQ" "d=$(printf %q "$S")/p3stats.cache; mkdir -p \$d && cat > \$d/$ra.tsv.new && mv \$d/$ra.tsv.new \$d/$ra.tsv" < "$rf" 8>&- 2>/dev/null && stat -c %Y "$rf" > "$LD/results.push"
  fi
  date +%s > "$LD/watch.beat"
  [ "$MODE" = once ] && break
  sleep "${WATCH_SLEEP:-60}" 8>&-      # an orphaned sleep must not hold the lock either
done
