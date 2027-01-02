#!/usr/bin/env bash
# batch59_push_job.sh <Map> <first|full|repair> <worker id>      the PUSH_JOB of a push lane (tools/batch59/auto/lane.sh, kind push)
# Runs ON THE BATCH HOST (host-a) for ONE map and builds it on a host that host-a can ssh to but that cannot ssh back (host-c:
# host-c has no key on host-a).  It does what reconvert_map.sh does in remote mode, from this side:
#   backup     the map's published pak, rebake status and pending record go to <work>/reconvert-backup/<Map>/<UTC stamp>/ first
#   owner      claims/<Map>/owner = "<label> <time> built on <host> in <dir>" (the checker reads the dir from it); a hold is never touched
#   source     mapsrc-out/<Map> and the map's viewpoints.json go to the build host
#   build      build_from_mapsrc.sh there with ITS environment (mapport_host.env), Linux only, detached (state/<Map>.rc is the exit
#              code), so a broken ssh connection does not kill it; this script polls for it
#   after      recovered/<Map>/ (a viewpoints.json that exists here stays; FINISH_KEEP_VIEWPOINTS=0 takes the regenerated one),
#              the build log, the leg logs and statuses come back; results line; hand-off staged ON the build host (its content
#              tree has the editor assets; its /mnt/ut4-ddc is the same share); buildwarn; ready_record.py with --hold (pending,
#              never ready); the check queue file (FINISH_NOQ=1: none)
# Exit code (the lane reports it to bq.py): 0 built and recorded; 1 the build ran and failed (recorded as failed); 253 the build host's
# preflight refused (a host state: the row goes back untouched, the lane waits); 254 the build host vanished (ssh/transfer failed after the retries: nothing recorded, the
# claim and the outputs stay, one line in batch59/host_alerts.tsv; requeued without using a retry); 2 bad arguments / no mapsrc;
# 64 type repair: not supported here (a repair needs the map's editor assets and reconvert_map.sh's repair mode ON the host that has them).
# Env: PUSH_BH (default user@host-c), PUSH_BD (default /home/user/ut4-build59), PUSH_LABEL (default n1), PUSH_RETRIES (5),
#      PUSH_SLEEP (30 s between retries), PUSH_POLL (60 s), FINISH_NOQ, FINISH_KEEP_VIEWPOINTS, FINISH_BACKUP, MAPPORT_HANDOFF (ON the host),
#      PUSH_ENV ("K=V K=V": extra variables for the build on the host, e.g. MAPPORT_MEM=10g MAPPORT_BAKE_MEM=16g).
# No keys are created or copied: it uses the ssh access that exists.  Base dir = $MAPPORT_DATA, else the cwd when it holds mapport_host.env, else host-a's.
case "${1:-}" in --heat|--sync) echo "not needed for this build host (the installer keeps its scripts, no heat gate)"; exit 0;; esac      # lane.sh asks every push job before a claim
_HD="$(cd "$(dirname "${BASH_SOURCE[0]:-$0}")" && pwd)"; for _p in "$_HD" "$_HD/.." "$_HD/../.." "$_HD/../../.."; do [ -f "$_p/hostenv.sh" ] && { . "$_p/hostenv.sh"; break; }; done; type hostenv_need >/dev/null 2>&1 || { echo "$0: hostenv.sh not found next to the scripts" >&2; exit 78; }
hostenv_need SSH_TEST PUSH_BD_DEFAULT
if [ "${1:-}" = --check ]; then          # dry check of the build host's tools, no job (lane.sh runs it before the first claim): batch59_push_job.sh --check <worker id>
  # this side first: what the job itself needs here (2026-12-26: a missing helper ended two maps in a second each)
  _L="$(cd "$(dirname "$(readlink -f "$0")")" && pwd)"; _D=${MAPPORT_DATA:-$PWD}; [ -f "$_D/mapport_host.env" ] || _D=/mnt/nvme/ut4/mapport
  for _f in mapport_env.sh map_name_ok.sh ready_record.py; do [ -f "$_L/$_f" ] || [ -f "$_D/ut4-map-converter/$_f" ] || { echo "LOCAL-MISSING $_f"; exit 10; }; done
  _B="${PUSH_BD:-$PUSH_BD_DEFAULT}"; _H="${PUSH_BH:-$SSH_TEST}"
  _C='cd '"$_B"' || exit 11; for f in work-mapport/rebake.sh work-mapport/nav_editor_build.py work-mapport/job_scripts.sh ut4-map-converter/build_from_mapsrc.sh ut4-map-converter/stage_handoff.sh mapport_host.env mapport_mounts.sh; do [ -e $f ] || { echo MISSING $f; exit 12; }; done
    grep -q "2 \* specs().get" work-mapport/nav_editor_build.py || { echo OLD nav_editor_build.py; exit 13; }; grep -q ShaderWorkingDir work-mapport/mapport_env.sh || { echo OLD mapport_env.sh; exit 13; }
    docker image inspect ut4-mapport-editor:mesa24 >/dev/null 2>&1 || { echo NOIMAGE; exit 14; }
    . ./mapport_host.env && ./mapport_mounts.sh >/dev/null 2>&1 || { echo MOUNTS-NOT-READY; exit 15; }
    bash -n work-mapport/rebake.sh && echo "w'"${2:-?}"' tools ok"'
  ssh -o BatchMode=yes -o ConnectTimeout=15 -n "$_H" "bash -c $(printf %q "$_C")" 2>/dev/null; exit $?
