#!/usr/bin/env bash
# batch59_score_check.sh <Map> <pak file | -> <client dir> [out dir]      (runs on the client-check host; standalone)
# Bot-match scoring check: can bots play the map's objective at all?  Map type from the name (FR-* Flag Run, CTF-* CTF,
# anything else DM; SCORE_TYPE / SCORE_GAME override).  Starts the client as a spectator on
# <Map>?Game=<FlagRun|CTF|DM>?BotFill=6 with a fixed 30 fps time step for SCORE_SECS (default 240) game seconds, samples every
# 10 game seconds (team scores, round, flag state + holding pawn, each bot's GoalString, pawn positions), and prints ONE line from
# score_digest.py (next to this script):
#   SCORE-CHECK OK captures=N ...             >= 1 capture
#   SCORE-CHECK OK route=yes ...              no capture in the time, but the carrier was routed to the enemy base
#   SCORE-CHECK FAIL <why> ...                no pickup / bots have no route (navigation data unusable) / match never ran
# Exit 0 = OK, 3 = FAIL, 4 = not judged: the client did not run ("SCORE-CHECK NA ...") or died before the match was over ("SCORE-CHECK NOTJUDGED client-oom|client-crash|client-wall ...").  The line is a finding the checker can hold a map on
# (same form as the build-side "<NAME>-CHECK FAIL" lines).  NOT wired into batch59_check.sh.
# <pak> "-" = a map the client ships (control: `batch59_score_check.sh FR-Fort - <client>` -> captures >= 1).
# Env: SCORE_SECS (240), SCORE_BOTS (6), SCORE_URL (map URL; default /Game/RecoveredMaps/<Map>, or <Map> with pak "-"),
#      SCORE_GATE=1 (default) waits until no other ut4view-/ut4ct- client container runs (for ever, or SCORE_GATE_WAIT_S
#      seconds when set) and counts any that runs
#      during the match ("overlaps=N" is appended; an overlapped FAIL should be repeated), SCORE_IMAGE (editor image),
#      SCORE_DOCKER_ARGS (extra docker run options, e.g. "--memory 12g --memory-swap 12g --cpu-shares 256" on a build host).
#      SCORE_STEP (frames between samples, default 300 = 10 game seconds; a longer match needs a larger step: the command
#      string must stay as short as that of 240 s / 300 - SCORE_SECS=600 with the default step crashes the client at start-up),
#      SCORE_XCMDS ("frame:console command,frame:command": extra one-time commands), SCORE_XEACH ("command;command": extra
#      commands in every sample) - diagnostics only, their output is in stdout.log and does not enter the verdict.
# Memory: the verdict line ends with "mem_peak_mb=N mem_end_mb=N" = the client container's own memory (anon) plus shared
#      memory (shmem: where the integrated GPUs' buffers are; process RSS does not show them), without the file cache, every
#      5 s, highest and last sample ("-" = not measured).  Every run is one row in <this dir>/match_mem.tsv (SCORE_MEMDIR).
#      A run above SCORE_MEMKEEP_MB (5120) keeps its CSV profile and samples in <this dir>/memprofiles/, which no caller cleans.
# Calibration and thresholds: see score_digest.py.  A 240 s match takes 2-4 min of wall time.
set -uo pipefail
export CQ_PRIO="${CQ_PRIO:-8}"      # client lock queue (client_queue.sh): scoring runs only when no phase 3 job waits
M=${1:?map}; PAK=${2:?pak or -}; C=${3:?client dir}; OUT=${4:-$PWD/score}; HERE="$(cd "$(dirname "$0")" && pwd)"
SECS=${SCORE_SECS:-240}; BOTS=${SCORE_BOTS:-6}; IMG=${SCORE_IMAGE:-ut4-mapport-editor:mesa24}
case "$M" in FR-*) TYPE=FR; GAME=FlagRun;; CTF-*) TYPE=CTF; GAME=CTF;; *) TYPE=DM; GAME=DM;; esac
TYPE=${SCORE_TYPE:-$TYPE}; GAME=${SCORE_GAME:-$GAME}
[ "$PAK" = - ] && PAK=""; URL=${SCORE_URL:-$([ -n "$PAK" ] && echo "/Game/RecoveredMaps/$M" || echo "$M")}
R="score-$M-$(date -u +%m%dT%H%M%S)"; R="${R//[^A-Za-z0-9_.-]/_}"; MD="$OUT/$R"; mkdir -p "$MD/saved" "$MD/esaved" "$MD/home" "$MD/paks"
for f in "$C"/UnrealTournament/Content/Paks/*; do ln "$f" "$MD/paks/" 2>/dev/null || cp "$f" "$MD/paks/"; done
[ -n "$PAK" ] && { [ -s "$PAK" ] || { echo "SCORE-CHECK NA pak $PAK not found"; exit 4; }; ln "$PAK" "$MD/paks/" 2>/dev/null || cp "$PAK" "$MD/paks/"; }
chmod -R a+rwX "$MD"
FR=$((SECS*30)); X="r100:ViewNextPlayer,290:getall UTGameObjective bHidden,291:getall UTFlagRunGameState DeliveryPoint,292:getall UTFlagRunGameState FlagSpawner"; f=300; STEP=${SCORE_STEP:-300}
while [ $f -lt $FR ]; do
  X="$X,$f:getall UTGameState MatchState,$((f+1)):getall UTFlagRunGameState CTFRound,$((f+2)):getall UTTeamInfo Score,$((f+3)):getall UTCarriedObject ObjectState,$((f+4)):getall UTCarriedObject HoldingPawn,$((f+5)):getall UTPlayerState FlagCaptures,$((f+6)):getall UTBot Pawn,$((f+7)):getall UTBot GoalString,$((f+8)):getall UTPlayerState Kills,$((f+9)):getall CapsuleComponent RelativeLocation"
  [ -n "${SCORE_XEACH:-}" ] && { k=20; IFS=";"; for c in $SCORE_XEACH; do X="$X,$((f+k)):$c"; k=$((k+1)); done; unset IFS; }
  f=$((f+STEP)); done
[ -n "${SCORE_XCMDS:-}" ] && X="$X,$SCORE_XCMDS"
others() { docker ps --format "{{.Names}}" | grep -E "^ut4(view|ct)-" | grep -v "^ut4view-$R\$"; }
# one client at a time on a host: the "wait until no client runs" gates let several waiters start in the same moment
# (2026-12-25: four at once on host-a, one died in the GPU driver).  The lock is held until this script ends; a caller
# that switched the gate off (SCORE_GATE=0) does not take it.  SCORE_GATE_WAIT_S limits the wait here too.
if [ "${SCORE_GATE:-1}" = 1 ]; then L="${UT4_CLIENT_LOCK:-/tmp/ut4-client.lock}"; exec 9>>"$L"; l0=$(date +%s)
  # only the caller's own time limit starts a run without the lock; a killed waiter waits again (2026-12-25)
  until flock -w "${SCORE_GATE_WAIT_S:-600}" 9; do
    [ -n "${SCORE_GATE_WAIT_S:-}" ] && [ $(( $(date +%s) - l0 )) -ge "$SCORE_GATE_WAIT_S" ] && { echo "client lock: still busy after $SCORE_GATE_WAIT_S s, starting anyway" >&2; break; }
    echo "client lock still held by: $(cat "$L.owner" 2>/dev/null || echo unknown)" >&2; sleep 1; done
  echo "$$ ut4view-$R $(date -u +%FT%TZ)" > "$L.owner" 2>/dev/null; fi
# wait for a free GPU, at most SCORE_GATE_WAIT_S seconds when that is set (a check loop must not stall behind testers' runs)
if [ "${SCORE_GATE:-1}" = 1 ]; then g0=$(date +%s); while [ -n "$(others)" ]; do [ -n "${SCORE_GATE_WAIT_S:-}" ] && [ $(( $(date +%s) - g0 )) -ge "$SCORE_GATE_WAIT_S" ] && break; sleep 0.7; done; fi
( while sleep 5; do o=$(others | tr "\n" " "); [ -n "$o" ] && echo "$(date -u +%FT%TZ) OVERLAP $o"; done ) > "$MD/overlap.log" 2>&1 9>&- & WP=$!
# memory samples: seconds since start, anon MB, shmem MB (cgroup v2)
( cg=; t0=$(date +%s); while sleep 5; do
    [ -n "$cg" ] || { id=$(docker inspect -f "{{.Id}}" "ut4view-$R" 2>/dev/null) || continue
      for d in /sys/fs/cgroup/system.slice/docker-$id.scope /sys/fs/cgroup/docker/$id; do [ -r "$d/memory.stat" ] && cg=$d; done; }
    [ -n "$cg" ] && awk -v t=$(( $(date +%s) - t0 )) '$1=="anon"{a=$2} $1=="shmem"{s=$2} END{if(a) printf "%d\t%d\t%d\n", t, a/1048576, s/1048576}' "$cg/memory.stat" 2>/dev/null
  done ) > "$MD/mem.tsv" 2>/dev/null 9>&- & MP=$!
MNT=(); for d in "$C"/Engine/*; do b=$(basename "$d"); [ "$b" = Saved ] || MNT+=(-v "$d:/client/Engine/$b:ro"); done
for d in "$C"/UnrealTournament/*; do b=$(basename "$d"); [ "$b" = Saved ] || [ "$b" = Content ] || MNT+=(-v "$d:/client/UnrealTournament/$b:ro"); done
for d in "$C"/UnrealTournament/Content/*; do b=$(basename "$d"); [ "$b" = Paks ] || MNT+=(-v "$d:/client/UnrealTournament/Content/$b:ro"); done
MNT+=(-v "$MD/paks:/client/UnrealTournament/Content/Paks:ro")
echo "$(date -u +%FT%TZ) start $R secs=$SECS bots=$BOTS pak=${PAK:+$(md5sum "$PAK" | cut -c1-12)}" > "$MD/run.txt"
# shellcheck disable=SC2086  # SCORE_DOCKER_ARGS is a list of docker options, split on purpose
_gcap=$(printf '%s' "${SCORE_DOCKER_ARGS:-}" | sed -n 's/.*--memory[ =]\([0-9]*\)g.*/\1/p'); _gcap=${_gcap:-12}
# the memory gate of this host (mem_gate.py): reserve this client's cap before the container starts, release it after; no gate file = no gate.  No start = exit 75 (no result).
MG=""; MGPY="${MEMGATE_PY:-}"
if [ -z "$MGPY" ]; then for _c in "$HERE"/mem_gate.py "$HERE"/../mem_gate.py "$HERE"/../work-mapport/mem_gate.py "$HERE"/../../mem_gate.py "$HERE"/../../mapport-w/work-mapport/mem_gate.py; do [ -f "$_c" ] && { MGPY="$_c"; break; }; done; fi
if [ -n "$MGPY" ] && [ -f "$MGPY" ] && [ "${MAPPORT_MEMGATE:-1}" != 0 ] && command -v python3 >/dev/null 2>&1; then
  MG=$(python3 "$MGPY" reserve --mb $(( _gcap * 1024 )) --step client --name "ut4view-$R" --pid $$ --wait "${UT4VIEW_MEMGATE_WAIT_S:-3600}") || { echo "memory gate: no start (cap $_gcap)"; kill ${WP:-} ${MP:-} 2>/dev/null; exit 75; }
