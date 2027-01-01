#!/usr/bin/env bash
# Shared, host-portable configuration for every mapport script.  Source it.
# Every path is an env var with the host-d default, so the pipeline moves to
# another build host (host-b) by exporting these, not by editing scripts.
: "${MAPPORT_UE:=$HOME/workspace/ue58}"                 # UE5.8 engine + UT project root
: "${MAPPORT_CONTENT:=$HOME/workspace/ut4editor/extracted/UnrealTournamentEditor/UnrealTournament/Content}"
: "${MAPPORT_UEHOME:=$HOME/workspace/ue58-home}"        # editor \$HOME (DDC, config)
# Engine version: auto-detected from the tree (Engine/Build/Build.version), or
# forced with MAPPORT_UE_VERSION=5.9.  Supported: 5.8, 5.9.  The legs read it
# through ue_compat.py (which prefers the running editor's own version).
if [ -z "${MAPPORT_UE_VERSION:-}" ] && [ -f "$MAPPORT_UE/Engine/Build/Build.version" ]; then
  MAPPORT_UE_VERSION=$(python3 -c 'import json,sys; v=json.load(open(sys.argv[1])); print("%d.%d" % (v["MajorVersion"], v["MinorVersion"]))' "$MAPPORT_UE/Engine/Build/Build.version" 2>/dev/null || true)
fi
: "${MAPPORT_UE_VERSION:=5.8}"
case "$MAPPORT_UE_VERSION" in 5.8|5.9) ;; *) echo "mapport: engine $MAPPORT_UE_VERSION is untested (supported: 5.8, 5.9)" >&2;; esac
export MAPPORT_UE_VERSION
if [ -z "${MAPPORT_DATA:-}" ]; then   # not set by the host's own env file: the default comes from the local host file (not in git)
  _HD="$(cd "$(dirname "${BASH_SOURCE[0]:-$0}")" && pwd)"; for _p in "$_HD" "$_HD/.." "$_HD/../.." "$_HD/../../.."; do [ -f "$_p/hostenv.sh" ] && { . "$_p/hostenv.sh"; break; }; done
  type hostenv_need >/dev/null 2>&1 || { echo "mapport_env.sh: MAPPORT_DATA is not set and hostenv.sh was not found next to the scripts" >&2; return 78 2>/dev/null || exit 78; }
  hostenv_need DATA_ROOT_DEFAULT; MAPPORT_DATA=$DATA_ROOT_DEFAULT
fi
: "${MAPPORT_DATA:?}"                                   # bind-mounted 1:1 into the container
: "${MAPPORT_WORK:=$MAPPORT_DATA/work-mapport}"         # batch workdir (scripts + per-map logs)
: "${MAPPORT_RECOVERED:=$MAPPORT_DATA/recovered}"       # per-map export bundles
: "${MAPPORT_PAKS:=$MAPPORT_DATA/ut4-archive/blitz-maps/paks}"
: "${MAPPORT_EDITOR_IMAGE:=ut4-mapport-editor:latest}"  # docker/Dockerfile.editor
# Memory cap for every editor/cook/lightmass container.  The build host also
# runs unrelated VMs: the cap + oom-score-adj make the CONTAINER the OOM victim,
# never a VM.  memory-swap == memory => the container cannot push the host
# further into swap.
: "${MAPPORT_MEM:=8g}"
: "${MAPPORT_CPUS:=12}"
: "${MAPPORT_WORKDIR:=$MAPPORT_WORK}"                    # name the audit/gate legs read
export MAPPORT_WORKDIR
# The scripts of this run: a job's own copy (job_scripts.sh, set by tools/batch59/reconvert_map.sh), so that an install never changes a build half way.
# Not set = the live work dir.  Per-map data, logs and lists stay in MAPPORT_WORK.
SC="${MAPPORT_SCRIPTS:-$MAPPORT_WORK}"
# MAPPORT_DOCKER_EXTRA: host-wide extra `docker run` args (e.g. scratch mounts over
# the engine tree's Saved/ dirs when the tree is shared and must stay untouched).
export MAPPORT_UE MAPPORT_CONTENT MAPPORT_UEHOME MAPPORT_DATA MAPPORT_WORK \
       MAPPORT_RECOVERED MAPPORT_PAKS MAPPORT_EDITOR_IMAGE MAPPORT_MEM MAPPORT_CPUS

