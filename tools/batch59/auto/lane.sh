#!/usr/bin/env bash
# lane.sh <lane id> [run|start|stop|status]      One build lane: claim a job from the queue (bq.py), run it, report, next.  Queue empty = the lane ends.
#   start   detach (nohup setsid) and write the pid file;  stop  touch the stop file: the lane ends after its job;  status  pid + state.
#   There is NO kill: a lane killed under its job leaves the build running with nobody to report it (stop is by the stop file, or by hand with the PID).
# Config: lanes.conf (lane, host, kind, wid, base, bq, min_mem_gb, disk_path, min_disk_gb, finish_mem, extra).  Env: AUTO_S (state dir ON the queue host),
#   BQ_REMOTE (path of bq.py there), LANE_JOB_CMD (test hook: replaces the job command), LANE_SLEEP (seconds between waits, default 120).
# Jobs: first/full = work-mapport/reconvert_map.sh <Map> (a first build gets claims/<Map>/{owner,hold} first; an existing claims dir is never touched),
#   repair = RECONVERT_MODE=repair ... ; MAPPORT_REBAKE_NAV=1 and FINISH_ID=<wid> are set; the job's own settings (FINISH_MEM=34g ...) come from the queue.
set -u
_HD="$(cd "$(dirname "${BASH_SOURCE[0]:-$0}")" && pwd)"; for _p in "$_HD" "$_HD/.." "$_HD/../.." "$_HD/../../.."; do [ -f "$_p/hostenv.sh" ] && { . "$_p/hostenv.sh"; break; }; done; type hostenv_need >/dev/null 2>&1 || { echo "$0: hostenv.sh not found next to the scripts" >&2; exit 78; }
hostenv_need SSH_BATCH
HERE="$(cd "$(dirname "$(readlink -f "$0")")" && pwd)"
LANE="${1:?lane id}"; ACT="${2:-run}"
CONF="${AUTO_LANES_CONF:-$(hostenv_conf lanes.conf "$HERE")}"
IFS=$'\t' read -r _ HOSTN KIND WID BASE BQ MINMEM DISKP MINDISK FMEM EXTRA < <(grep -v '^#' "$CONF" | awk -F'\t' -v l="$LANE" '$1==l{print; exit}')
[ -n "${HOSTN:-}" ] || { echo "lane.sh: no lane '$LANE' in $CONF" >&2; exit 2; }
[ "${FMEM:--}" = - ] && FMEM=""; [ "${EXTRA:--}" = - ] && EXTRA=""      # "-" = empty (tab is read as one separator)
S="${AUTO_S:-/mnt/nvme/ut4/mapport/work-mapport/batch59/auto}"
BQ_REMOTE="${BQ_REMOTE:-/mnt/nvme/ut4/mapport/work-mapport/auto/bq.py}"
BH="${LANE_BH:-$SSH_BATCH}"; BD="${LANE_BD:-/mnt/nvme/ut4/mapport}"           # the batch host and its mapport dir (claims, recovered, logs)
LD="$BASE/work-mapport/batch59/auto-lanes"; mkdir -p "$LD/jobs" 2>/dev/null || { LD="${TMPDIR:-/tmp}/auto-lanes-$LANE"; mkdir -p "$LD/jobs"; }
LOG="$LD/$LANE.log"; PIDF="$LD/$LANE.pid"; STOPF="$LD/$LANE.stop"
# extra <key>: a value "$NAME" is read from the environment (a lent host's address stays out of git: MEASURE_SSH=$FP_SSH)
extra() { local v n; v=$(printf '%s' "$EXTRA" | tr ';' '\n' | sed -n "s/^$1=//p" | head -1); case "$v" in \$[A-Za-z_]*) n=${v#\$}; v="${!n:-}";; esac; printf '%s' "$v"; }
SLEEP="${LANE_SLEEP:-120}"
# memory caps (GB): STEP = every step outside the bake, BAKE = the light bake only (one bake at a time per host: the lock below), RESERVE = RAM kept free
# for the host.  lanes.conf extra STEP_MEM / BAKE_MEM / RESERVE_GB; the old finish_mem column counts as the bake cap.
STEP_MEM="$(extra STEP_MEM)"; BAKE_MEM="$(extra BAKE_MEM)"; RESERVE_GB="$(extra RESERVE_GB)"
STEP_MEM="${STEP_MEM:-10g}"; BAKE_MEM="${BAKE_MEM:-${FMEM:-16g}}"; RESERVE_GB="${RESERVE_GB:-6}"
BAKE_LOCK="$BASE/work-mapport/batch59/bake.lock"          # the one lock of the host: every lane of it has the same $BASE
say() { echo "$(date -u +%FT%TZ) $LANE $*" >> "$LOG"; }
case "$ACT" in
  start) [ -f "$PIDF" ] && kill -0 "$(cat "$PIDF")" 2>/dev/null && { echo "lane $LANE already runs (pid $(cat "$PIDF"))"; exit 0; }
         SID=""; command -v setsid >/dev/null 2>&1 && SID=setsid; rm -f "$STOPF"; nohup $SID bash "$0" "$LANE" run >> "$LOG" 2>&1 < /dev/null & sleep 1; echo "lane $LANE started"; exit 0;;
  stop)  touch "$STOPF"; echo "stop file set: $LANE ends after its job"; exit 0;;
  status) if [ -f "$PIDF" ] && kill -0 "$(cat "$PIDF")" 2>/dev/null; then echo "lane $LANE runs, pid $(cat "$PIDF")"; else echo "lane $LANE is not running"; fi; tail -3 "$LOG" 2>/dev/null; exit 0;;
  run) :;;
  *) echo "usage: lane.sh <lane> [run|start|stop|status]" >&2; exit 2;;
