#!/usr/bin/env bash
# push_job_fp.sh <Map> <first|full|repair> <worker id>      PUSH_JOB of a "push" lane for the lent laptop (rootless worker).
# Called by lane.sh; the exit code is the result:  0 built and delivered | 254 the build host is away / cannot start (the queue
# takes the map back WITHOUT using its infrastructure retry) | 1 the build failed | other = the build's own rc.
# Runs wherever the lane runs (the Mac now, host-a later: only the environment differs).  No address is stored here:
#   FP_SSH     ssh target of the laptop (an alias or user@host)            FP_BASE   its folder (parent of the per-worker dirs w<id>)
#   BH_SSH     ssh target of the batch host (host-a) or "local" when this runs ON it     BD   its mapport dir (default /mnt/nvme/ut4/mapport)
# Optional: FP_MIN_FREE_GB (keep this much free on the laptop's disk, default 20), FP_TTL_S (hard limit of one build, 14400),
#   FP_LEASE_S (the laptop ends the build itself when nobody has touched its lease file for this long, default 900),
#   FP_POLL (60), FP_LOST_MAX (consecutive failed polls = away, default 3), FP_BAKE_GPU (auto|none, default auto).
# The worker dir w<id> is a rootless worker set up with tools/batch59/rootless (rootless_worker_setup.sh) and a running guard.
# What it does: preflight (leftovers of an earlier lost job are removed), mapsrc over a pipe, the build DETACHED on the laptop under
#   nice 19 / ionice idle / the worker's container limits, a lease file the laptop checks (a vanished driver = the build is stopped
#   there within FP_LEASE_S; a hard time limit too), a poll loop, then the results over a pipe into a temp dir, checked, the old files
#   backed up, swapped in, and the record/hand-off steps on the batch host.  NOTHING is recorded or published before the whole result
#   is on the batch host and verified.  Repair jobs are refused (they need the build host's own level).
set -uo pipefail
if [ "${1:-}" = --check ]; then          # dry check of the worker's tools, no job: push_job_fp.sh --check <worker id>   (exit 0 = the host may take jobs)
  WID="${2:?worker id}"; : "${FP_SSH:?FP_SSH not set}" "${FP_BASE:?FP_BASE not set}"; WB="$FP_BASE/w$WID"
  SSHC=(-o BatchMode=yes -o ConnectTimeout=15 -o ServerAliveInterval=15 -o ServerAliveCountMax=3)
  C='cd '"$WB"' || exit 11; for f in rootless/rootless_run_map.sh rootless/rootless_guard.sh work-mapport/rebake.sh work-mapport/nav_editor_build.py ut4-map-converter/build_from_mapsrc.sh mapport_host.env; do [ -e $f ] || { echo MISSING $f; exit 12; }; done
    grep -q "2 \* specs().get" work-mapport/nav_editor_build.py || { echo OLD nav_editor_build.py; exit 13; }; grep -q ShaderWorkingDir work-mapport/mapport_env.sh || { echo OLD mapport_env.sh; exit 13; }
    docker image inspect ut4-mapport-editor:mesa24 >/dev/null 2>&1 || { echo NOIMAGE; exit 14; }; docker volume inspect ut4fp-ue59 ut4fp-content >/dev/null 2>&1 || { echo NOVOLUME; exit 15; }
    [ -e GUARD_TRIPPED ] && { echo GUARD_TRIPPED; exit 16; }; kill -0 $(cat state/guard.pid 2>/dev/null) 2>/dev/null || { echo NOGUARD; exit 17; }
    bash -n rootless/rootless_run_map.sh && echo "w'"$WID"' tools ok"'
  ssh "${SSHC[@]}" -n "$FP_SSH" "bash -c $(printf %q "$C")" 2>/dev/null; exit $?
fi
if [ "${1:-}" = --heat ]; then           # heat gate only, no job: push_job_fp.sh --heat <worker id>   (exit 0 = cool enough to start; 1 = wait; the lane asks BEFORE it claims a map)
  WID="${2:?worker id}"; : "${FP_SSH:?FP_SSH not set}" "${FP_BASE:?FP_BASE not set}"; WB="$FP_BASE/w$WID"
  if [ -n "${FP_HEAT_FAKE:-}" ]; then hv="$FP_HEAT_FAKE"        # test hook: "<mean> <max>"
  else hv=$(ssh -o BatchMode=yes -o ConnectTimeout=15 -o ServerAliveInterval=15 -o ServerAliveCountMax=3 -n "$FP_SSH" "bash -c $(printf %q "cd '$WB' 2>/dev/null && tail -n 12 state/guard.samples 2>/dev/null | sed -n 's/.* temp=\\([0-9]*\\)C.*/\\1/p' | awk '{s+=\$1; if(\$1>m)m=\$1; n++}END{if(n)printf \"%d %d\\n\", s/n, m; else print \"0 0\"}'")" 2>/dev/null | tail -n 1); fi
  [ -n "$hv" ] || { echo "no heat reading (ssh failed)"; exit 1; }
  set -- $hv; tm="$1"; tx="${2:-0}"
  if [ "$tm" -lt "${FP_START_MEAN_C:-85}" ] && [ "$tx" -le "${FP_START_MAX_C:-92}" ]; then echo "cool: mean $tm C peak $tx C"; exit 0; fi
  echo "hot: CPU mean $tm C / peak $tx C over the last minute (start below ${FP_START_MEAN_C:-85} / ${FP_START_MAX_C:-92})"; exit 1