# Shared derived data cache (optional).  MAPPORT_DDC=/mnt/ut4-ddc (set it in mapport_host.env) makes every editor
# container reuse the LAN-shared DDC (host-b:/mnt/nvme/ut4/ddc-shared): texture/mesh/shader derived data and
# lightmap-prep builds are computed once and reused by every host.  It is only used when the share is really mounted
# (marker file $MAPPORT_DDC/.ut4-ddc); otherwise nothing changes and the local DDC is used.  UE on Linux ignores the
# UE-SharedDataCachePath env var, so the cache graph + path go on the editor command line (MAPPORT_DDC_ARGS, also
# appended to MAPPORT_EDITOR_ARGS).  5.8's Default graph already has a filesystem Shared store; 5.9's does not.
: "${MAPPORT_DDC:=}"
MAPPORT_DDC_ARGS=""
# an older copy of this file (the clone's, read first by reconvert_map.sh) may have put its cache graph into the arguments already: take it out, this file's own goes in below
MAPPORT_EDITOR_ARGS="$(printf '%s' "${MAPPORT_EDITOR_ARGS:-}" | sed -E 's/ ?-DDC=\([^ ]*\)//g; s# ?-SharedDataCachePath=[^ ]*##g; s# ?-LocalDataCachePath=[^ ]*##g')"
if [ -n "$MAPPORT_DDC" ]; then
  if timeout 20 test -f "$MAPPORT_DDC/.ut4-ddc" 2>/dev/null; then
    # No Zen layer (2026-12-26): the cache server of one container is invisible to the next (own process space, shared home), so nearly every editor start waited
    # 30 s for it and then went on without it: 243 minutes of waiting in 90 minutes of a host with 6 lanes.  The file caches hold the same data.
    case "$MAPPORT_UE_VERSION" in 5.9) _g='(ProjectPak,EnginePak,Shared)';; *) _g=Default;; esac
    # MAPPORT_DDC_LOCAL=<writable dir under MAPPORT_DATA> (host file): a host that mounts the shared cache read-only needs a layer of its own, or whatever the share
    # lacks is computed again at EVERY editor start (two hosts did that until 2026-12-26: "create dir ... failed: Read-only file system" in every log)
    _l=""
    if [ -n "${MAPPORT_DDC_LOCAL:-}" ] && [ "$MAPPORT_UE_VERSION" = 5.9 ] && mkdir -p "$MAPPORT_DDC_LOCAL" 2>/dev/null; then
      _g='(ProjectPak,EnginePak,Local,Shared)'; _l=" -LocalDataCachePath=$MAPPORT_DDC_LOCAL"
    fi
    MAPPORT_DDC_ARGS="-DDC=$_g -SharedDataCachePath=$MAPPORT_DDC$_l"
    # idempotent: this file is sourced again by every nested script, and docker
    # rejects a duplicated mount point
    case " ${MAPPORT_DOCKER_EXTRA:-} " in *" $MAPPORT_DDC:$MAPPORT_DDC "*) ;; *)
      MAPPORT_DOCKER_EXTRA="${MAPPORT_DOCKER_EXTRA:-} -v $MAPPORT_DDC:$MAPPORT_DDC";; esac
    case " ${MAPPORT_EDITOR_ARGS:-} " in *" -SharedDataCachePath=$MAPPORT_DDC "*) ;; *)
      MAPPORT_EDITOR_ARGS="${MAPPORT_EDITOR_ARGS:-} $MAPPORT_DDC_ARGS";; esac
    export MAPPORT_DOCKER_EXTRA MAPPORT_EDITOR_ARGS
  else
    echo "mapport: shared DDC $MAPPORT_DDC not mounted - using the local DDC only" >&2
  fi
fi
export MAPPORT_DDC MAPPORT_DDC_ARGS

# BSP collision and the physics DDC.  In this engine every BSP body setup that a geometry rebuild (e.g. the one a
# lighting build runs) invalidates gets the SAME BodySetupGuid, and UModelComponent has no mesh id, so all of a
# level's BSP components share one physics DDC key: above p.BodySetupSkipDDCThreshold (16384 BSP vertices) they all
# load the first component's collision and players fall through the floor (DM-DeckTest, DM-Mik14b, DM-OrbitalDebris,
# real-source FR-Blackstone).  Until the engine patch (tools/batch59/bsp-bodysetup-guid.patch) is in the editor,
# every editor/cook leg builds body setups locally instead of through the DDC.
: "${MAPPORT_COLLISION_ARGS:=-ini:Engine:[ConsoleVariables]:p.BodySetupSkipDDCThreshold=2000000000}"
case " ${MAPPORT_EDITOR_ARGS:-} " in *"p.BodySetupSkipDDCThreshold"*) ;; *)
  MAPPORT_EDITOR_ARGS="${MAPPORT_EDITOR_ARGS:-} $MAPPORT_COLLISION_ARGS";; esac
export MAPPORT_COLLISION_ARGS MAPPORT_EDITOR_ARGS