esac
# one lane per id: the pid file under a lock
if command -v flock >/dev/null 2>&1; then exec 9> "$LD/$LANE.lock"; flock -n 9 || { echo "lane $LANE runs already" >> "$LOG"; exit 0; }; fi
echo $$ > "$PIDF"

bq() {
  if [ "$BQ" = local ]; then python3 "$HERE/bq.py" --state "$S" "$@"; return $?; fi
  local i rc=255 a=""; for x in "$@"; do a="$a $(printf '%q' "$x")"; done
  for i in 1 2 3; do ssh -o BatchMode=yes -o ConnectTimeout=20 "$BQ" "python3 $(printf '%q' "$BQ_REMOTE") --state $(printf '%q' "$S")$a"; rc=$?; [ $rc -ne 255 ] && return $rc; sleep 10; done; return $rc
}
meas() { local ms; ms="$(extra MEASURE_SSH)"; if [ -n "$ms" ]; then ssh -o BatchMode=yes -o ConnectTimeout=20 -o ServerAliveInterval=15 -o ServerAliveCountMax=3 "$ms" "$1"; else bash -c "$1"; fi; }
free_gb() { [ -n "${AUTO_FREE_GB:-}" ] && { echo "$AUTO_FREE_GB"; return; }; meas "awk '/MemAvailable/{print int(\$2/1048576)}' /proc/meminfo" 2>/dev/null || echo 0; }
ram_gb() { [ -n "${AUTO_RAM_GB:-}" ] && { echo "$AUTO_RAM_GB"; return; }; meas "awk '/MemTotal/{print int(\$2/1048576)}' /proc/meminfo" 2>/dev/null || echo 0; }
free_disk_gb() { [ -n "${AUTO_FREE_DISK_GB:-}" ] && { echo "$AUTO_FREE_DISK_GB"; return; }; meas "df -Pk '$DISKP' | tail -1 | awk '{print int(\$4/1048576)}'" 2>/dev/null || echo 0; }
guarded() { [ "$KIND" != rootless ] && return 0; local p; [ ! -e "$BASE/GUARD_TRIPPED" ] && p=$(cat "$BASE/state/guard.pid" 2>/dev/null) && [ -n "$p" ] && kill -0 "$p" 2>/dev/null; }
# S/required.tsv: files (in work-mapport) with a text they must contain = fixes without which no map may be built any more (first: the finished path graph)
up_to_date() {
  local f t r; r=$(bq required 2>/dev/null) || return 0
  while IFS=$'\t' read -r f t; do [ -n "$f" ] || continue
    meas "grep -qF -- $(printf '%q' "$t") $(printf '%q' "$(extra REQ_BASE | grep . || echo "$BASE")/work-mapport/$f")" </dev/null || { OLDF="$f"; return 1; }
  done <<< "$r"
  return 0; }