fi
if [ "${1:-}" = --setcheck ]; then       # the installed script set of the worker is whole and is the commit it says: push_job_fp.sh --setcheck <worker id>  (exit 0 ok; 3 broken = the lane stops with a message, claims nothing)
  WID="${2:?worker id}"; : "${FP_SSH:?FP_SSH not set}" "${FP_BASE:?FP_BASE not set}"; WB="$FP_BASE/w$WID"
  C='cd '"$WB"'/work-mapport || { echo "no work-mapport"; exit 3; }; bad=""
    for f in mapport_env.sh rebake.sh job_scripts.sh stage_handoff.sh push_job_leg.sh reconvert_map.sh level_sha.sh handoff_fresh.sh; do [ -f $f ] || continue
      want=$(grep -a "	$f	" install.log | tail -n 1 | cut -f4); have=$( (sha256sum $f 2>/dev/null || shasum -a 256 $f) | cut -c1-16)
      [ -z "$want" ] || [ "$want" = "$have" ] || bad="$bad $f(installed $have, install.log says $want)"; done
    grep -q "^SC=" mapport_env.sh 2>/dev/null || bad="$bad mapport_env.sh(no SC=)"
    grep -q "^leg_done()" rebake.sh 2>/dev/null || bad="$bad rebake.sh(no leg_done)"
    if [ -n "$bad" ]; then echo "SET BROKEN on worker '"$WID"':$bad"; exit 3; fi; echo "set ok: $(tail -n 1 install.log | cut -f2)"'
  out=$(ssh -o BatchMode=yes -o ConnectTimeout=15 -n "$FP_SSH" "bash -c $(printf %q "$C")" 2>/dev/null); rc=$?; echo "$out" | tail -n 1; [ $rc = 3 ] && exit 3; [ $rc = 0 ] || exit 1; exit 0
fi
if [ "${1:-}" = --sync ]; then           # script set check/sync, no job: push_job_fp.sh --sync <worker id>   (the lane asks before every claim; see fp_sync.sh for the exit codes)
  exec bash "$(cd "$(dirname "${BASH_SOURCE[0]:-$0}")" && pwd)/fp_sync.sh" "${2:?worker id}"
fi
M="${1:?map}"; T="${2:?type}"; WID="${3:?worker id}"
JP="${TMPDIR:-/tmp}/fp-job-w$WID.pid"; echo $$ > "$JP"; trap 'rm -f "$JP"' EXIT      # fp_sync.sh asks this file whether a job of the worker runs (no pattern matching on process names)
: "${FP_SSH:?FP_SSH not set}" "${FP_BASE:?FP_BASE not set}" "${BH_SSH:?BH_SSH not set}"
BD="${BD:-/mnt/nvme/ut4/mapport}"; WB="$FP_BASE/w$WID"; LBL="${FP_LABEL:-a-fp$WID}"
MINFREE="${FP_MIN_FREE_GB:-20}"; TTL="${FP_TTL_S:-14400}"; LEASE="${FP_LEASE_S:-900}"; POLL="${FP_POLL:-60}"; LOSTMAX="${FP_LOST_MAX:-3}"
SSHO=(-o BatchMode=yes -o ConnectTimeout=15 -o ServerAliveInterval=15 -o ServerAliveCountMax=3)
RB="$BD/work-mapport/batch59"; W="$BD/work-mapport"
say() { echo "$(date -u +%FT%TZ) push_job_fp $M: $*"; }
away() { say "AWAY: $*"; exit 254; }
case "$T" in first|full|repair) ;; *) say "unknown job type $T"; exit 2;; esac
case "$M" in *[!A-Za-z0-9_+.-]*|"") say "bad map name"; exit 2;; esac
# the laptop's login shell is not bash: every command goes to bash -c, quoted by printf %q
fp() { ssh "${SSHO[@]}" -n "$FP_SSH" "bash -c $(printf %q "$1")"; }                     # 255 = the connection
fpin() { ssh "${SSHO[@]}" "$FP_SSH" "bash -c $(printf %q "$1")"; }                       # stdin passes through
if [ "$BH_SSH" = local ]; then bh() { bash -c "$1"; }; bhin() { bash -c "$1"; }
else bh() { ssh "${SSHO[@]}" -n "$BH_SSH" "$1"; }; bhin() { ssh "${SSHO[@]}" "$BH_SSH" "$1"; }; fi
# a job this host must not do: the map is kept off this host in the queue (bq not-on: no try used) and goes back (254)
refuse() { say "REFUSED: $*"; [ -z "${FP_HOST_NAME:-}" ] || bh "python3 '$W/auto/bq.py' --state '$RB/auto' not-on '$M' '$FP_HOST_NAME' '$(printf %s "$*" | tr -d "'\\" | cut -c1-120)'" >/dev/null 2>&1; exit 254; }      # FP_HOST_NAME = the lane's host name in the queue (env file, not in git)
pause_then_away() { sleep "${FP_BACKOFF:-120}"; away "$1"; }      # no claim/requeue spin while the laptop cannot take a job

# ---- preflight ------------------------------------------------------------------------------------------------------
pf=$(fp "cd '$WB' 2>/dev/null || { echo NODIR; exit 0; }; [ -e GUARD_TRIPPED ] && echo TRIPPED
  kill -0 \$(cat state/guard.pid 2>/dev/null) 2>/dev/null || { (setsid nohup nice -n 19 bash rootless/rootless_guard.sh '$WB' >> state/guard.out 2>&1 < /dev/null &); sleep 2; kill -0 \$(cat state/guard.pid 2>/dev/null) 2>/dev/null || echo NOGUARD; }
  t=0; for h in /sys/class/hwmon/hwmon*; do [ \"\$(cat \$h/name 2>/dev/null)\" = k10temp ] && t=\$((\$(cat \$h/temp1_input)/1000)); done; echo TEMP \$t
  tail -n 12 state/guard.samples 2>/dev/null | sed -n 's/.* temp=\\([0-9]*\\)C.*/\\1/p' | awk '{s+=\$1; if(\$1>m)m=\$1; n++}END{if(n)printf \"TEMPMEAN %d %d\\n\", s/n, m; else print \"TEMPMEAN 0 0\"}'
  awk '/MemAvailable/{print \"AVAIL\", int(\$2/1048576)}' /proc/meminfo
  df -Pk /home | awk 'END{print \"FREE\",int(\$4/1048576)}'") ; rc=$?
[ $rc -eq 255 ] && away "no ssh connection to the laptop"
[ -n "${FP_DEBUG_PF:-}" ] && { echo "$pf"; exit 0; }
case "$pf" in *NODIR*) pause_then_away "worker dir missing";; *TRIPPED*) pause_then_away "guard tripped";; *NOGUARD*) pause_then_away "guard not running";; esac
temp=$(printf '%s\n' "$pf" | awk '/^TEMP /{print $2}'); tmean=$(printf '%s\n' "$pf" | awk '/^TEMPMEAN/{print $2}'); tmax=$(printf '%s\n' "$pf" | awk '/^TEMPMEAN/{print $3}')
[ "${tmean:-0}" -lt "${FP_START_MEAN_C:-85}" ] && [ "${tmax:-0}" -le "${FP_START_MAX_C:-92}" ] || pause_then_away "CPU mean ${tmean} C / peak ${tmax} C over the last minute (start below ${FP_START_MEAN_C:-85} / ${FP_START_MAX_C:-92})"
avail=$(printf '%s\n' "$pf" | awk '/^AVAIL/{print $2}')
# the job's own FINISH_MEM (queue setting, e.g. 34g) is honoured for steps and bake up to 40g, while 16 GB stay available beside it
SMEM="${FINISH_STEP_MEM:-8g}"; BMEM="${FINISH_BAKE_MEM:-16g}"
if [ -n "${FINISH_MEM:-}" ]; then fm=${FINISH_MEM%g}; [ "$fm" -gt 40 ] 2>/dev/null && fm=40; SMEM="${fm}g"; BMEM="${fm}g"
  [ $(( ${avail:-0} - fm )) -ge "${FP_RESERVE_GB:-16}" ] || pause_then_away "FINISH_MEM ${fm}g would leave ${avail:-?} - ${fm} GB available (< ${FP_RESERVE_GB:-16})"; fi