# The build host may be memory-starved by co-hosted VMs: a userspace OOM
# killer (earlyoom/systemd-oomd) then SIGTERMs the editor mid-leg (exit 143)
# and the leg silently yields no verdict.  mapport_wait_mem blocks until
# MAPPORT_MIN_AVAIL_MB is available (gives up after MAPPORT_MEM_WAIT_S and
# launches anyway); the launchers retry a 143/137 exit once after waiting.
: "${MAPPORT_MIN_AVAIL_MB:=5000}"
: "${MAPPORT_MEM_WAIT_S:=300}"
# mapport_wait_mem [min MB]: the threshold defaults to MAPPORT_MIN_AVAIL_MB; the light bake passes MAPPORT_BAKE_MIN_AVAIL_MB (e.g. 18000, the other legs 12000)
mapport_wait_mem() {
  local t=0 a want="${1:-$MAPPORT_MIN_AVAIL_MB}"
  while :; do
    a=$(awk '/MemAvailable/{print int($2/1024)}' /proc/meminfo)
    [ "${a:-0}" -ge "$want" ] && { [ $t -gt 0 ] && echo "mapport: waited ${t}s for ${want}MB free memory" >&2; return 0; }
    [ $t -ge "$MAPPORT_MEM_WAIT_S" ] && { echo "mapport: only ${a}MB available after ${t}s wait - launching anyway" >&2; return 1; }
    sync; sleep 20; t=$((t+20))
  done
}
# mapport_wait_budget <cap>: MAPPORT_RAM_BUDGET_MB (host file; unset = off) is what the caps of ALL build containers of a host (and of the client runs of client_guard.sh, ut4view-*) may add up to.  Every start goes through it,
# lanes, proofs and one-off jobs alike, and waits until its own cap fits (free memory alone lied: a neighbour had not grown yet, 2026-12-26).  It never starts anyway;
# with no other build container running it goes at once.
mapport_mb() { echo "$1" | awk '{v=tolower($1); n=v+0; if(v~/g/)n*=1024; print int(n)}'; }
mapport_wait_budget() {
  [ -n "${MAPPORT_RAM_BUDGET_MB:-}" ] || return 0
  local own used names t=0; own=$(mapport_mb "$1")
  while :; do
    names=$(docker ps --format '{{.Names}}' | grep -E '^ut4-(mapport|rebake)|^ut4view-' || true); [ -n "$names" ] || return 0
    used=$(docker inspect -f '{{.HostConfig.Memory}}' $names 2>/dev/null | awk '{s+=$1}END{print int(s/1048576)}')
    [ $(( ${used:-0} + own )) -le "$MAPPORT_RAM_BUDGET_MB" ] && return 0
    [ $((t % 600)) -eq 0 ] && echo "mapport: waiting, caps in use ${used} MB + own ${own} MB > budget $MAPPORT_RAM_BUDGET_MB MB" >&2
    sleep 15; t=$((t+15))
  done
}
# mapport_rw <path>...: write rights for the owner on files and folders (-R).  Every copy that PUTS BACK or STAGES a level or asset (cp -p, cp -a, rsync -a, shutil.copy2 carry the
# mode of the source along) calls it afterwards: a level that came back as r--r--r-- was skipped by every commandlet without an error (FR-Mars 2026-12-26, "Skipping read-only file").
mapport_rw() { local p; for p in "$@"; do [ -e "$p" ] && chmod -R u+w "$p" 2>/dev/null; done; return 0; }
# mapport_write_probe: before a build, in a one-second container with the editor's own mounts, every folder the build writes to takes a file.  0 = all writable;
# 1 = one line "WRITE-PROBE FAIL <folder>..." on stdout (the caller ends the build with exit 29 WRONG-HOST: the queue gives the map to another host, no try used).
# Folders (inside the container): Content/RecoveredMaps (writable on every host, also the lent ones), the project Saved folder, /uehome, the recovered and work folders, the local DDC
# layer; and unless the host's content is read-only by design (MAPPORT_CONTENT_RO=1): a NEW folder under Content/MyContent and under Content/Maps (the recover steps save map-own
# assets there; on 2026-12-26 six recover steps of the lent laptop failed on exactly these, every top-level Content folder but RecoveredMaps being a read-only mount there).
# An entry ending in /+ means "make a new folder in it, write, remove it again".  MAPPORT_WRITE_PROBE_DIRS replaces the list (tests), MAPPORT_WRITE_PROBE=0 switches it off.
mapport_write_probe() {
  [ "${MAPPORT_WRITE_PROBE:-1}" = 0 ] && return 0
  local dirs out rc
  if [ -n "${MAPPORT_WRITE_PROBE_DIRS:-}" ]; then dirs="$MAPPORT_WRITE_PROBE_DIRS"
  else dirs="/ue/UnrealTournament/Content/RecoveredMaps /ue/UnrealTournament/Saved /uehome $MAPPORT_RECOVERED $MAPPORT_WORK${MAPPORT_DDC_LOCAL:+ $MAPPORT_DDC_LOCAL}"
    [ "${MAPPORT_CONTENT_RO:-0}" = 1 ] || dirs="$dirs /ue/UnrealTournament/Content/MyContent/+ /ue/UnrealTournament/Content/Maps/+"; fi
  out=$(timeout "${MAPPORT_WRITE_PROBE_SECS:-90}" docker run --rm --network none --memory 256m --cpus 1 \
    -v "$MAPPORT_UE:/ue" -v "$MAPPORT_CONTENT:/ue/UnrealTournament/Content" -v "$MAPPORT_DATA:$MAPPORT_DATA" -v "$MAPPORT_UEHOME:/uehome" -w /ue -u "$(id -u):$(id -g)" -e HOME=/uehome \
    ${MAPPORT_DOCKER_ARGS:-} ${MAPPORT_DOCKER_EXTRA:-} --entrypoint sh "$MAPPORT_EDITOR_IMAGE" \
    -c 'bad=""; for d in "$@"; do case "$d" in */+) n="${d%/+}/_wprobe.$$"; if mkdir -p "$n" 2>/dev/null && ( : > "$n/f" ) 2>/dev/null; then rm -rf "$n"; else rm -rf "$n" 2>/dev/null; bad="$bad ${d%/+}"; fi;;
      *) mkdir -p "$d" 2>/dev/null; t="$d/.wprobe.$$"; if ( : > "$t" ) 2>/dev/null; then rm -f "$t"; else bad="$bad $d"; fi;; esac; done; [ -z "$bad" ] || { echo "WRITE-PROBE FAIL$bad"; exit 1; }' _ $dirs 2>&1); rc=$?
  if [ $rc != 0 ]; then echo "${out:-WRITE-PROBE FAIL the probe container did not run (rc $rc)}" | tail -n 1; return 1; fi
  return 0
}
# ---- list of the pristine hashes of the stock content (path<TAB>sha256, or a tree_guard manifest): the grid rule "as in the original" (collision_qa.py, grid_rule.py)
# counts a pass-through on a stock mesh only when the mesh file equals the pristine one.  MAPPORT_PRISTINE_SRC = the list on this host (the tree guard's manifest where one exists); it is copied into the
# work dir, which the editor container sees.  No list = the rule stays off and the cells fail as before (the reason is in the collision check's GRID-NOT-ORIGINAL lines).
if [ -z "${MAPPORT_PRISTINE_SUMS:-}" ]; then
  if [ -n "${MAPPORT_PRISTINE_SRC:-}" ] && [ -f "$MAPPORT_PRISTINE_SRC" ]; then
    cmp -s "$MAPPORT_PRISTINE_SRC" "$MAPPORT_WORK/pristine-sums.tsv" 2>/dev/null || cp "$MAPPORT_PRISTINE_SRC" "$MAPPORT_WORK/pristine-sums.tsv" 2>/dev/null
    [ -f "$MAPPORT_WORK/pristine-sums.tsv" ] && export MAPPORT_PRISTINE_SUMS="$MAPPORT_WORK/pristine-sums.tsv"
  else
    echo "PRISTINE-LIST none (MAPPORT_PRISTINE_SRC unset or missing): the grid rule 'as in the original' is off, as before" >&2
  fi