# S/required.sums = the release IN FORCE (req_sums.py write, after a complete install; held-back files left out).  Before every claim the lane compares the scripts a job runs with it
# (a few ms: sha256 of ~200 files): a difference or a missing file = NO claim, the lane stays alive and looks again every minute, ONE event per state (not per minute) naming the files,
# the status page shows it as the lane's reason.  before required.sums was ever written (marker required.sums.written) it missing or unreadable (or the check itself failing) = ONE event "NA ... building on" and the lane builds: a broken check never stops the hosts.  AFTER the first write (bq says #armed) a missing or broken file is a hard stop: no claim, one event, the lane goes on by itself when it is back.
req_drift() {
  [ "$KIND" = push ] && return 0      # a lent laptop: its frozen copy is compared when a job is handed over (push_job_fp.sh, req_sums.py check), not here
  local sums rc out st CR armed=0; CR="$(extra CLONE_RUN | grep . || echo "$BASE/ut4-map-converter")"
  sums=$(bq req-sums 2>/dev/null); rc=$?
  # armed = required.sums was written once (bq says #armed; a lane that cannot reach bq keeps what it saw last): from then on a missing or broken file is NO build, before it only the check is off
  if [ "${sums%%$'\n'*}" = "#armed" ]; then armed=1; echo 1 > "$LD/req.armed"; elif [ $rc = 255 ] || [ -z "$sums" -a $rc != 0 -a $rc != 3 ]; then [ -f "$LD/req.armed" ] && armed=1; fi
  if [ $rc -ne 0 ] || [ -z "$(printf '%s\n' "$sums" | grep -v '^#')" ]; then
    if [ $armed = 1 ]; then out="SCRIPT-DRIFT $HOSTN NA required.sums missing or unreadable (rc $rc) after it was written: no claim until it is back"; st="na-armed"; rc=1
    else out="SCRIPT-DRIFT $HOSTN NA required.sums missing or unreadable (rc $rc): the check is off, building on"; st=na; rc=2; fi
  else out=$(printf '%s\n' "$sums" | python3 "$HERE/req_sums.py" check --sums - --work "$BASE/work-mapport" --clone-run "$CR" --host "$HOSTN" 2>&1); rc=$?
    case $rc in 0) st=ok;; 1) st="drift ${out#*files: }";;
      2) if [ $armed = 1 ]; then out="$(echo "$out" | tail -n 1 | sed 's/ NA required.sums unreadable or empty:/ NA required.sums broken after it was written: no claim:/')"; st="na-armed"; rc=1
         else out="$(echo "$out" | tail -n 1); the check is off, building on"; st=na; rc=2; fi;;
      *) out="SCRIPT-DRIFT $HOSTN NA the drift check failed (rc $rc): $(echo "$out" | tail -n 1 | cut -c1-120); building on"; st=na; rc=2;; esac; fi
  REQ_MSG=$(echo "$out" | tail -n 1)
  if [ "$st" != "$(cat "$LD/req.state" 2>/dev/null)" ]; then      # one event per state, for the host (its lanes share the file)
    echo "$st" > "$LD/req.state"; say "$REQ_MSG"
    { [ "$st" = ok ] && [ -z "$(cat "$LD/req.was" 2>/dev/null)" ]; } || bq event "$REQ_MSG" >/dev/null 2>&1
    case "$st" in ok) rm -f "$LD/req.was";; *) echo 1 > "$LD/req.was";; esac
  fi
  [ $rc = 1 ] && return 1
  return 0; }