fi
M="${1:?map}"; TYPE="${2:?first|full|repair}"; WID="${3:?worker id}"
HERE="$(cd "$(dirname "$(readlink -f "$0")")" && pwd)"; [ -f "$HERE/mapport_env.sh" ] || HERE="$(cd "$HERE/../.." && pwd)"
D=${MAPPORT_DATA:-$PWD}; [ -f "$D/mapport_host.env" ] || D=/mnt/nvme/ut4/mapport
cd "$D" && . ./mapport_host.env || { echo "batch59_push_job.sh: cannot use $D (no mapport_host.env)" >&2; exit 2; }
. "$HERE/mapport_env.sh"; for _n in "$HERE" "$D/ut4-map-converter"; do [ -f "$_n/map_name_ok.sh" ] && { . "$_n/map_name_ok.sh"; break; }; done
type map_name_ok >/dev/null 2>&1 || { echo "batch59_push_job.sh: map_name_ok.sh not found in $HERE or $D/ut4-map-converter" >&2; exit 2; }
map_name_ok "$M" || exit 2
case "$TYPE" in first|full) ;; repair) echo "batch59_push_job.sh: repair is not supported for a push host (needs reconvert_map.sh repair mode on the host with the map's editor assets)"; exit 64;; *) exit 2;; esac
export MAPPORT_WORKER_ID="$WID"
BH="${PUSH_BH:-$SSH_TEST}"; BD="${PUSH_BD:-$PUSH_BD_DEFAULT}"; LBL="${PUSH_LABEL:-n1}"
W=$MAPPORT_WORK; B=$W/batch59; ROOT=$MAPPORT_DATA/mapsrc-out; mkdir -p "$B/logs" "$B/claims" "$B/checkq"
L=$B/logs/$M.reconvert.log; say() { echo "$(date -u +%FT%TZ) $*" >> "$L"; echo "$*"; }
RETRIES=${PUSH_RETRIES:-5}; PSLEEP=${PUSH_SLEEP:-30}; POLL=${PUSH_POLL:-60}; HAND="${MAPPORT_HANDOFF:-/mnt/ut4-ddc/handoff}"
SSHO=(-o BatchMode=yes -o ConnectTimeout=20 -o ServerAliveInterval=30 -o ServerAliveCountMax=4)
alert() { printf '%s\t%s\t%s\t%s\n' "$(date -u +%FT%TZ)" "$LBL" "$M" "$1" >> "$B/host_alerts.tsv"; say "ALERT $1"; }
hsh() { local i rc=255; for i in $(seq "$RETRIES"); do ssh "${SSHO[@]}" -n "$BH" "$1"; rc=$?; [ $rc -ne 255 ] && return $rc; sleep "$PSLEEP"; done; return $rc; }
hcopy() { local i rc=1; for i in $(seq "$RETRIES"); do rsync -e "ssh ${SSHO[*]}" "$@"; rc=$?; [ $rc -eq 0 ] && return 0; sleep "$PSLEEP"; done; return $rc; }
# the job's OWN memory settings (FINISH_MEM / FINISH_STEP_MEM / FINISH_BAKE_MEM from the queue, exported by lane.sh) go to the host's environment after its mapport_host.env:
# 2026-12-26 TheObservatory (FINISH_STEP_MEM=16g) ran with the host's 7 and 12 GB and was killed for memory.  Only plain "<n>g" values travel (they are put into a remote shell).
capenv() { local v c=""; v=${FINISH_MEM:-}; [[ "$v" =~ ^[0-9]+g$ ]] && c="MAPPORT_MEM=$v MAPPORT_BAKE_MEM=$v"
  v=${FINISH_STEP_MEM:-}; [[ "$v" =~ ^[0-9]+g$ ]] && c="$c MAPPORT_MEM=$v"; v=${FINISH_BAKE_MEM:-}; [[ "$v" =~ ^[0-9]+g$ ]] && c="$c MAPPORT_BAKE_MEM=$v"; printf '%s' "$c"; }