fi
# ---- a build step that did not run is never DONE (notrun.py).  One file per job (MAPPORT_NOTRUN_FILE: the lane hands it down, the drivers make their own when run by hand): a line per
# step that was refused (memory gate), not started (docker 125 to 127) or ended without its done marker.  A later successful run of the same step removes its line; at the end of the job
# the lane / reconvert_map.sh looks: any line left (not on the allowlist in notrun.py) = TROUBLE "step not run: names", also with rc 0.
export MAPPORT_NOTRUN_PY="${MAPPORT_NOTRUN_PY:-$(dirname "${BASH_SOURCE[0]}")/notrun.py}"
_notrun_py() { local p="$MAPPORT_NOTRUN_PY"; [ -f "$p" ] || p="${SC:-${MAPPORT_WORK:-.}}/notrun.py"
  [ -f "$p" ] && { echo "$p"; return 0; }
  echo "NOTRUN-TOOL notrun.py not found ($MAPPORT_NOTRUN_PY): the step records are OFF for this start" >&2; return 1; }
notrun_init() { [ -n "${MAPPORT_NOTRUN_FILE:-}" ] && return 0; MAPPORT_NOTRUN_FILE="$1"; mkdir -p "$(dirname "$1")" 2>/dev/null; : > "$1"; export MAPPORT_NOTRUN_FILE; }
notrun_add() { [ -n "${MAPPORT_NOTRUN_FILE:-}" ] || return 0; local p; p=$(_notrun_py) || return 0; python3 "$p" add "$1" "$2" ${3:+--infra}; }
notrun_clear() { [ -n "${MAPPORT_NOTRUN_FILE:-}" ] || return 0; local p; p=$(_notrun_py) || return 0; python3 "$p" clear "$1"; }
# lvc_guard <the LIGHT-VALUES-CHECK line or empty>: the check of every author lamp against the finished level is a step like any other.  OK = its line is cleared; FAIL, a line of
# another kind, or NO line (the leg did not run / did not finish, or the script is missing) = a line "light_values_check" in the job's notrun file: the build ends as TROUBLE with the step's name,
# never DONE (main's rule: a step that did not run is never DONE).
lvc_guard() { case "${1:-}" in
    "LIGHT-VALUES-CHECK OK"*) notrun_clear light_values_check;;
    "") notrun_add light_values_check "no LIGHT-VALUES-CHECK line: the check did not run or did not finish";;
    *) notrun_add light_values_check "$(printf '%s' "$1" | cut -c1-200)";;
  esac; return 0; }