container_up() { if [ -n "${LANE_CONTAINER_CMD:-}" ]; then bash -c "$LANE_CONTAINER_CMD"; else docker ps --format '{{.Names}}' 2>/dev/null | grep -qE -- "-w${WID}\$"; fi; }
logmtime() { local m=0 t f; for f in "$BASE/work-mapport/batch59/logs/$1.log" "$BASE/work-mapport/${1}_rebake.status" "$LD/jobs/$1.out"; do t=$(stat -c %Y "$f" 2>/dev/null || echo 0); [ "$t" -gt "$m" ] && m=$t; done; echo $m; }
hb() { local m="${1:--}" c=0; container_up && c=1; bq heartbeat "$LANE" "$HOSTN" "$$" "$m" "$([ "$m" = - ] && echo - || echo "$BASE/work-mapport/batch59/logs/$m.log")" "$([ "$m" = - ] && echo 0 || logmtime "$m")" "$c" >/dev/null 2>&1; }
batch() { if [ "$KIND" = local ] || [ "$BQ" = local ]; then bash -c "$1"; else ssh -o BatchMode=yes -o ConnectTimeout=20 "$BH" "$1"; fi; }
# sleep_hb <s> [reason]: the reason goes to S/lanes/<lane>.why, the status page shows it instead of an "idle lane" alert (memory, disk, guard: on purpose)
sleep_hb() { local t=0; while [ $t -lt "$1" ]; do hb -; [ $t = 0 ] && bq lane-why "$LANE" "${2:--}" >/dev/null 2>&1; sleep "${LANE_HB_STEP:-30}"; t=$((t+${LANE_HB_STEP:-30})); [ -f "$STOPF" ] && return; done; }

# a lent host takes no job before its tools passed one dry check (host-e 2026-12-26: two maps failed at once on a wrapper fault)
if [ "$KIND" = push ] && [ -z "${LANE_JOB_CMD:-}" ]; then
  until chk=$("$(extra PUSH_JOB)" --check "$WID" 2>&1); do say "WAIT the dry check of worker $WID fails: $(echo "$chk" | tail -1)"; [ -f "$STOPF" ] && break; sleep_hb "$SLEEP"; done; say "dry check: $(echo "$chk" | tail -1)"