free=$(printf '%s\n' "$pf" | awk '/^FREE/{print $2}'); size_mb=$(bh "du -sm '$BD/mapsrc-out/$M' | cut -f1" 2>/dev/null || echo 0)
need=$(( MINFREE + 6 + size_mb * 3 / 1024 ))
[ "${free:-0}" -ge "$need" ] || pause_then_away "disk: ${free:-?} GB free on the laptop, need $need (floor $MINFREE + map)"
# ---- the frozen script copy on the laptop is compared with the release in force (bq req-sums, req_sums.py check, run on the laptop) at every hand-over.  Different = no hand-over: the row goes
# back (254, no try) with ONE SCRIPT-DRIFT event naming the files; not checkable = hand over only while required.sums has never been written (fp_drift.sh).
. "$(dirname "$0")/fp_drift.sh"; RMSG="${TMPDIR:-/tmp}/fp-req-msg-w$WID"
sums=$(bh "python3 '$W/auto/bq.py' --state '$RB/auto' req-sums" 2>/dev/null); src=$?; [ -n "$sums" ] || src=3
armed=0; [ "$(printf '%s\n' "$sums" | head -n 1)" = "#armed" ] && armed=1
if [ $src -eq 0 ]; then
  printf '%s\n' "$sums" | fpin "cat > '$WB/state/req.sums.new' && mv '$WB/state/req.sums.new' '$WB/state/req.sums'" && fpin "cat > '$WB/state/req_sums.py'" < "$(dirname "$0")/req_sums.py" || src=3
fi
if [ $src -eq 0 ]; then
  dout=$(fp "cd '$WB' && python3 state/req_sums.py check --sums state/req.sums --work '$WB/work-mapport' --clone-run '$WB/ut4-map-converter' --host '${FP_HOST_NAME:-laptop}' \
    --optional tools/batch59/ --required tools/batch59/leg_drift.py --required tools/batch59/reconvert_map.sh --required tools/batch59/resume_level.sh --required tools/batch59/mat_upgrade2.sh --required tools/batch59/killz_reach.py --required tools/batch59/auto/autolib.py" 2>&1); drc=$?
else dout="SCRIPT-DRIFT ${FP_HOST_NAME:-laptop} NA required.sums unreadable (rc $src)"; drc=3; fi
dline=$(printf '%s\n' "$dout" | tail -n 1 | cut -c1-400)
if [ "$(drift_verdict "$drc" "$armed")" = back ]; then
  [ "$dline" = "$(cat "$RMSG" 2>/dev/null)" ] || { printf '%s\n' "$dline" > "$RMSG"; bh "python3 '$W/auto/bq.py' --state '$RB/auto' event '$(printf %s "$dline" | tr -d "'\\")'" >/dev/null 2>&1; }
  say "$dline: no hand-over, the row goes back"; exit 254
fi
[ "$drc" = 0 ] || say "$dline: handing over (required.sums was never written)"
# ---- a repair on this host: no bake (never), and the built level must be in the hand-off on the batch host (it is what the repair starts from)
HAND="${FP_HANDOFF_DIR:-/mnt/ut4-ddc/handoff}"
if [ "$T" = repair ]; then
  case ",${MAPPORT_REBAKE_STEPS:-}," in *,lights,*|*,prep,*|*,bake,*) refuse "this repair needs a bake (MAPPORT_REBAKE_STEPS=$MAPPORT_REBAKE_STEPS): no bake on this host";; esac
  [ "$(bh "[ -f '$HAND/$M/STAGED' ] && [ -s '$HAND/$M/Content/RecoveredMaps/$M.umap' ] && [ -s '$HAND/$M/Content/RecoveredMaps/${M}_BuiltData.uasset' ] && echo y")" = y ] || refuse "no complete hand-off of the built level on the batch host"
  # the hand-off must be the level of the LAST build: a build on another host does not always re-stage it (FR-CanyonWIP4 2026-12-26: hand-off from 11:40Z, last build 02:14Z the next day,
  # with its path links; the repair rebuilt the old level and its pak lost them).  Staged before the record's built_utc = refused.
  hs=$(bh "cat '$HAND/$M/STAGED' 2>/dev/null | head -n 1" | tr -d ' \r\n'); bu=$(bh "python3 -c \"import json,sys; print(json.load(open('$W/ready/$M.json')).get('built_utc',''))\" 2>/dev/null" | tr -d ' \r\n')
  # the exact test first: the hand-off's LEVEL_SHA256 against the record's Linux pak level_sha256 (a build stages the level, then cooks: built_utc is minutes AFTER STAGED, so the time rule alone
  # refused every fresh build, 2026-12-26 LostTree_Test and Nemphis-V5, 8 AWAYs each).  Equal = the pak was cooked from this level = start; both known and different = refuse; else the time rule.
  hl=$(bh "head -n 1 '$HAND/$M/LEVEL_SHA256' 2>/dev/null" | tr -d ' \r\n'); rl=$(bh "python3 -c \"import json; print(json.load(open('$W/ready/$M.json')).get('paks',{}).get('linux',{}).get('level_sha256',''))\" 2>/dev/null" | tr -d ' \r\n')
  if [ -n "$hl" ] && [ -n "$rl" ]; then
    [ "$hl" = "$rl" ] || refuse "the hand-off level (${hl:0:12}) is not the level of the last Linux pak (${rl:0:12}): the repair would start from another level"
  elif [ "${REPAIR_HANDOFF_OK:-0}" = 1 ]; then say "hand-off level taken as the last build's by the row (REPAIR_HANDOFF_OK=1): neither checksum is known, the time rule is not applied"
  else
  [ -n "$hs" ] && [ -n "$bu" ] && [ "$hs" \> "$bu" -o "$hs" = "$bu" ] || refuse "the hand-off (staged ${hs:-?}) is not newer than the last build (${bu:-no record}): the repair would start from an old level"
  fi