_mt() { stat -c %y "$1" 2>/dev/null || stat -f %Fm "$1" 2>/dev/null; }      # a file's mtime (GNU, else BSD: the tests run on a Mac too)
notrun_has() { [ -s "${MAPPORT_NOTRUN_FILE:-/nonexistent}" ] && awk -F'\t' -v s="$1" '$1==s{f=1}END{exit !f}' "$MAPPORT_NOTRUN_FILE"; }
# notrun_finish <step> <status file or empty> <its mtime before the start> <rc>: after an editor leg.  A refused / not started step keeps the line the start wrote; else a leg with a status file
# must have written its done marker (done, or quitting for the ticking-loop legs) in THIS run.
notrun_finish() { local step="$1" st="$2" m0="$3" rc="$4"
  notrun_has "$step" && return 0
  if [ -n "$st" ]; then
    if [ ! -f "$st" ]; then notrun_add "$step" "no status file was written (rc $rc)"
    elif [ -n "$m0" ] && [ "$(_mt "$st")" = "$m0" ]; then notrun_add "$step" "its status file was not written by this run (rc $rc)"
    elif ! grep -aqE '^(done|quitting)' "$st"; then notrun_add "$step" "ended without its done marker (rc $rc)"
    else notrun_clear "$step"; fi
  else notrun_clear "$step"; fi
  return 0; }