henv() { echo "cd $BD && . ./mapport_host.env && export MAPPORT_WORKER_ID=$WID MAPPORT_BAKE_LOCK=$BD/work-mapport/batch59/bake.lock MAPPORT_NAV_SOFT=1 MAPPORT_COLLISION_SOFT=1 MAPPORT_AUDIT_SOFT=1 MAPPORT_VISMESH_SOFT=1 ${MAPPORT_MULTI_LEGS:+MAPPORT_MULTI_LEGS=$MAPPORT_MULTI_LEGS} $(capenv) ${PUSH_ENV:-} && . ut4-map-converter/mapport_env.sh && $1"; }
[ -d "$ROOT/$M/mapsrc" ] || { say "FAILED $M: no mapsrc under $ROOT"; exit 2; }
# the build host: reachable, mounts/disk/engine fine (rc 255 = vanished, other = its own preflight said no)
pfo=$(hsh "cd $BD && . ./mapport_host.env && { [ ! -x ./mapport_mounts.sh ] || ./mapport_mounts.sh; }" 2>&1); rc=$?
[ $rc = 255 ] && { alert "ssh to $BH failed ($RETRIES tries) before the build"; exit 254; }
# a refusal of the HOST (rc 253, before the build starts) is a state of the host, not a try of the map: the queue puts the row back as it was, the lane waits and alerts with this reason
[ $rc = 0 ] || { say "PREFLIGHT $M: the build host refused to start a job: $(printf '%s' "$pfo" | grep -v '^$' | tail -n 3 | tr '\n' ' ' | cut -c1-300)"; exit 253; }
# backup of what the build replaces, before anything is replaced
P=$MAPPORT_RECOVERED/$M/paks/$M-Recovered-LinuxNoEditor.pak; ST=$W/${M}_rebake.status
BK=${FINISH_BACKUP:-$W/reconvert-backup}/$M/$(date -u +%Y%m%dT%H%M%SZ); mkdir -p "$BK" || { say "FAILED $M: cannot create the backup dir $BK (nothing replaced)"; exit 5; }
for f in "$P" "$ST" "$W/ready/$M.json" "$MAPPORT_RECOVERED/$M/viewpoints.json"; do [ -e "$f" ] || continue; cp -p "$f" "$BK/" || { say "FAILED $M: backup of $f failed (nothing replaced)"; exit 5; }; done
say "backup in $BK: $(ls "$BK" | tr '\n' ' ')"
VP=$MAPPORT_RECOVERED/$M/viewpoints.json; HAVEVP=0; [ -s "$VP" ] && HAVEVP=1
# owner line: the checker reads the build dir from it; claims dir and hold stay as they are
mkdir -p "$B/claims/$M"; HOSTNM=$(hsh hostname 2>/dev/null | tr -d '\r\n'); HOSTNM=${HOSTNM:-$BH}
echo "$LBL $(date -u +%FT%TZ) built on $HOSTNM in $BD" > "$B/claims/$M/owner"
say "START $M type=$TYPE id=$WID on $BH:$BD"
hsh "mkdir -p $BD/mapsrc-out $BD/recovered/'$M' $BD/state $BD/work-mapport/batch59/logs" && hcopy -a --delete "$ROOT/$M/" "$BH:$BD/mapsrc-out/$M/" \
  || { alert "cannot copy the mapsrc to $BH"; exit 254; }