fi
T0=$(date +%s)
docker rm -f "ut4view-$R" >/dev/null 2>&1
timeout -k 15 $((SECS*3+300)) docker run --network none --name "ut4view-$R" ${SCORE_DOCKER_ARGS:-} \
  --device /dev/dri --group-add "$(getent group render | cut -d: -f3)" --group-add "$(getent group video | cut -d: -f3)" \
  -u "$(id -u):$(id -g)" -e HOME=/home/ut -v "$MD/home:/home/ut" "${MNT[@]}" \
  -v "$MD/esaved:/client/Engine/Saved" -v "$MD/saved:/client/UnrealTournament/Saved" -w /client \
  "$IMG" ./UnrealTournament/Binaries/Linux/UnrealTournament UnrealTournament \
  "$URL?Game=$GAME?BotFill=$BOTS?SpectatorOnly=1" -windowed -ResX=1280 -ResY=720 -nosound -unattended -NOSPLASH -log \
  -nocrashreports -NoCrashReportClient -RenderOffscreen -benchmark -fps=30 -benchmarkseconds=$((SECS+12)) -csvCaptureFrames=$FR "-csvExecCmds=$X" > "$MD/stdout.log" 2>&1
RC=$?; WALL=$(( $(date +%s) - T0 )); OOM=$(docker inspect -f "{{.State.OOMKilled}}" "ut4view-$R" 2>/dev/null); docker rm -f "ut4view-$R" >/dev/null 2>&1; [ -z "$MG" ] || python3 "$MGPY" release "$MG" >/dev/null 2>&1; kill $WP $MP 2>/dev/null; OV=$(grep -c OVERLAP "$MD/overlap.log" 2>/dev/null); OV=${OV:-0}
echo "$(date -u +%FT%TZ) end rc=$RC overlaps=$OV" >> "$MD/run.txt"
rm -rf "$MD/paks" "$MD/home" "$MD/esaved"
read -r MPK MEND <<<"$(awk '{m=$2+$3; if(m>p) p=m; e=m} END{if(NR) print p, e; else print "- -"}' "$MD/mem.tsv" 2>/dev/null)"; MPK=${MPK:--}; MEND=${MEND:--}; MEM="mem_peak_mb=$MPK mem_end_mb=$MEND"
MEMDIR=${SCORE_MEMDIR:-$HERE}; KEPT=-
if [ "$MPK" != - ] && [ "$MPK" -gt "${SCORE_MEMKEEP_MB:-5120}" ]; then
  mkdir -p "$MEMDIR/memprofiles"; cp "$MD/mem.tsv" "$MEMDIR/memprofiles/$R.mem.tsv"
  for f in "$MD"/saved/Profiling/CSV/*.csv; do [ -s "$f" ] && gzip -c "$f" > "$MEMDIR/memprofiles/$R.csv.gz" && KEPT="$MEMDIR/memprofiles/$R.csv.gz"; done
fi
printf '%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\n' "$(date -u +%FT%TZ)" "$(hostname)" "$M" "$SECS" "rc=$RC" "oom=${OOM:--}" "overlaps=$OV" "$MPK" "$MEND" "$KEPT" >> "$MEMDIR/match_mem.tsv"
line=$(python3 "$HERE/score_digest.py" "$MD/stdout.log" --type $TYPE); drc=$?
[ $RC != 0 ] && ! grep -aq "CsvExecCommand : getall UTTeamInfo Score" "$MD/stdout.log" && { case "$OOM:$RC" in true:*) w="NOTJUDGED client-oom before the match";; *:139|*:134) w="NOTJUDGED client-crash rc=$RC before the match";; *) w="NA client did not run the match (rc=$RC)";; esac
  echo "SCORE-CHECK $w map=$M $MEM run=$MD" | tee "$MD/verdict.txt"; exit 4; }
# The client ended before the match was over: a FAIL from a match that was cut short is not a verdict on the map
# ("SCORE-CHECK NOTJUDGED client-oom ..." = killed by the container's memory cap, docker's OOMKilled; "... client-crash
# rc=N ..." = the client's own crash, e.g. rc 139 "Assertion failed: !bPostEvaluatingAnimation"; "... client-wall ..." = the
# wall limit; exit 4), never a FAIL; an OK stands (the capture was seen) and says so.  On the check hosts' integrated
# GPUs the client can reach the cap on any map, stock ones included: it says nothing about the map.
ks=$(echo "$line" | sed -n 's/.* last_game_s=\([0-9]*\).*/\1/p')
# A known client bug (client_bug) is never the map's failure, not even in the last seconds of the match.
BUG=; [ $RC != 0 ] && [ -f "$HERE/batch59_notjudged.sh" ] && BUG=$(. "$HERE/batch59_notjudged.sh"; client_bug "$MD/stdout.log")
if [ $RC != 0 ] && { [ "$OOM" = true ] || [ -n "$BUG" ] || [ "${ks:-0}" -lt $((SECS-10)) ]; }; then
  if [ "$OOM" = true ]; then kn="client-oom"; elif [ -n "$BUG" ]; then kn="client-bug $BUG rc=$RC"; elif [ $RC = 124 ] || { [ $RC = 137 ] && [ $WALL -ge $((SECS*3+300)) ]; }; then kn="client-wall"; else kn="client-crash rc=$RC"; fi
  kn="$kn at game second ${ks:-?} of $SECS"
  if [ $drc = 0 ]; then line="$line killed=yes ($kn)"; else line="SCORE-CHECK NOTJUDGED $kn; cut-short match said: ${line#SCORE-CHECK }"; drc=4; fi
fi
echo "$line map=$M $MEM type=$TYPE secs=$SECS overlaps=$OV run=$MD" | tee "$MD/verdict.txt"
exit $drc