fi
# ---- leftovers of an earlier lost job of this worker: containers by exact name, per-map scratch (unless it is THIS map's finished build)
have_rc=$(fp "cat '$WB/state/$M.rc' 2>/dev/null; [ -d '$WB/recovered/$M' ] || echo; true" | head -1 | tr -d ' \n')
# a marker of an earlier job that kept its scratch (a package existed only here): nothing is wiped until it is looked at and the marker removed by hand
kept=$(fp "ls '$WB'/state/KEPT-* 2>/dev/null | head -n 1" 2>/dev/null | tr -d ' \r\n'); [ -z "$kept" ] || away "the scratch of an earlier job is kept (marker $kept: a package of it exists only here); not started until it is looked at"
if [ -z "$have_rc" ]; then
  fp "cd '$WB' && for c in \$(docker ps -a --format '{{.Names}}' | grep -E -- '-w$WID\$'); do docker rm -f \"\$c\" >/dev/null; done
     rm -rf mapsrc-out/* recovered/* work-mapport/cooked-rebake/* work-mapport/recovered-assets/* work-mapport/truth415/* content-scratch handoff-in 2>/dev/null
     find work-mapport -maxdepth 1 -type f -regex '.*/[A-Z]+-[^/]*' -delete 2>/dev/null
     find Content/RecoveredMaps -mindepth 1 -maxdepth 1 -exec rm -rf {} + 2>/dev/null
     find ue59-scratch/ProjSaved ue59-scratch/EngSaved -mindepth 1 -maxdepth 1 -exec rm -rf {} + 2>/dev/null
     rm -f state/*.rc state/*.away state/build.pgid; mkdir -p mapsrc-out recovered work-mapport/batch59/logs state
     d='$FP_BASE/ddc-writable'; if [ -d \"\$d\" ]; then n=0; while [ \$(du -sm \"\$d\" | cut -f1) -gt \${FP_DDC_MAX_MB:-8192} ] && [ \$n -lt 40 ]; do find \"\$d\" -type f -printf '%T@ %p\\n' | sort -n | head -n 3000 | cut -d' ' -f2- | xargs -r -d '\\n' rm -f; n=\$((n+1)); done; fi" || away "cleanup of leftovers failed"
  # ---- source: the map's mapsrc (+ the map's viewpoints.json) from the batch host, through this pipe
  [ "$(bh "[ -d '$BD/mapsrc-out/$M/mapsrc' ] && echo y")" = y ] || { say "FAILED: no mapsrc under $BD/mapsrc-out/$M"; exit 2; }
  bh "tar cf - -C '$BD/mapsrc-out' '$M'" | fpin "tar xf - -C '$WB/mapsrc-out'" ; ps=("${PIPESTATUS[@]}"); [ "${ps[0]}" = 0 ] && [ "${ps[1]}" = 0 ] || away "mapsrc transfer failed"
  if bh "[ -s '$BD/recovered/$M/viewpoints.json' ]"; then
    bh "tar cf - -C '$BD/recovered' '$M/viewpoints.json'" | fpin "tar xf - -C '$WB/recovered'" || away "viewpoints transfer failed"
  fi
  if [ "$T" = repair ]; then
    # the built level (hand-off: umap + BuiltData + the map's own assets, no Windows pak), the map's work files (actor dump, landscape heights, mesh refs ...) and its recovered assets, all from the batch host
    fp "mkdir -p '$WB/handoff-in' '$WB/work-mapport/recovered-assets' '$WB/work-mapport/truth415'" || away "cannot make the staging dirs"
    bh "tar cf - --exclude=win64 -C '$HAND' '$M'" | fpin "tar xf - -C '$WB/handoff-in'"; ps=("${PIPESTATUS[@]}"); [ "${ps[0]}" = 0 ] && [ "${ps[1]}" = 0 ] || away "hand-off transfer failed"
    bh "cd '$W' && ls | grep -E '^$(printf %s "$M" | sed 's/[][+.*^$?(){}|\\]/\\&/g')[-_]' | tar cf - -T -" | fpin "tar xf - -C '$WB/work-mapport'"; ps=("${PIPESTATUS[@]}"); [ "${ps[0]}" = 0 ] && [ "${ps[1]}" = 0 ] || away "work files transfer failed"
    for d in recovered-assets truth415; do
      if [ "$(bh "[ -d '$W/$d/$M' ] && echo y")" = y ]; then bh "tar cf - -C '$W/$d' '$M'" | fpin "tar xf - -C '$WB/work-mapport/$d'"; ps=("${PIPESTATUS[@]}"); [ "${ps[0]}" = 0 ] && [ "${ps[1]}" = 0 ] || away "$d transfer failed"; fi
    done
    fp "cd '$WB' && mkdir -p Content/RecoveredMaps && cp -a handoff-in/'$M'/Content/RecoveredMaps/. Content/RecoveredMaps/ && chmod -R u+w Content/RecoveredMaps && [ -s Content/RecoveredMaps/'$M'.umap ] && [ -s work-mapport/'$M'-actors.json ]" || away "the level or the actor dump is not on the laptop after staging"
    say "repair staged: level from the hand-off, $(fp "ls '$WB/work-mapport' | grep -cE '^$M[-_]'") work files"
  fi
  # ---- the detached build: own session, lowest priority, time limit, and a lease: the laptop stops the build itself when nobody renews it
  TMPENV=$(mktemp)
  # settings of the job (MAPPORT_*, RECONVERT_*, REPAIR_* from the queue, MAPPORT_MULTI_LEGS from the lane) reach the build; the host's own paths and caps never do
  env | grep -E '^(MAPPORT_(MULTI_LEGS|[A-Z0-9_]*(SOFT|NAV|LEGS|REBAKE|STEPS|SKIP)[A-Z0-9_]*)|RECONVERT_[A-Z0-9_]+|REPAIR_[A-Z0-9_]+)=[A-Za-z0-9_./:+,=@%-]*$' > "$TMPENV" 2>/dev/null || true
  [ "$T" = repair ] && printf '%s\n' "RECONVERT_MODE=repair" "RECONVERT_LENT=1" "MAPPORT_REBAKE_NAV=1" "RL_ONLY=repair" "HANDOFF_DIR=$WB/handoff-in" "FINISH_ID=$WID" >> "$TMPENV"
  fpin "cat > '$WB/state/job.env'" < "$TMPENV"; rm -f "$TMPENV"
  fp "cd '$WB' && touch state/lease && cat > state/job.sh <<'JOB'
#!/usr/bin/env bash
cd \"\$(dirname \"\$0\")/..\"; B=\$PWD; [ -f state/job.env ] && { set -a; . state/job.env; set +a; }; M=\"\$1\"; WID=\"\$2\"; TTL=\"\$3\"; LEASE=\"\$4\"; GPU=\"\$5\"; SM=\"\$6\"; BM=\"\$7\"; BL=\"\$8\"
stopit() { docker ps --format '{{.Names}}' | grep -E -- \"-w\$WID\\\$\" | while read -r c; do docker rm -f \"\$c\" >/dev/null 2>&1; done
  p=\$(cat state/build.pgid 2>/dev/null); [ -n \"\$p\" ] && kill -TERM -- \"-\$p\" 2>/dev/null; }
( t0=\$(date +%s); while [ ! -f state/\$M.rc ]; do sleep 30
    age=\$(( \$(date +%s) - \$(stat -c %Y state/lease 2>/dev/null || echo 0) ))
    if [ \$age -gt \$LEASE ] || [ \$(( \$(date +%s) - t0 )) -gt \$TTL ]; then echo \"\$(date -u +%FT%TZ) lease/time limit: stopping\" > state/\$M.away; stopit; sleep 5; stopit; echo 255 > state/\$M.rc; exit; fi
  done ) &
# the build runs from this job's OWN copy of the scripts (job_scripts.sh): an install that goes live meanwhile is for the next job
if [ -f work-mapport/job_scripts.sh ]; then . work-mapport/job_scripts.sh && job_scripts_make work-mapport ut4-map-converter work-mapport/job-scripts/w\$WID || { echo \"\$(date -u +%FT%TZ) no own copy of the scripts\" > state/\$M.away; echo 254 > state/\$M.rc; exit 254; }
  export MAPPORT_SCRIPTS=\$PWD/work-mapport/job-scripts/w\$WID/work MAPPORT_CLONE_RUN=\$PWD/work-mapport/job-scripts/w\$WID/clone; fi
FINISH_STEP_MEM=\$SM FINISH_BAKE_MEM=\$BM MAPPORT_BAKE_LOCK=\$BL RL_REBAKE_GPU=\$GPU RL_NICE=19 KEEP_LOCAL=1 nice -n 19 ionice -c3 timeout -k 60 \$TTL bash rootless/rootless_run_map.sh \$B \$M >> state/run.out 2>&1
rc=\$?; [ -f state/\$M.away ] || echo \$rc > state/\$M.rc
JOB
  chmod +x state/job.sh; rm -f state/$M.away state/$M.rc; (setsid nohup bash state/job.sh '$M' '$WID' '$TTL' '$LEASE' '${FP_BAKE_GPU:-auto}' '$SMEM' '$BMEM' '$FP_BASE/bake.lock' > /dev/null 2>&1 < /dev/null &); echo started" >/dev/null || away "could not start the build"
  say "build started on the laptop (limit ${TTL}s, lease ${LEASE}s)"
fi
# ---- the owner line of the claim (the checker reads the dir from it), written only for jobs that own the claim
bh "d='$RB/claims/$M'; [ -d \"\$d\" ] && [ -e \"\$d/owner\" ] && ! grep -q 'built on' \"\$d/owner\" && echo '$LBL '\$(date -u +%FT%TZ)' built on the lent laptop (pushed from the batch host)' > \"\$d/owner\"; true" >/dev/null 2>&1 || true
# ---- poll: touch the lease, wait for the exit code; consecutive failures = away
t0=$(date +%s); lost=0; rc=""
while :; do
  out=$(fp "touch '$WB/state/lease'; cat '$WB/state/$M.rc' 2>/dev/null; echo; df -Pk /home | awk 'END{print int(\$4/1048576)}'" 2>/dev/null); r=$?
  if [ $r -ne 0 ]; then lost=$((lost+1)); say "poll failed ($lost/$LOSTMAX)"; [ $lost -ge "$LOSTMAX" ] && away "lost the connection to the laptop (the laptop ends the build itself within ${LEASE}s)"; sleep 20; continue; fi
  lost=0; rc=$(printf '%s\n' "$out" | sed -n 1p | tr -d ' \n'); fr=$(printf '%s\n' "$out" | tail -1)
  if [ "${fr:-99}" -lt "$MINFREE" ] 2>/dev/null; then say "DISK floor: $fr GB free < $MINFREE: stopping the build"
    fp "cd '$WB' && echo disk > state/$M.away; for c in \$(docker ps --format '{{.Names}}' | grep -E -- '-w$WID\$'); do docker rm -f \"\$c\" >/dev/null; done; p=\$(cat state/build.pgid 2>/dev/null); [ -n \"\$p\" ] && kill -TERM -- -\$p; echo 255 > state/$M.rc" >/dev/null 2>&1; pause_then_away "disk floor"; fi
  [ -n "$rc" ] && break
  [ $(( $(date +%s) - t0 )) -gt $((TTL + 600)) ] && away "time limit"
  sleep "$POLL"
done
if fp "[ -f '$WB/state/$M.away' ]"; then say "the build was stopped on the laptop ($(fp "cat '$WB/state/$M.away'" 2>/dev/null)); results discarded"; fp "rm -f '$WB/state/$M.away' '$WB/state/$M.rc'" >/dev/null 2>&1; exit 254; fi
# a stop by the health guard because of HEAT is no failure of the map and no try: the whole job is reported as "host away" (254)
if fp "grep -qs 'CPU temperature' '$WB/GUARD_TRIPPED'"; then say "the guard stopped the build because of the heat; results discarded, the map goes back to the queue"
  fp "mv '$WB/GUARD_TRIPPED' '$WB/state/GUARD_TRIPPED.$(date -u +%H%M)'; rm -f '$WB/state/$M.rc'" >/dev/null 2>&1; exit 254; fi
say "build ended rc=$rc after $(( $(date +%s) - t0 )) s; fetching the results"
# a build that did not end well always leaves its log on the batch host, before anything else can fail (the results fetch below needs recovered/<Map>, which an early failure never made):
# the log of the run before stays beside it as <Map>.log.prev.  The delivery step writes the same file again when it gets that far.
if [ "$rc" != 0 ]; then
  bh "cd '$RB/logs' && [ -f '$M.log' ] && cp -p '$M.log' '$M.log.prev'; true" >/dev/null 2>&1
  fpin "cat '$WB/work-mapport/batch59/logs/$M.log'" | bhin "cat > '$RB/logs/$M.log.new' && mv '$RB/logs/$M.log.new' '$RB/logs/$M.log'" && say "log of the failed build delivered to the batch host" || say "WARN: the log of the failed build could not be delivered (it stays on the laptop)"
fi
# a map whose build must WRITE materials into the shared content tree (the repair of stand-in materials; read-only here) is not for this host: the row goes back with not-on (no try, no TROUBLE) and the
# map is entered in S/matfix.tsv (matfix_table.py) so that a --mat-free lane does not claim it again
if [ "$rc" != 0 ] && [ $(( $(date +%s) - t0 )) -ge 20 ] && fp "grep -aq 'MATSTANDIN-FIX-CHECK FAIL' '$WB/work-mapport/batch59/logs/$M.log' 2>/dev/null"; then      # a build that ended within seconds never wrote that log: the line is the earlier try's (four claims of CTF-Ranel were refused on it, and 99 was entered four times)
  bh "printf '%s\\t%s\\t%s\\n' '$M' 99 \"\$(date -u +%F)\" >> '$RB/auto/matfix.tsv'" >/dev/null 2>&1
  refuse "the build must write materials into the shared content tree (MATSTANDIN-FIX-CHECK FAIL): read-only here"
fi
# a build that failed before it made anything (preflight refused, rc 1 in seconds) has no results to fetch: that is a FAILURE of the job, never "host away" (a lane that kept reporting
# it as away lost four claims in 4 minutes, 2026-12-26).  A refused preflight is 253 (the lane brake counts it), any other early failure ends with the build's own rc.
if [ "$rc" != 0 ] && ! fp "[ -d '$WB/recovered/$M' ]"; then
  if fp "tail -n 3 '$WB/state/run.out' 2>/dev/null | grep -q 'PREFLIGHT FAILED'"; then say "PREFLIGHT $M: the laptop refused to start the job ($(fp "grep -a 'rootless_preflight: FAIL' '$WB/state/run.out' | tail -n 1" 2>/dev/null | cut -c1-200))"; exit 253; fi
  say "the build failed before it made any result (rc=$rc); nothing to fetch"; exit "$rc"
fi
# ---- results: into a temp dir on the batch host first (never straight over published files)
TMP="$W/takeover/fp-in/$M.$$"; bh "rm -rf '$W/takeover/fp-in/$M.'* ; mkdir -p '$TMP/recovered' '$TMP/legs'" || away "cannot create the temp dir on the batch host"
stat_ok=0
for try in 1 2 3 4 5 6 7 8 9; do          # "away" only after nine contacts over about 3 minutes (each one waits 20 s)
  fpin "cd '$WB' && tar cf - recovered/'$M'" | bhin "tar xf - -C '$TMP'" ; a=(${PIPESTATUS[@]})
  [ "${a[0]}" = 0 ] && [ "${a[1]}" = 0 ] || { sleep 20; continue; }
  fpin "cd '$WB/work-mapport' && ls | grep -E '^$M(_.*\.(txt|log)|_rebake\.status.*|-selfaudit\.txt|-closure\.txt|-loss-ok\.txt)\$' | tar cf - -T - ; true" | bhin "tar xf - -C '$TMP/legs'" ; b=(${PIPESTATUS[@]})
  [ "${b[1]}" = 0 ] || { sleep 20; continue; }
  fpin "cat '$WB/work-mapport/batch59/logs/$M.log'" | bhin "cat > '$TMP/build.log'" && { stat_ok=1; break; }; sleep 20
done
[ $stat_ok = 1 ] || away "results could not be fetched; they stay on the laptop (the next job for this map picks them up)"
# verify: file count and bytes of the pak against the laptop
if [ "$rc" = 0 ]; then
  want=$(fp "stat -c %s '$WB/recovered/$M/paks/$M-Recovered-LinuxNoEditor.pak' 2>/dev/null"); got=$(bh "stat -c %s '$TMP/recovered/$M/paks/$M-Recovered-LinuxNoEditor.pak' 2>/dev/null")
  [ -n "$want" ] && [ "$want" = "$got" ] || away "pak size on the batch host ($got) differs from the laptop ($want): not delivered"
fi
# ---- deliver on the batch host: back up what is replaced, swap in, results line, record, check queue (the batch worker's own steps)
st="$TMP/legs/${M}_rebake.status"
LOSSREP=$([ "$T" = repair ] && echo 0 || echo 1)      # a full build (with a bake) builds other actors than the pak before: reported, not holding (as rebake.sh)
res=$(bh "set -u; cd '$BD' && . ./mapport_host.env && . ut4-map-converter/mapport_env.sh; W=\$MAPPORT_WORK; B=\$W/batch59; M='$M'; TMP='$TMP'; rc='$rc'; secs=$(( $(date +%s) - t0 ))
  g() { grep -aoE \"\$1\" \"\$TMP/legs/\${M}_rebake.status\" 2>/dev/null | tail -1 | awk '{print \$NF}'; }
  lit=\$(g 'LIGHTING (KEPT )?(OK|FAILED)'); cook=\$(g 'COOK Linux (OK|FAILED)'); pak=\$(g 'PAK Linux (OK|FAILED)')
  P=\$TMP/recovered/\$M/paks/\$M-Recovered-LinuxNoEditor.pak; ok=0
  [ \"\$lit\" = OK ] && [ \"\$cook\" = OK ] && [ \"\$pak\" = OK ] && [ -s \"\$P\" ] && [ -s \"\$TMP/recovered/\$M/viewpoints.json\" ] && ok=1
  if [ \$ok = 1 ]; then      # the loss guard of the hand-in: the pak lying here against the new one, before the new one replaces it (loss_handin.sh; never silent)
    OLDP=\$MAPPORT_RECOVERED/\$M/paks/\$M-Recovered-LinuxNoEditor.pak
    if [ -f ut4-map-converter/loss_handin.sh ]; then lg=\$(bash ut4-map-converter/loss_handin.sh \$M \$P \$OLDP \$TMP/legs/\$M-loss-ok.txt $LOSSREP 2>&1); lrc=\$?
    else lg='LOSS-GUARD NOT-RUN loss_handin.sh is not installed on the batch host'; lrc=0; fi
    echo \"\$lg\"; [ \$lrc = 0 ] || { echo LOSS-GUARD-FAIL; exit 0; }
  fi
  BK=\$W/reconvert-backup/\$M/\$(date -u +%Y%m%dT%H%M%SZ); mkdir -p \$BK
  for f in \$MAPPORT_RECOVERED/\$M/paks/\$M-Recovered-LinuxNoEditor.pak \$W/\${M}_rebake.status \$W/ready/\$M.json; do [ -e \$f ] && cp -p \$f \$BK/; done
  mkdir -p \$MAPPORT_RECOVERED/\$M && rsync -a --chmod=u+w \$TMP/recovered/\$M/ \$MAPPORT_RECOVERED/\$M/ && rsync -rt \$TMP/legs/ \$W/ && cp -p \$TMP/build.log \$B/logs/\$M.log || { echo DELIVER-FAILED; exit 9; }
  mb=''; [ -s \"\$P\" ] && mb=\$(( \$(stat -c %s \$P) / 1048576 ))
  printf '%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\n' \$M $LBL \$rc \${lit:--} \${cook:--} \${pak:--} \$mb \$secs \$(date -u +%FT%TZ) >> \$B/results.tsv
  if [ \$ok = 1 ]; then
    python3 ut4-map-converter/ready_record.py \$M --mapsrc \$MAPPORT_DATA/mapsrc-out/\$M --origin mapsrc --host \$(id -un)@\$(hostname -I | awk '{print \$1}') --hold 'built on the lent laptop; awaiting the client check' >/dev/null
    mkdir -p \$B/claims/\$M; { bash \$W/buildwarn_lines.sh \$W/\${M}_rebake.status || echo 'BUILDWARN-CHECK FAIL buildwarn_lines.sh did not run'; } > \$B/claims/\$M/buildwarn; : > \$B/checkq/\$M; echo OK
  else echo BUILD-INCOMPLETE; fi; rm -rf \$TMP") ; drc=$?
say "delivery: ${res:-none} (rc $drc)"
[ $drc -eq 255 ] && away "connection to the batch host lost during delivery (temp dir kept: $TMP)"
echo "$res" | grep -q DELIVER-FAILED && away "delivery on the batch host failed (temp dir kept)"
if echo "$res" | grep -q '^LOSS-GUARD-FAIL'; then lgl=$(echo "$res" | grep -a '^LOSS-GUARD FAIL' | head -n 1 | cut -c1-300); say "$lgl -- the new pak is NOT handed in (it stays in $TMP on the batch host), the old pak stays"
  bh "printf '%s\t%s\t%s\t%s\n' \$(date -u +%FT%TZ) $LBL $M '$(printf %s "$lgl" | tr -d "'\\" | cut -c1-200)' >> '$RB/host_alerts.tsv'" >/dev/null 2>&1; exit 1; fi
echo "$res" | grep -a '^LOSS-GUARD' | head -n 1 | while read -r l; do say "$l"; done
# ---- hand-off: staged on the laptop (its content tree has the map's assets), copied to the share's folder through this pipe, verified by sha256 of every file,
#      STAGED last (the consumers wait for it).  A failure keeps the laptop's copy (nothing may exist only there is the rule: it is then kept AND alerted).
HAND="${FP_HANDOFF_DIR:-/mnt/ut4-ddc/handoff}"; KEEP=0
if echo "$res" | grep -q '^OK'; then
  hst=$(fp "cd '$WB' && . ./mapport_host.env && . ut4-map-converter/mapport_env.sh && export MAPPORT_WORKER_ID=$WID && bash rootless/rootless_layer_harvest.sh '$WB' > work-mapport/batch59/logs/'$M'.layer.log 2>&1 && export MAPPORT_LAYER_NEW='$WB'/state/layer-new.tsv && rm -rf handoff/'$M' && mkdir -p handoff && nice -n 19 bash ut4-map-converter/stage_handoff.sh '$M' '$WB/handoff' > work-mapport/batch59/logs/'$M'.handoff.log 2>&1; echo RC \$?" 2>/dev/null | awk '/^RC /{print $2}' | tail -1)
  fp "cat '$WB/work-mapport/batch59/logs/$M.handoff.log'" 2>/dev/null | bhin "cat > '$RB/logs/$M.handoff.log'" || true
  if [ "$hst" = 0 ] && [ "$(fp "[ -f '$WB/handoff/$M/STAGED' ] && echo y")" = y ]; then
    # into a side folder first (a map that was handed off before has its old folder there: the batch's own stage_handoff.sh removes it too, never merges), verified, then swapped in
    SIDE="$HAND/.$M.in.$$"
    fpin "cd '$WB/handoff' && tar cf - --exclude=STAGED '$M'" | bhin "rm -rf '$SIDE' && mkdir -p '$SIDE' && tar xf - -C '$SIDE' --no-same-owner"
    a=$(fp "cd '$WB/handoff/$M' && find . -type f ! -name STAGED | LC_ALL=C sort | xargs -r sha256sum | sha256sum | cut -c1-64" 2>/dev/null)
    b=$(bh "cd '$SIDE/$M' && find . -type f ! -name STAGED | LC_ALL=C sort | xargs -r sha256sum | sha256sum | cut -c1-64" 2>/dev/null)
    if [ -n "$a" ] && [ "$a" = "$b" ]; then
      bh "rm -rf '$HAND/$M' && mv '$SIDE/$M' '$HAND/$M' && rmdir '$SIDE'" && fpin "cat '$WB/handoff/$M/STAGED'" | bhin "cat > '$HAND/$M/STAGED'" && say "hand-off on the batch host verified (sha256 of all files $a), STAGED written" || KEEP=1
    else say "HAND-OFF MISMATCH laptop=$a batch=$b: laptop copy kept"; bh "rm -rf '$SIDE'" >/dev/null 2>&1; KEEP=1; fi
  else say "HAND-OFF not staged on the laptop (rc ${hst:-?}); laptop copy kept"; KEEP=1; fi
  [ $KEEP = 1 ] && bh "printf '%s\t%s\t%s\t%s\n' \$(date -u +%FT%TZ) $LBL $M 'hand-off not delivered; the copy stays on the laptop' >> '$RB/host_alerts.tsv'" >/dev/null 2>&1
fi
# ---- the map's work files (actor dump, landscape heights, mesh refs ...) are what a later repair on any host is staged from: they go to the batch host before anything is deleted, never over a file
#      that is already there (2026-12-26: SkyTemple4 and 15 other laptop builds had no <Map>-actors.json on the batch host, a repair could not be made).  The actor dump must be there after the copy, else the scratch is kept.
if [ $KEEP = 0 ] && echo "$res" | grep -q '^OK'; then
  WQ=$(printf %s "$M" | sed 's/[][+.*^$?(){}|\\]/\\&/g')
  fpin "cd '$WB/work-mapport' && ls | grep -E '^$WQ[-_]' | tar cf - -T -" | bhin "cd '$W' && tar xf - --keep-old-files --no-same-owner 2>/dev/null; true"
  if [ "$(fp "[ -s '$WB/work-mapport/$M-actors.json' ] && echo y")" = y ]; then
    la=$(fp "sha256sum < '$WB/work-mapport/$M-actors.json'" | cut -c1-64); ba=$(bh "sha256sum < '$W/$M-actors.json' 2>/dev/null" | cut -c1-64)
    [ -n "$ba" ] || { say "the actor dump of $M is not on the batch host after the copy: scratch kept"; KEEP=1; KEPTWHY="work files (actor dump) not on the batch host"; }
    [ "$la" = "$ba" ] || say "note: $M-actors.json on the batch host is an older file (kept, not overwritten)"
  fi
  [ $KEEP = 0 ] || { fp "printf '%s\n' '$(printf %s "${KEPTWHY:-}" | tr -d "'")' > '$WB/state/KEPT-$M'" >/dev/null 2>&1; bh "printf '%s\t%s\t%s\t%s\n' \$(date -u +%FT%TZ) $LBL $M 'work files only on the laptop, scratch kept' >> '$RB/host_alerts.tsv'" >/dev/null 2>&1; }
fi
# ---- nothing is deleted while a package of the map exists only here (fp_scratch_guard.sh): the files of Content/RecoveredMaps are compared with the batch host's copies
. "$(cd "$(dirname "${BASH_SOURCE[0]:-$0}")" && pwd)/fp_scratch_guard.sh"
if [ $KEEP = 0 ]; then
  glist=$(fp "cd '$WB/Content/RecoveredMaps' 2>/dev/null && find . -type f -print0 | xargs -0 -r sha256sum" 2>/dev/null); grc=$?
  gmiss=$(printf '%s\n' "$glist" | bhin "bash -c $(printf %q "$GUARD_LOOP") _ '$HAND/$M/Content/RecoveredMaps' '$BD/recovered/$M' '${FP_BATCH_CONTENT:-/mnt/nvme/ut4/ut4editor/extracted/UnrealTournamentEditor/UnrealTournament/Content}/RecoveredMaps'" 2>/dev/null); gb=$?
  if [ $grc != 0 ] || [ $gb != 0 ]; then say "cannot compare the scratch with the batch host (rc $grc/$gb): scratch kept"; KEEP=1; KEPTWHY="could not compare the laptop files with the batch host"
  elif [ -n "$gmiss" ]; then say "NOT on the batch host with the same checksum, scratch kept: $(printf %s "$gmiss" | head -n 8 | tr '\n' ' ')"; KEEP=1; KEPTWHY="package(s) only on the laptop: $(printf %s "$gmiss" | head -n 3 | tr '\n' ' ')"
  fi
  if [ $KEEP = 1 ]; then
    fp "printf '%s\n' '$(printf %s "${KEPTWHY:-}" | tr -d "'")' > '$WB/state/KEPT-$M'" >/dev/null 2>&1
    bh "printf '%s\t%s\t%s\t%s\n' \$(date -u +%FT%TZ) $LBL $M 'files only on the laptop, scratch kept (state/KEPT-$M marks it)' >> '$RB/host_alerts.tsv'" >/dev/null 2>&1
  fi
fi
# ---- the laptop's per-map scratch goes now (KEEP_LOCAL=0 semantics); results exist on the batch host
[ $KEEP = 1 ] && { say "scratch of $M kept on the laptop (hand-off not delivered)"; echo "$res" | grep -q '^OK' && exit 0; exit 1; }
fp "cd '$WB' && rm -rf mapsrc-out/'$M' recovered/'$M' handoff/'$M' handoff-in/'$M' work-mapport/cooked-rebake/'$M' work-mapport/recovered-assets/'$M' work-mapport/truth415/'$M'; [ ! -f rootless/rootless_layer_harvest.sh ] || bash rootless/rootless_layer_harvest.sh '$WB' reset >/dev/null 2>&1; find work-mapport -maxdepth 1 -type f -regex '.*/'$M'[-_].*' -delete; find Content/RecoveredMaps -mindepth 1 -maxdepth 1 -exec rm -rf {} + 2>/dev/null; find ue59-scratch/ProjSaved ue59-scratch/EngSaved -mindepth 1 -maxdepth 1 -exec rm -rf {} + 2>/dev/null; rm -f state/'$M'.rc state/'$M'.away" >/dev/null 2>&1 || say "WARN: scratch of $M not removed (next job's preflight does it)"
echo "$res" | grep -q '^OK' && exit 0
exit $(( rc == 0 ? 1 : (rc == 254 || rc == 255 ? 1 : rc) ))