fi
while :; do
  if [ -f "$STOPF" ]; then say "stop file: ending"; bq lane-end "$LANE" "stopped by the stop file" >/dev/null 2>&1; break; fi
  if [ -x "$BASE/mapport_mounts.sh" ] && ! ( cd "$BASE"; . ./mapport_host.env 2>/dev/null; ./mapport_mounts.sh ) >> "$LOG" 2>&1; then say "WAIT mounts not ready"; sleep_hb "$SLEEP"; continue; fi
  if ! guarded; then say "WAIT no living guard, or GUARD_TRIPPED"; sleep_hb "$SLEEP" "no living guard"; continue; fi
  if ! up_to_date; then say "WAIT the installed converter is older than a required fix: $OLDF (install it, then the lane goes on by itself)"; bq alert "lane-old-$HOSTN" "$HOSTN: installed $OLDF is older than a required fix (required.tsv): its lanes take no job" >/dev/null 2>&1; sleep_hb "$SLEEP"; continue; fi
  [ -n "${OLDF:-}" ] && { OLDF=""; bq alert-clear "lane-old-$HOSTN" >/dev/null 2>&1; }      # installed meanwhile
  if ! req_drift; then say "WAIT $REQ_MSG"; sleep_hb "${LANE_DRIFT_SLEEP:-60}" "$(echo "$REQ_MSG" | cut -c1-200)"; continue; fi
  disk=$(free_disk_gb); mem=$(free_gb)
  if [ "${disk:-0}" -lt "${MINDISK:-0}" ]; then say "WAIT disk $disk GB free on $DISKP (< $MINDISK)"; sleep_hb "$SLEEP" "disk: $disk GB free, needs $MINDISK"; continue; fi
  # a lent host that is too hot waits WITHOUT holding a map (the push job's own heat gate would claim it and give it back every few minutes)
  if [ "$KIND" = push ] && [ -z "${LANE_JOB_CMD:-}" ]; then hchk=$("$(extra PUSH_JOB)" --heat "$WID" 2>&1); [ $? = 0 ] || { say "WAIT $(echo "$hchk" | tail -1)"; sleep_hb "$SLEEP"; continue; }; fi
  # a lent host runs the queue host's script set: before every claim its installed commit is compared with the queue host's and synced when it differs (fp_sync.sh);
  # a module the set imports but does not contain stops the lane with an alert (nothing was installed)
  if [ "$KIND" = push ] && [ -z "${LANE_JOB_CMD:-}" ]; then sout=$("$(extra PUSH_JOB)" --sync "$WID" 2>&1); src=$?
    case $src in
      0) say "SET $(echo "$sout" | tail -n 1 | cut -c1-120)"
         # the installed set must be whole and the commit it says (core files = install.log, SC and leg_done defined): else the lane claims nothing and stops with the reason
         cout=$("$(extra PUSH_JOB)" --setcheck "$WID" 2>&1); crc=$?
         if [ $crc = 3 ]; then say "STOP $cout"; bq alert "lane-set-$LANE" "$LANE: $(echo "$cout" | tail -n 1 | cut -c1-240)" >/dev/null 2>&1; bq lane-end "$LANE" "script set broken" >/dev/null 2>&1; break; fi;;
      3) say "STOP the script set of worker $WID is incomplete: $(echo "$sout" | tail -n 1)"; bq alert "lane-set-$LANE" "$LANE: script set incomplete ($(echo "$sout" | tail -n 1 | cut -c1-200))" >/dev/null 2>&1; bq lane-end "$LANE" "script set incomplete" >/dev/null 2>&1; break;;
      *) say "WAIT script set sync rc=$src: $(echo "$sout" | tail -n 1)"; sleep_hb "$SLEEP"; continue;;
    esac; fi
  # a build lane must be able to hand its level off (handoff_ok.sh), else it does not build: the same STOP + alert as an incomplete script set
  if [ "$KIND" != push ] && [ -z "${LANE_JOB_CMD:-}" ] && [ -f "$HERE/handoff_ok.sh" ]; then hok=$(bash "$HERE/handoff_ok.sh" "$BASE" "$( [ "$BQ" = local ] && echo local || echo "$BH" )" 2>&1); hrc=$?
    if [ $hrc != 0 ]; then say "STOP $hok"; bq alert "lane-handoff-$LANE" "$LANE: $(echo "$hok" | tail -n 1 | cut -c1-200)" >/dev/null 2>&1; bq lane-end "$LANE" "no hand-off target" >/dev/null 2>&1; break; fi; fi
  ram=$(ram_gb)
  TYPES_ARG=(); [ -n "$(extra TYPES)" ] && TYPES_ARG=(--types "$(extra TYPES)")      # lanes.conf extra TYPES=repair: this lane takes only these job types (a repair of any home host)
  [ "$KIND" = push ] && TYPES_ARG+=(--push)      # a push lane (lent host, level staged from the hand-off): it may take a repair of another home only when the row says allow=push (bq.py candidates)
  [ "$(extra MATFREE)" = 1 ] && TYPES_ARG+=(--mat-free)      # lanes.conf extra MATFREE=1 (a lent host with a read-only content tree): claim only maps that need no new material (matfix_table.py)
  out=$(bq claim "$LANE" "$HOSTN" "$mem" --ram "$ram" --step "$STEP_MEM" --bake "$BAKE_MEM" --reserve "$RESERVE_GB" ${TYPES_ARG[@]+"${TYPES_ARG[@]}"}); rc=$?
  case $rc in
    0) :;;
    1) say "queue empty (no job this host can take): lane ends"; bq lane-end "$LANE" "queue empty" >/dev/null 2>&1; break;;
    4) say "WAIT jobs wait but none fits $mem GB free memory"; sleep_hb "$SLEEP" "memory: $mem GB free, no waiting job fits beside the running ones"; continue;;
    *) say "WAIT claim rc=$rc: $out"; sleep_hb "$SLEEP"; continue;;
  esac
  IFS=$'\t' read -r MAP TYPE ENVS PRIO TRIES HOME <<< "$out"
  say "JOB $MAP type=$TYPE prio=$PRIO try=$TRIES settings=$ENVS free_mem=${mem}GB caps step=$STEP_MEM bake=$BAKE_MEM ram=${ram}GB reserve=${RESERVE_GB}GB"
  T0=$(date +%s); JOUT="$LD/jobs/$MAP.out"
  # a build step that did not run is never DONE: the job writes one line per refused / not started / no-done-marker step into this file (notrun.py); looked at after the job
  NRF="$LD/jobs/$MAP.notrun"; : > "$NRF"; export MAPPORT_NOTRUN_FILE="$NRF"
  if [ "$TYPE" = first ]; then
    # the hold keeps the map pending whoever writes the record; an existing claims dir (and its hold files) is never touched
    batch "d='$BD/work-mapport/batch59/claims/$MAP'; mkdir -p \"\$d\" && { [ -e \"\$d/owner\" ] || echo 'auto $LANE $(date -u +%FT%TZ)' > \"\$d/owner\"; [ -e \"\$d/hold\" ] || echo 'auto pipeline: first build, release only by hand after the test' > \"\$d/hold\"; }" >> "$LOG" 2>&1 \
      || say "WARN could not write claims/$MAP/hold"
  fi
  ( while :; do hb "$MAP"; sleep 60; done ) & HBP=$!
  if [ -n "${LANE_JOB_CMD:-}" ]; then
    MAP="$MAP" TYPE="$TYPE" ENVS="$ENVS" FINISH_STEP_MEM="$STEP_MEM" FINISH_BAKE_MEM="$BAKE_MEM" MAPPORT_BAKE_LOCK="$BAKE_LOCK" bash -c "$LANE_JOB_CMD" >> "$JOUT" 2>&1; JRC=$?
  elif [ "$KIND" = push ]; then
    ( for kv in $(printf '%s' "$ENVS" | tr ';' ' '); do [ "$kv" = - ] || export "$kv"; done
      "$(extra PUSH_JOB)" "$MAP" "$TYPE" "$WID" ) >> "$JOUT" 2>&1; JRC=$?
  else
    # the memory gate (mem_gate.py) works per container start (mapport_docker), NOT per job: the job holds nothing between its steps, so a second lane can use the memory while this
    # one imports or cooks; MEMGATE_JOB only labels the steps of this job in the gate's events.  A step that has to wait (WAIT event naming the holder) is no failure and uses no try.
    MGJ=""; MGPY="$BASE/ut4-map-converter/mem_gate.py"; [ -f "$MGPY" ] && [ "${MAPPORT_MEMGATE:-1}" != 0 ] && MGJ=1
    ( cd "$BASE" || exit 2
      export FINISH_ID="$WID" MAPPORT_REBAKE_NAV=1
      [ -z "$MGJ" ] || export MEMGATE_JOB="$LANE-$MAP"
      # grouped editor starts (multi_legs.sh): on while <base>/work-mapport/batch59/MULTI_LEGS exists (its text = the groups, normally 1).  Read before every job;
      # switch back = remove the file.  A job's own setting wins.
      ML=$(head -n 1 work-mapport/batch59/MULTI_LEGS 2>/dev/null); [ -n "$ML" ] && export MAPPORT_MULTI_LEGS="$ML"
      [ "$KIND" = rootless ] && export HANDOFF_DIR="${HANDOFF_DIR:-$BASE/handoff}"      # the other hosts use the shared hand-off folder (reconvert_map.sh default)
      [ -n "$(extra MIN_AVAIL_MB)" ] && export MAPPORT_MIN_AVAIL_MB="$(extra MIN_AVAIL_MB)"; [ -n "$(extra BAKE_MIN_AVAIL_MB)" ] && export MAPPORT_BAKE_MIN_AVAIL_MB="$(extra BAKE_MIN_AVAIL_MB)"
      export FINISH_STEP_MEM="$STEP_MEM" FINISH_BAKE_MEM="$BAKE_MEM" MAPPORT_BAKE_LOCK="$BAKE_LOCK"      # a job's own FINISH_MEM (below) overrides both
      [ "$KIND" = rootless ] && export MAPPORT_DATA="$BASE"
      for kv in $(printf '%s' "$ENVS" | tr ';' ' '); do [ "$kv" = - ] || export "$kv"; done
      [ "$TYPE" = repair ] && export RECONVERT_MODE=repair
      bash work-mapport/reconvert_map.sh "$MAP" ) >> "$JOUT" 2>&1; JRC=$?
    if [ "$KIND" = rootless ] && [ "$BASE/GUARD_TRIPPED" -nt "$JOUT" ] 2>/dev/null; then say "the guard tripped during $MAP: reported as an infrastructure failure"; JRC=143; fi
  fi
  kill "$HBP" 2>/dev/null; wait "$HBP" 2>/dev/null
  PAK="$BD/recovered/$MAP/paks/$MAP-Recovered-LinuxNoEditor.pak"
  NRARG=(); NRPY="$BASE/work-mapport/notrun.py"
  if [ "$KIND" = push ]; then :      # a lent laptop builds elsewhere: its steps are not in this file
  elif [ -f "$NRPY" ]; then
    NR=$(python3 "$NRPY" names --file "$NRF" --kind step 2>/dev/null); NRI=$(python3 "$NRPY" names --file "$NRF" --kind infra 2>/dev/null)
    [ -z "$NR" ] || NRARG+=(--notrun "$NR"); [ -z "$NRI" ] || NRARG+=(--notrun-infra "$NRI")
    [ -z "$NR$NRI" ] || say "STEP-NOT-RUN $MAP: ${NR:+not run: $NR }${NRI:+refused / not started: $NRI}"
  else say "WARN notrun.py is not installed ($NRPY): the step records of $MAP were not looked at"; fi
  # the converter version = the newest installed leg commit (install.log); the clone's checkout is old by design
  COMMIT=$(cat "$BASE/work-mapport/job-scripts/w$WID/COMMIT" 2>/dev/null); [ -n "$COMMIT" ] || COMMIT=$(tail -n 1 "$BASE/work-mapport/install.log" 2>/dev/null | cut -f2); COMMIT="${COMMIT:--}"
  LOGF="$BD/work-mapport/batch59/logs/$MAP.log"; [ "$KIND" = local ] || true
  PWHY=""; case "$JRC" in 253|3|137|143|255) PWHY=$(grep -a "PREFLIGHT\|mapport_mounts\|preflight" "$JOUT" 2>/dev/null | tail -n 1 | cut -c1-300);; esac
  res=$(bq done "$MAP" "$JRC" --lane "$LANE" --pak "$PAK" --commit "$COMMIT" --log "$LOGF" --secs "$(( $(date +%s)-T0 ))" ${PWHY:+--why "$PWHY"} ${NRARG[@]+"${NRARG[@]}"}); drc=$?
  say "END $MAP rc=$JRC done_rc=$drc: $res"
  if [ $drc -eq 8 ]; then say "two jobs in a row failed at once: this host is not set up right, the lane stops (alert lane-$LANE)"; touch "$STOPF"; continue; fi
  if [ $drc -eq 255 ]; then sleep 60; res=$(bq done "$MAP" "$JRC" --lane "$LANE" --pak "$PAK" --commit "$COMMIT" --log "$LOGF" --secs "$(( $(date +%s)-T0 ))" ${NRARG[@]+"${NRARG[@]}"}); say "END retry: $res"; fi
done
rm -f "$PIDF"