[ $HAVEVP = 1 ] && { hcopy -t "$VP" "$BH:$BD/recovered/$M/" || { alert "cannot copy viewpoints.json to $BH"; exit 254; }; }
t0=$(date +%s)
# the build runs from this job's OWN copy of the scripts (job_scripts.sh on the host; an install that goes live meanwhile is for the next job);
# a host without job_scripts.sh builds from its live folders as before
INNER="if [ -f work-mapport/job_scripts.sh ]; then . work-mapport/job_scripts.sh && job_scripts_make work-mapport ut4-map-converter work-mapport/job-scripts/w$WID || { echo no own copy of the scripts > work-mapport/batch59/logs/$M.log; echo 3 > state/$M.rc; exit 3; }; export MAPPORT_SCRIPTS=\$PWD/work-mapport/job-scripts/w$WID/work MAPPORT_CLONE_RUN=\$PWD/work-mapport/job-scripts/w$WID/clone; BFM=\$MAPPORT_CLONE_RUN/build_from_mapsrc.sh; else BFM=ut4-map-converter/build_from_mapsrc.sh; fi; nice -n 10 bash \$BFM mapsrc-out/$M --engine \$MAPPORT_UE --platform Linux > work-mapport/batch59/logs/$M.log 2>&1; echo \$? > state/$M.rc"
hsh "rm -f $BD/state/$M.rc $BD/work-mapport/${M}_rebake.status; ( $(henv "setsid nohup bash -c '$INNER'") ) > /dev/null 2>&1 < /dev/null &" \
  || { alert "could not start the build on $BH"; exit 254; }
rc=""; miss=0
until [ -n "$rc" ]; do
  sleep "$POLL"; rc=$(ssh "${SSHO[@]}" -n "$BH" "cat $BD/state/'$M'.rc 2>/dev/null" 2>/dev/null | tr -d ' \r\n'); rcs=$?
  [ -n "$rc" ] && break
  # the queue judges a job by this host's build log and its mtime (no container runs HERE): each poll that reaches the build host copies the log and touches it
  if ssh "${SSHO[@]}" -n "$BH" true 2>/dev/null; then miss=0; rsync -q -e "ssh ${SSHO[*]}" "$BH:$BD/work-mapport/batch59/logs/$M.log" "$B/logs/" 2>/dev/null; touch "$B/logs/$M.log"; else miss=$((miss+1)); fi
  [ $miss -ge 60 ] && { alert "$BH unreachable for $miss polls while building; the build may still run, claim and outputs stay"; exit 254; }
done
say "build ended rc=$rc after $(( $(date +%s)-t0 )) s"
# everything back; a failed transfer is not a map failure
O=; X=(); [ -f "$B/list.txt" ] && while read -r O; do case "$O" in "$M"[-_]*) X+=(--exclude="$O[-_.]*");; esac; done < "$B/list.txt"
KEEP=${FINISH_KEEP_VIEWPOINTS:-1}; V=(); up=0
mkdir -p "$MAPPORT_RECOVERED/$M"
hcopy -t "$BH:$BD/recovered/$M/viewpoints.json" "$B/logs/$M.viewpoints.regenerated.json" 2>/dev/null || true
[ $HAVEVP = 1 ] && [ "$KEEP" = 1 ] && V=(--exclude=/viewpoints.json)
if hsh "[ -d $BD/recovered/'$M' ]"; then hcopy -a "${V[@]}" "$BH:$BD/recovered/$M/" "$MAPPORT_RECOVERED/$M/" || up=1; fi
hcopy -rtO "${X[@]}" --include="${M}_*.txt" --include="${M}_*.log" --include="${M}_*.tsv" --include="${M}_rebake.status" --include="${M}-selfaudit.txt" --include="${M}-closure.txt" --exclude='*' "$BH:$BD/work-mapport/" "$W/" || up=1
hcopy -t "$BH:$BD/work-mapport/batch59/logs/$M.log" "$B/logs/" || up=1
# the gate result is made on the building host (gates_final), the release tool reads it here: bring it along with the loss list and the guard report, checksummed, and install it
# only when it is for the pak installed here (result_install.sh; never over a result for another pak)
RF="$B/results/$M"; rm -rf "$RF"; mkdir -p "$RF"
if hsh "cd $BD/work-mapport && ls '$M-blitz_gates.json' >/dev/null 2>&1 && sha256sum \$(ls '$M-blitz_gates.json' '$M-loss-ok.txt' '${M}_collguard_Linux.txt' 2>/dev/null) > '$M-results.sha256'"; then
  hcopy -t "$BH:$BD/work-mapport/$M-blitz_gates.json" "$BH:$BD/work-mapport/$M-results.sha256" "$RF/" || up=1
  for _f in "$M-loss-ok.txt" "${M}_collguard_Linux.txt"; do hsh "[ -s '$BD/work-mapport/$_f' ]" && { hcopy -t "$BH:$BD/work-mapport/$_f" "$RF/" || up=1; }; done
  say "$(bash "$HERE/result_install.sh" "$M" "$RF" "$W" "$P" 2>&1 | tail -n 1)"