# the guard script (runs first in the container; $@ = the real command).  98 = the private way is not in place.
DDCP_GUARD='for p in $DDCP_CHECK; do [ -f "$p/.ddc-private" ] || { echo "DDC-COLLISION FAIL mount missing at $p" >&2; exit 98; }; done
for p in $DDCP_FORBID; do [ ! -e "$p" ] || { echo "DDC-COLLISION FAIL shared store reachable at $p" >&2; exit 98; }; done
echo "DDC-COLLISION $DDCP_MODE $DDCP_WHERE" >&2
exec "$@"'
# mapport_docker <container-name> <args...>: run something inside the editor
# image with the engine at /ue, the uncooked content tree mounted over the
# project Content dir, and the data volume at its host path.
mapport_docker() {
  local name="$1${MAPPORT_WORKER_ID:+-w$MAPPORT_WORKER_ID}"; shift      # several workers on one host must not share (and kill) each other's containers
  docker rm -f "$name" >/dev/null 2>&1
  # the memory gate (mem_gate.py): the sum of the expected peaks of all our containers that run or are about to start, plus this one, must stay within RAM minus 8 GB, and the
  # decision and the reservation are made under one lock per host.  MEMGATE_JOB (set by the lane) lets the steps of one job take over the job's reservation.
  # MAPPORT_MEMGATE=0 = the old static budget only.
  local _mg="" _mgrc=0 _mgpy _nstep; _mgpy="${MAPPORT_MEMGATE_PY:-$(dirname "${BASH_SOURCE[0]}")/mem_gate.py}"; _nstep="${MAPPORT_NOTRUN_STEP:-${name%-w*}}"
  # a gate that cannot find its script says so in the log (2026-12-26: a child shell found mem_gate.py only through the current folder and the gate was silently skipped)
  [ "${MAPPORT_MEMGATE:-1}" != 0 ] && [ ! -f "$_mgpy" ] && echo "MEMGATE-SKIPPED: mem_gate.py not found at $_mgpy: this start is NOT gated (the old static budget only)" >&2
  if [ "${MAPPORT_MEMGATE:-1}" != 0 ] && [ -f "$_mgpy" ] && command -v python3 >/dev/null 2>&1; then
    _mg=$(python3 "$_mgpy" reserve --mb "$(mapport_mb "$MAPPORT_MEM")" --step "${MAPPORT_STEP:-${name%-w*}}" --size "${MAPPORT_SIZE:-}" --name "$name" ${MEMGATE_JOB:+--job "$MEMGATE_JOB"} --pid $$) || { _mgrc=$?; notrun_add "$_nstep" "the memory gate refused the start (rc $_mgrc)" infra; return $_mgrc; }
  else mapport_wait_budget "$MAPPORT_MEM"; fi
  # MAPPORT_START_GAP_S=N (default unset = off): no two container starts of this host within N seconds (an editor start is a CPU/heat burst on a small machine).
  # One stamp file + one lock per host (MAPPORT_START_LOCK, default /tmp/ut4-start.lock); the lock is held only while the gap is waited out, NOT while the container runs.
  if [ "${MAPPORT_START_GAP_S:-0}" -gt 0 ] 2>/dev/null && command -v flock >/dev/null 2>&1; then
    local sl="${MAPPORT_START_LOCK:-/tmp/ut4-start.lock}" last now gap
    ( exec 7>"$sl"; flock 7; last=$(cat "$sl.stamp" 2>/dev/null || echo 0); now=$(date +%s); gap=$(( last + MAPPORT_START_GAP_S - now ))
      [ "$gap" -gt 0 ] && sleep "$gap"; date +%s > "$sl.stamp" ) 7>&-
  fi
  # every editor its own shader worker directory (inside its container): the default one, Intermediate/Shaders/tmp, is shared by all editors of a host, and
  # one editor's end deleted another one's files in the middle of a light bake (FR-Rooftops: ShaderCompilerThreadRunnable bDeletedOutput)
  case "${1:-}" in *UnrealTournamentEditor*) set -- "$@" -ShaderWorkingDir=/tmp/ut4shaders/;; esac
  # No network by default: nothing in the pipeline needs one (Lightmass/Swarm
  # talk over the container's own loopback), and with a network the engine's
  # CrashReportClient uploads crash reports of this project to Epic.
  # collision records: private (default) = the two collision buckets of every store are hidden behind the job's empty folders (see ddc_private_args); the guard that runs first in the
  # container checks the mounts, logs one line "DDC-COLLISION private|shared <path>" and then execs the command.  UT4_DDC_COLLISION=shared = the old way (line only).
  local _dm=shared _dw="${MAPPORT_DDC:-none}" _dx=() _dc="" _gd=()
  if [ "${UT4_DDC_COLLISION:-private}" = private ]; then
    if ddc_private_args; then
      if [ ${#_DDCP_ARGS[@]} = 0 ]; then echo "DDC-COLLISION private none (no store to hide)" >&2
      else _dm=private; _dw="$_DDCP_WHERE"; _dx=("${_DDCP_ARGS[@]}"); _dc="$_DDCP_CHECK"; fi
    else
      [ -z "$_mg" ] || python3 "$_mgpy" release "$_mg" >/dev/null 2>&1
      notrun_add "$_nstep" "DDC-COLLISION private folders could not be made" infra; return 98
    fi
  fi
  if [ "$_dm" = private ] || [ -n "${MAPPORT_DDC_ARGS:-}" ]; then
    [ -z "${MAPPORT_DDC_PRIV_DIR:-}" ] || echo "DDC-COLLISION $_dm $_dw" >> "$MAPPORT_DDC_PRIV_DIR/ddc-collision.log"
    [ "$_dm" = private ] || { echo "DDC-COLLISION shared $_dw" >&2; }
    _gd=(--entrypoint sh -e "DDCP_MODE=$_dm" -e "DDCP_WHERE=$_dw" -e "DDCP_CHECK=$_dc" -e "DDCP_FORBID=${MAPPORT_DDC_FORBID:-}")
  fi
  docker run --rm --name "$name" --network "${MAPPORT_DOCKER_NET:-none}" \
    --memory "$MAPPORT_MEM" --memory-swap "$MAPPORT_MEM" --oom-score-adj 1000 \
    --cpus "$MAPPORT_CPUS" \
    -v "$MAPPORT_UE:/ue" -v "$MAPPORT_CONTENT:/ue/UnrealTournament/Content" \
    -v "$MAPPORT_DATA:$MAPPORT_DATA" \
    -v "$MAPPORT_UEHOME:/uehome" -w /ue -u "$(id -u):$(id -g)" -e HOME=/uehome \
    --env-file <(env | grep "^MAPPORT_" || true) \
    ${MAPPORT_DOCKER_ARGS:-} ${MAPPORT_DOCKER_EXTRA:-} \
    ${_dx[@]+"${_dx[@]}"} ${_gd[@]+"${_gd[@]}"} \
    "$MAPPORT_EDITOR_IMAGE" ${_gd[@]+-c "$DDCP_GUARD" _} "$@" || _mgrc=$?
  [ -z "$_mg" ] || python3 "$_mgpy" release "$_mg" >/dev/null 2>&1
  case $_mgrc in 98) notrun_add "$_nstep" "DDC-COLLISION the private collision folders are not in place (guard exit 98)" infra;; 125|126|127) notrun_add "$_nstep" "the container did not start (docker rc $_mgrc)" infra;; 0) [ -z "${MAPPORT_NOTRUN_STEP:-}" ] || notrun_clear "$_nstep";; esac
  return $_mgrc
}