fi
[ $up = 0 ] || { alert "transfer back from $BH failed ($RETRIES tries); built rc=$rc, claim kept, nothing recorded; outputs stay on the host"; exit 254; }
g() { grep -aoE "$1" "$ST" 2>/dev/null | tail -1 | awk '{print $NF}'; }
lit=$(g 'LIGHTING (OK|FAILED)'); cook=$(g 'COOK Linux (OK|FAILED)'); pak=$(g 'PAK Linux (OK|FAILED)')
mb=""; [ -s "$P" ] && mb=$(( $(stat -c %s "$P") / 1048576 ))
line=$(printf '%s\tr%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s' "$M" "$WID" "$rc" "${lit:--}" "${cook:--}" "${pak:--}" "$mb" "$(( $(date +%s)-t0 ))" "$(date -u +%FT%TZ)")
ok=0; [ "$lit" = OK ] && [ "$cook" = OK ] && [ "$pak" = OK ] && [ -s "$P" ] && [ -s "$VP" ] && ok=1
printf '%s\n' "$line" >> "$B/results.tsv"
REC="${MAPPORT_RECORD_HOST:-$(id -un)@$(hostname -I | awk '{print $1}')}"
if [ $ok = 1 ]; then
  python3 "$HERE/ready_record.py" "$M" --mapsrc "$ROOT/$M" --origin mapsrc --host "$REC" --hold "built; awaiting the client check" >/dev/null
  HO=0; for _t in 1 2 3; do
    hsh "$(henv "S=\${MAPPORT_CLONE_RUN:-ut4-map-converter}; [ -d work-mapport/job-scripts/w$WID/clone ] && S=work-mapport/job-scripts/w$WID/clone; bash \$S/stage_handoff.sh '$M' '$HAND' > work-mapport/batch59/logs/'$M'.handoff.log 2>&1")" && hsh "[ -f '$HAND/$M/STAGED' ]" && { HO=1; break; }
    say "hand-off try $_t failed"; sleep "$PSLEEP"; done
  hcopy -t "$BH:$BD/work-mapport/batch59/logs/$M.handoff.log" "$B/logs/" || true
  { bash "$W/buildwarn_lines.sh" "$ST" || echo "BUILDWARN-CHECK FAIL buildwarn_lines.sh did not run"; } > "$B/claims/$M/buildwarn"
  if [ $HO = 0 ]; then   # no hand-off: the map is held (never queued for the check) until somebody stages it
    echo "HANDOFF-CHECK FAIL the level was not handed off (logs/$M.handoff.log)" >> "$B/claims/$M/buildwarn"      # the hold below is not written over an existing one
    [ -e "$B/claims/$M/hold" ] || echo "hand-off to the share failed 3 times (see logs/$M.handoff.log)" > "$B/claims/$M/hold"
    alert "hand-off of $M failed 3 times; the map is held, no check queue entry"; say "DONE $M built, HAND-OFF FAILED, held: $line"; exit 0
  fi
  [ "${FINISH_NOQ:-0}" = 1 ] || : > "$B/checkq/$M"
  say "DONE $M ok: $line"; exit 0
fi
fatal=$(grep -aE "FATAL|KILLED" "$B/logs/$M.log" | tail -1 | cut -c1-160); printf '%s' "$fatal" > "$B/claims/$M/fatal"
why="build incomplete: convert_rc=$rc lighting=${lit:--} cook=${cook:--} pak=${pak:--}"
python3 "$HERE/ready_record.py" "$M" --mapsrc "$ROOT/$M" --host "$REC" --fail "$(printf '%s' "$why $fatal" | tr -d "'")" >/dev/null
say "FAILED $M: $why $fatal"; exit 1