# ---- private collision records (UT4_DDC_COLLISION=private, the DEFAULT; =shared restores the old behaviour) -------------------------------------------------------------------
# The shared derived-data store carried bad collision records (a bulk rewrite of the shared collision-fix meshes): nav built from them had no lift links.  Shaders, textures and mesh
# render data stay shared; the two collision buckets (LegacyChaosGeometryData, LegacyNavCollision) of every store root the editor can read are hidden behind EMPTY folders of the
# job (a bind mount over Buckets/<bucket>).  Roots: the shared store (MAPPORT_DDC, same path inside the container), the engine's local store (/ue/Engine/DerivedDataCache, when
# the host has it) and MAPPORT_DDC_LOCAL; MAPPORT_DDC_HIDE_EXTRA="hostdir:containerdir ..." adds more.  The folders belong to the job: ddc_private_begin makes them (once per
# job; the steps of the job share them, so the cook reuses what nav built), ddc_private_end removes them (only the process that made them).  Every editor start (mapport_docker)
# runs a guard first: marker file in every hidden bucket, nothing at MAPPORT_DDC_FORBID (paths that must NOT exist in the container) = else exit 98, a step that did not run.
MAPPORT_DDC_HIDE_BUCKETS="${MAPPORT_DDC_HIDE_BUCKETS:-LegacyChaosGeometryData LegacyNavCollision}"
export MAPPORT_DDC_HIDE_BUCKETS DDCP_GUARD   # run_editor_mainloop.sh calls mapport_docker in a child shell that has the functions but only the exported variables
ddc_private_base() { echo "${MAPPORT_DDC_PRIV_BASE:-${MAPPORT_DATA:-/tmp}/ddc-private}"; }
ddc_private_begin() {   # [label]: make the job's folder unless one exists; the caller ends it (trap EXIT) with ddc_private_end
  [ "${UT4_DDC_COLLISION:-private}" = private ] || return 0
  [ -n "${MAPPORT_DDC_PRIV_DIR:-}" ] && [ -d "$MAPPORT_DDC_PRIV_DIR" ] && return 0
  local b d l; b=$(ddc_private_base); mkdir -p "$b" 2>/dev/null || { echo "DDC-COLLISION cannot make $b" >&2; return 1; }
  # folders of jobs that died without their end (older than a day, own prefix only, owner process gone)
  for d in "$b"/job-*; do [ -d "$d" ] || continue; [ -n "$(find "$d" -maxdepth 0 -mtime +0 2>/dev/null)" ] || continue
    l=$(cat "$d/.owner" 2>/dev/null); [ -n "$l" ] && [ -d "/proc/$l" ] && continue; rm -rf "$d"; done
  l=$(printf '%s' "${1:-job}" | tr -c 'A-Za-z0-9_.-' '_')
  d=$(mktemp -d "$b/job-$l.XXXXXX") || return 1
  echo $$ > "$d/.owner"; : > "$d/.start"
  export MAPPORT_DDC_PRIV_DIR="$d" MAPPORT_DDC_PRIV_OWNER=$$
}
ddc_private_end() {     # only the process that made the folder removes it, and only below the base, under the job- prefix
  [ -n "${MAPPORT_DDC_PRIV_DIR:-}" ] && [ "${MAPPORT_DDC_PRIV_OWNER:-}" = "$$" ] || return 0
  case "$MAPPORT_DDC_PRIV_DIR" in "$(ddc_private_base)"/job-*) rm -rf "$MAPPORT_DDC_PRIV_DIR";; esac
  unset MAPPORT_DDC_PRIV_DIR MAPPORT_DDC_PRIV_OWNER
}
# ddc_private_fresh <bucket>: the job's private folders of that bucket start empty again (the records so far are moved aside, not mounted any more).  The cook needs it for
# LegacyNavCollision: an editor step that loads a mesh before its physics mesh is there leaves an EMPTY navigation collision under (body guid, render key), both of which depend
# on the content only, and the cook then ships that stub (collision guard "NAV: <mesh> EMPTY").  A cook with an empty bucket builds it from the loaded mesh.
ddc_private_fresh() {
  local d
  [ -n "${MAPPORT_DDC_PRIV_DIR:-}" ] && [ -d "$MAPPORT_DDC_PRIV_DIR" ] || return 0
  case "$MAPPORT_DDC_PRIV_DIR" in "$(ddc_private_base)"/job-*) ;; *) return 0;; esac
  for d in "$MAPPORT_DDC_PRIV_DIR"/*/"$1"; do
    [ -d "$d" ] || continue
    rm -rf "$d.before" && mv "$d" "$d.before" || { echo "DDC-COLLISION cannot empty $d" >&2; return 1; }
  done
}
# ddc_private_args: sets _DDCP_ARGS (docker -v list, a bash array), _DDCP_CHECK (container folders that must hold the marker), _DDCP_WHERE (the line's path); returns 1 = cannot (message on stderr)
ddc_private_args() {
  _DDCP_ARGS=(); _DDCP_CHECK=""; _DDCP_WHERE=""
  local roots r hd cd tag b sub n=0 x
  roots=()
  [ -n "${MAPPORT_DDC_ARGS:-}" ] && roots+=("shared|$MAPPORT_DDC|$MAPPORT_DDC")
  [ -d "${MAPPORT_UE:-/nonexistent}/Engine/DerivedDataCache/Buckets" ] && roots+=("engine|$MAPPORT_UE/Engine/DerivedDataCache|/ue/Engine/DerivedDataCache")
  [ -n "${MAPPORT_DDC_LOCAL:-}" ] && [ -d "$MAPPORT_DDC_LOCAL/Buckets" ] && roots+=("local|$MAPPORT_DDC_LOCAL|$MAPPORT_DDC_LOCAL")
  for x in ${MAPPORT_DDC_HIDE_EXTRA:-}; do roots+=("extra$((n+=1))|${x%%:*}|${x#*:}"); done
  [ ${#roots[@]} = 0 ] && return 0
  # stores to hide but no bucket names or no guard text (a child shell without the exported variables): never go on without the private folders
  [ -n "${MAPPORT_DDC_HIDE_BUCKETS:-}" ] && [ -n "${DDCP_GUARD:-}" ] || { echo "DDC-COLLISION no bucket list or guard in this shell" >&2; return 1; }
  ddc_private_begin "${MAPPORT_STEP:-job}" || return 1
  _DDCP_WHERE="$MAPPORT_DDC_PRIV_DIR"
  for r in "${roots[@]}"; do
    IFS='|' read -r tag hd cd <<< "$r"
    for b in $MAPPORT_DDC_HIDE_BUCKETS; do
      sub="$MAPPORT_DDC_PRIV_DIR/$tag/$b"; mkdir -p "$sub" && chmod 0777 "$sub" && : > "$sub/.ddc-private" || { echo "DDC-COLLISION cannot make $sub" >&2; return 1; }
      [ -d "$hd/Buckets/$b" ] || mkdir -p "$hd/Buckets/$b" 2>/dev/null || { echo "DDC-COLLISION no mount point $hd/Buckets/$b" >&2; return 1; }
      _DDCP_ARGS+=(-v "$sub:$cd/Buckets/$b"); _DDCP_CHECK="$_DDCP_CHECK $cd/Buckets/$b"
    done
  done
  return 0
}
# ddc_collision_check <log>...: after a job.  Prints "DDC-COLLISION TROUBLE ..." lines and returns 1 when a log says the cache graph had no usable store, or (private mode) the job's record
# shows a start without the private way.  Logs older than the job's folder are not looked at.
ddc_collision_check() {
  local f bad=0 ref=""; [ -n "${MAPPORT_DDC_PRIV_DIR:-}" ] && ref="$MAPPORT_DDC_PRIV_DIR/.start"
  for f in "$@"; do [ -f "$f" ] || continue
    [ -n "$ref" ] && [ -f "$ref" ] && [ ! "$f" -nt "$ref" ] && continue
    if grep -aq 'Cache graph has no readable or writable nodes' "$f" 2>/dev/null; then echo "DDC-COLLISION TROUBLE no store is readable or writable ($(basename "$f"))"; bad=1; fi
  done
  if [ "${UT4_DDC_COLLISION:-private}" = private ] && [ -n "${MAPPORT_DDC_PRIV_DIR:-}" ] && [ -f "$MAPPORT_DDC_PRIV_DIR/ddc-collision.log" ] && grep -aq '^DDC-COLLISION shared' "$MAPPORT_DDC_PRIV_DIR/ddc-collision.log"; then
    echo "DDC-COLLISION TROUBLE a step ran the shared way in a private job"; bad=1; fi
  return $bad
}

navmem_from_landscape() { # <land.txt>: 18g when the landscape has a block of 1 M triangles or more, or 3 M in all (FR-U-Party 5.6 M, FR-Mars 16 M, Decimatus: killed at 8 GB)
  python3 - "$1" <<'PY'
import re, sys
try: t = [int(x) for x in re.findall(r"tris=(\d+)", open(sys.argv[1], errors="ignore").read())]
except OSError: t = []
print("18g" if t and (max(t) >= 1000000 or sum(t) >= 3000000) else "")
PY
}
