#!/usr/bin/env bash
# p3cmds_all.sh [kind]   the "all" command of a phase 3 slot that claimed several kinds of ONE map at once (p3lane.sh with P3_ALL=1, bq.py p3-claim --all-kinds; env P3_KINDS_CLAIMED = "look,drop,walk" or a subset).
# ONE client start does the drop and the walk (p3run.sh all: one cold start, one map load, one lock turn instead of two), the look is taken from the check loop's pictures as p3cmds.sh does.
# Result per kind: <P3_OUT>/<kind>.rc (0 done, 77 no point list yet = queued again with a cool-down and no try, 78 skipped, 74 done with a FINDING (a walk with falls / dead pawns / steps not judged), 79 later, other failed; p3lane.sh passes each to bq.py p3-done) and the result files appended to host-a's dropq.log / walkq.log as before.
# Needs: P3_MAP P3_PAK P3_SHA P3_OUT P3_HOST P3_BASE P3_KINDS_CLAIMED; env as p3cmds_rl.sh (N3 N3DIR P3R_CLIENT P3R_MEM; CHECKTOOLS = dir with p3run.sh, ut4view.sh ...).  P3_GUARD=1 runs the client through client_guard.sh
# (a host with a bake lock: the rootless build host); without it the client lock of ut4view.sh orders the run (first come, first served).
# A kind that cannot be run (no drop point list, no walk spec, pak is not the one that passed) is skipped on its own; the other kind still runs.  When only one of drop / walk can run, p3run.sh runs that one.
set -u
_HD="$(cd "$(dirname "${BASH_SOURCE[0]:-$0}")" && pwd)"; for _p in "$_HD" "$_HD/.." "$_HD/../.." "$_HD/../../.."; do [ -f "$_p/hostenv.sh" ] && { . "$_p/hostenv.sh"; break; }; done; type hostenv_need >/dev/null 2>&1 || { echo "$0: hostenv.sh not found next to $0" >&2; exit 2; }
hostenv_need SSH_BATCH
# P3_SELFTEST=1 (p3lane.sh runs it before the first claim): the tools, the client and the graphics device are there; rc 2 and one clear line when not
if [ -n "${P3_SELFTEST:-}" ]; then
  HID="${P3_HOST:-}"; CK="${CHECKTOOLS:-$(hostenv_var "$HID" CHECKTOOLS)}"; CK="${CK:-$_HD/../check}"; CL="${P3R_CLIENT:-$(hostenv_var "$HID" CLIENT)}"
  for f in p3run.sh ut4view.sh droptail.sh walktail.sh client_queue.sh p3_mkwalk.py gvdigest.py walk_judge.py volume_client.py; do [ -f "$CK/$f" ] || { echo "SELFTEST: $f is missing in $CK (H_${HID}_CHECKTOOLS)"; exit 2; }; done
  [ -e "${CL:-/nonexistent}/UnrealTournament/Binaries/Linux/UnrealTournament" ] || { echo "SELFTEST: no client in '${CL:-}' (H_${HID}_CLIENT)"; exit 2; }
  docker info >/dev/null 2>&1 || { echo "SELFTEST: docker does not answer"; exit 2; }
  ls /dev/dri/renderD* >/dev/null 2>&1 || { echo "SELFTEST: no graphics render device in /dev/dri"; exit 2; }
  echo "SELFTEST ok: tools in $CK, client in $CL"; exit 0
fi
# the old phase 3 worker (verify59/p3) writes claims/<Map> while it works on a map: this lane stays away from it.  A claim whose worker is GONE is ignored: older than P3_CLAIM_STALE_S (default 2 h) and no process
# on this host has the claims directory's tree and the map in its command line.  A claim written by hand for a hold (the word "hold" or "hand" in the file) never goes stale.
if [ -n "${P3_MAP:-}" ] && [ -e "${P3_DIR:-/mnt/nvme/ut4/verify59/p3}/claims/${P3_MAP:-}" ]; then
  _cl="${P3_DIR:-/mnt/nvme/ut4/verify59/p3}/claims/$P3_MAP"; _age=$(( $(date +%s) - $(stat -c %Y "$_cl" 2>/dev/null || stat -f %m "$_cl" 2>/dev/null || echo 0) ))
  if [ "$_age" -gt "${P3_CLAIM_STALE_S:-7200}" ] && ! grep -qiE "hold|hand" "$_cl" 2>/dev/null && ! ps -eo args | grep -F -- "$P3_MAP" | grep -v grep | grep -qF -- "${P3_DIR:-/mnt/nvme/ut4/verify59/p3}"; then
    echo "claim of $P3_MAP ignored: ${_age}s old and no worker process has it"
  else echo "skipped: the phase 3 worker has ${P3_MAP} (claims/${P3_MAP})"; exit 78; fi
fi
M="${P3_MAP:?}"; SHA="${P3_SHA:?}"; B="${P3_BASE:?P3_BASE}"; KS="${P3_KINDS_CLAIMED:-${1:?kind(s) or P3_KINDS_CLAIMED}}"; OUTD="${P3_OUT:?}"; N3="${N3:-$SSH_BATCH}"; D="${N3DIR:-/mnt/nvme/ut4/mapport}"
W="$B/p3slot"; mkdir -p "$W/paks" "$W/out/vp"
# per-host settings of the local file (hosts.local.env: H_<id>_CHECKTOOLS = dir with p3run.sh ut4view.sh droptail.sh walktail.sh ..., H_<id>_CLIENT = client dir, H_<id>_P3MEM = container cap)
HID="${P3_HOST:-}"; CK="${CHECKTOOLS:-$(hostenv_var "$HID" CHECKTOOLS)}"; CK="${CK:-$_HD/../check}"; [ -f "$CK/p3run.sh" ] || { echo "no p3run.sh in $CK (set H_${HID}_CHECKTOOLS)"; exit 2; }
P3R_CLIENT="${P3R_CLIENT:-$(hostenv_var "$HID" CLIENT)}"; P3R_MEM="${P3R_MEM:-$(hostenv_var "$HID" P3MEM)}"
# container cap by map: 12 GB for a normal map (a client uses about 8 GB; the host guard counts the cap), P3_BIG_MAPS (default the three known big ones) keep the host's cap (20 GB); a slot 2 cap is already set by p3lane.sh
case " ${P3_BIG_MAPS:-FR-U-Party FR-Mars FR-TheObservatory} " in *" ${P3_MAP:-}"" "*) ;; *) _c="${P3R_MEM%[gG]}"; [ "${_c:-0}" -gt "${P3_NORMAL_CAP_G:-12}" ] 2>/dev/null && P3R_MEM="${P3_NORMAL_CAP_G:-12}g";; esac
n3() { ssh -o BatchMode=yes -o ConnectTimeout=20 "$N3" "$@"; }
rc_() { echo "$2" > "$OUTD/$1.rc"; }
has() { case ",$KS," in *",$1,"*) return 0;; esac; return 1; }
for k in ${KS//,/ }; do rc_ "$k" 0; done
# one kind claimed (p3lane.sh without --all-kinds): the command's exit code is that kind's code (p3lane.sh reads $?, not the .rc files)
trap 'case "$KS" in *,*) ;; *) exit "$(cat "$OUTD/$KS.rc" 2>/dev/null || echo 1)";; esac' EXIT
GEN="${P3SPEC:-$_HD/p3spec.py}"; gen() { [ -f "$GEN" ] || { echo "no generator $GEN"; return 1; }; n3 "P3S_BASE=$D python3 - $1 $M --write" < "$GEN"; }
[ -e "$B/GUARD_TRIPPED" ] && { echo "later: the health guard of this host has tripped"; for k in ${KS//,/ }; do rc_ "$k" 79; done; exit 79; }
cur=$(n3 "sha256sum $D/recovered/$M/paks/$M-Recovered-LinuxNoEditor.pak 2>/dev/null | cut -d' ' -f1")
PAKOK=1; [ "$cur" = "$SHA" ] || { PAKOK=0; echo "skipped: recovered/$M/paks is not the pak that passed (${cur:0:12} vs ${SHA:0:12})"; }
PAKMD5=$(n3 "md5sum $D/recovered/$M/paks/$M-Recovered-LinuxNoEditor.pak 2>/dev/null | cut -c1-12")
# look: present for this pak, else ask the check loop for it (as p3cmds.sh)
if has look; then
  CK3="${CHECKDIR:-$D/batch59check}"; c="$CK3/$M/view/v1/$M/contact.png"; pm=$(n3 "stat -c %Y $D/recovered/$M/paks/$M-Recovered-LinuxNoEditor.pak 2>/dev/null"); cm=$(stat -c %Y "$c" 2>/dev/null || echo 0)
  if [ -f "$c" ] && [ "${pm:-0}" -le "$cm" ]; then ln -sfn "$CK3/$M/view/v1/$M" "$OUTD/look" 2>/dev/null; echo "look: pictures present"; else n3 "touch $D/work-mapport/batch59/checkq/$M"; echo "look: requested (checkq/$M touched)"; rc_ look 78; fi
fi
DARGS=(); WARGS=(); DO_D=0; DO_W=0
if has drop; then
  if [ "$PAKOK" = 0 ]; then rc_ drop 78
  elif n3 "awk -v m=' $M ' -v p='pak=$PAKMD5 ' '/^== /{ok=(index(\$0,m) && index(\$0 \" \",p) && \$0 !~ / (hand|probe|extra-nodes)/); a=0; b=0; c=0} ok && /^-- low1/{a=1} ok && /^-- low2/{b=1} ok && /^-- low3/{c=1} ok && a && b && c{f=1} END{exit !f}' $D/verify59-n3/floor3/dropq.log"; then echo "drop: the check run already made the result"; rc_ drop 0      # a block with this pak AND the three low points of a drop run: a hand probe's block never settles the row (2026-12-26 H21)
  else l=$(n3 "grep -m1 '^$M|' $D/verify59-n3/floor3/dropq.list")
    if [ -z "$l" ]; then g=$(gen drop 2>&1 | cut -c1-300); case "$g" in *"no floor check samples"*|*"tsv absent"*) NOPT=drop;; esac; l=$(n3 "grep -m1 '^$M|' $D/verify59-n3/floor3/dropq.list"); fi
    if [ -n "$l" ]; then IFS='|' read -r _ _ a b c <<< "$l"; DARGS=("$a" "$b" "$c"); DO_D=1; elif [ "${NOPT:-}" = drop ]; then echo "drop: no point list yet for $M (no path nodes, no floor check output): back in the queue, no try"; rc_ drop 77
    else echo "drop: skipped, no dropq.list line for $M"; rc_ drop 78; fi
  fi
fi
if has walk; then
  if [ "$PAKOK" = 0 ]; then rc_ walk 78
  else sg=$(gen stale 2>&1 | tail -2 | tr '\n' ' ' | cut -c1-200); case "$sg" in *"set aside"*) echo "walk: $sg";; esac    # a spec of an older generator whose warm-up point is a red start: made again below
    n3 "test -f $D/verify59-n3/volrisk/specs/$M.json" || { g=$(gen walk 2>&1 | cut -c1-300); }
    if n3 "test -f $D/verify59-n3/volrisk/specs/$M.json"; then scp -q -o BatchMode=yes "$N3:$D/verify59-n3/volrisk/specs/$M.json" "$W/$M.spec.json" && { WARGS=("$W/$M.spec.json"); DO_W=1; } || rc_ walk 1
    elif case "$g" in *"nothing to test"*"tsv present"*) true;; *) false;; esac; then echo "walk: nothing to walk: the floor check exists and has no findings ($g)"
      # a row is "done" only with a block of this pak in walkq.log (2026-12-26 AlphainSpain: done, no block): the finding "nothing to walk" gets its own block, which release_map.py never reads as a walk
      printf '== %s %s nowalk-%s pak=%s host=%s no-client-run\nWALK-CHECK NOTHING-TO-WALK %s\n' "$(date -u +%FT%TZ)" "$M" "$(date -u +%H%M)" "$PAKMD5" "$P3_HOST" "$(printf %s "$g" | tr '\n' ' ' | cut -c1-200)" | n3 "cat >> $D/verify59-n3/floor3/walkq.log" && rc_ walk 0 || rc_ walk 1
    elif case "${g:-}" in *"no floor check samples"*|*"tsv absent"*) true;; *) false;; esac; then echo "walk: no point list yet for $M (no floor check output): back in the queue, no try"; rc_ walk 77
    else echo "walk: skipped, no volrisk spec for $M"; rc_ walk 78; fi
  fi
fi
# a row is "done" (rc 0) only when this pak's block is in the log (dropq.log / walkq.log): never on a missing block
blockcheck() {
  for k in drop walk; do
    has $k || continue; [ "$(cat "$OUTD/$k.rc" 2>/dev/null)" = 0 ] || continue
    LG=dropq.log; [ "$k" = walk ] && LG=walkq.log
    n3 "awk -v m=' $M ' -v p='pak=$PAKMD5 ' -v k=$k '/^== /{ok=(index(\$0,m) && index(\$0 \" \",p) && (k==\"walk\" || \$0 !~ / (hand|probe|extra-nodes)/))} ok{f=1} END{exit !f}' $D/verify59-n3/floor3/$LG" || { echo "$k: no block of this pak ($PAKMD5) in $LG: not done"; rc_ $k 1; }
  done
}
[ "$DO_D$DO_W" = 00 ] && { echo "nothing to run in one client start (look: $( [ -f "$OUTD/look.rc" ] && cat "$OUTD/look.rc" || echo -))"; blockcheck; exit 0; }
[ "$DO_D$DO_W" = 11 ] && K=all; [ "$DO_D$DO_W" = 10 ] && K=drop; [ "$DO_D$DO_W" = 01 ] && K=walk
R="al-$(echo "$M" | cut -d- -f2- | tr -cd 'A-Za-z0-9' | cut -c1-14)-$(date -u +%H%M)-$K"
PAK="$W/paks/$M-Recovered-LinuxNoEditor.pak"
ionice -c3 nice -n 19 rsync -a --bwlimit="${P3_BWLIMIT:-30m}" "$N3:$D/recovered/$M/paks/$M-Recovered-LinuxNoEditor.pak" "$PAK" || { for k in drop walk; do has $k && rc_ $k 1; done; exit 1; }
scp -q -o BatchMode=yes "$N3:$D/recovered/$M/viewpoints.json" "$W/out/vp/$M.json" || { for k in drop walk; do has $k && rc_ $k 1; done; exit 1; }
[ -f "$B/work-mapport/mem_gate.py" ] && export MEMGATE_PY="${MEMGATE_PY:-$B/work-mapport/mem_gate.py}"      # the memory gate of this host (ut4view.sh reserves this client's cap there)
export P3R_CLIENT="${P3R_CLIENT:-$B/checker-client/Linux}" P3R_OUT="$W/out" P3R_TOOLS="$CK" P3R_MEM="${P3R_MEM:-${CLIENT_CAP:-6g}}" CROUCH=1
case "$K" in all) CARGS=("${DARGS[@]}" "${WARGS[@]}");; drop) CARGS=("${DARGS[@]}");; walk) CARGS=("${WARGS[@]}");; esac
runc() {
  if [ "${P3_GUARD:-0}" = 1 ]; then
    MAPPORT_BAKE_LOCK="${MAPPORT_BAKE_LOCK:-$B/work-mapport/batch59/bake.lock}" MAPPORT_HOST_ENV="$B/mapport_host.env" MAPPORT_ENV_SH="${MAPPORT_ENV_SH:-$B/ut4-map-converter/mapport_env.sh}" CLIENT_CAP="${CLIENT_CAP:-6g}" \
      bash "$CK/client_guard.sh" "$R" -- bash "$CK/p3run.sh" "$K" "$R" "$M" "$PAK" "${CARGS[@]}" > "$OUTD/run_client.log" 2>&1; rc=$?
  else bash "$CK/p3run.sh" "$K" "$R" "$M" "$PAK" "${CARGS[@]}" > "$OUTD/run_client.log" 2>&1; rc=$?; fi
}
later() { for k in drop walk; do { [ "$k" = drop ] && [ $DO_D = 1 ] || [ "$k" = walk ] && [ $DO_W = 1 ]; } && rc_ $k "$1"; done; }
OOMNOTE=""
runc
# the client died at its start (SIGSEGV before the map was loaded, "map loaded=False, crashed=True", seen as rc=139 after 8 s on FR-Emberstorm 2026-12-26): no step ran, so no result.  The check loop's own rule: one retry; the second death is an infrastructure end
if [ "$rc" = 0 ] && grep -q "map loaded=False, crashed=True" "$OUTD/run_client.log" 2>/dev/null; then
  echo "the client died at its start (map not loaded): one repeat"; cp "$OUTD/run_client.log" "$OUTD/run_client.try1.log" 2>/dev/null; R="$R-r2"; runc
fi
# the client was killed by its memory cap: the job is repeated ONCE with a cap of P3_OOM_CAP_G (default 24) GB when the host keeps P3_OOM_KEEP_G (default 8) GB free beyond it; a result that only exists at the higher cap carries "client-memory=<cap>" in its first line
if [ "$rc" = 0 ] && grep -q "oom=true" "$W/out/view_$R.log" 2>/dev/null; then
  CAPG="${P3_OOM_CAP_G:-24}"; CURG="${P3R_MEM%[gG]}"; AV="${P3_MEMAVAIL_G:-$(awk '/MemAvailable/{print int($2/1048576)}' /proc/meminfo 2>/dev/null || echo 0)}"
  if [ "$CURG" -lt "$CAPG" ] 2>/dev/null && [ "${AV:-0}" -ge $(( CAPG + ${P3_OOM_KEEP_G:-8} )) ]; then
    echo "oom at a cap of ${P3R_MEM}: repeating once with ${CAPG}g (${AV} GB available on this host)"
    export P3R_MEM="${CAPG}g"; OOMNOTE=" client-memory=${CAPG}g"; R="$R-m$CAPG"; runc
  else echo "oom at a cap of ${P3R_MEM}: no repeat (cap ${CAPG}g, ${AV} GB available, ${P3_OOM_KEEP_G:-8} GB must stay free)"; fi
fi
[ "$rc" = 79 ] && { echo "later: client run stopped or not started: $(tail -1 "$OUTD/run_client.log" | cut -c1-100)"; later 79; exit 79; }
[ "$rc" = 0 ] || { echo "client run failed rc=$rc: $(tail -1 "$OUTD/run_client.log" | cut -c1-100)"; later "$rc"; exit "$rc"; }
grep -q "memory gate: no start" "$W/out/view_$R.log" "$OUTD/run_client.log" 2>/dev/null && { echo "later: the memory gate of this host gave no client start (no verdict)"; later 79; exit 79; }
grep -q "oom=true" "$W/out/view_$R.log" 2>/dev/null && { echo "later: the client was killed by its memory cap (oom=true): no verdict"; later 79; exit 79; }
# a client killed from outside (rc 137 = SIGKILL: the host ran out of memory as a whole, 2026-12-26 10:44Z): infrastructure, never a finding about the map
grep -qE "client rc=(137|9) " "$W/out/view_$R.log" 2>/dev/null && { echo "later: the client was killed from outside (rc 137, host memory): no verdict"; later 79; exit 79; }
for k in drop walk; do
  { [ "$k" = drop ] && [ $DO_D = 1 ]; } || { [ "$k" = walk ] && [ $DO_W = 1 ]; } || continue
  RES="$W/out/${k}_$R.res"; LOGF=dropq.log; [ "$k" = walk ] && LOGF=walkq.log
  if [ ! -s "$RES" ]; then echo "$k: no result file"; rc_ $k 1; continue; fi
  # a walk where no step ran at all (not_run = all steps) or a client that died before the map: no result, an infrastructure end with a repeat and a cool-down, never "done"
  if [ "$k" = walk ] && grep -qE "^WALK-CHECK INCONCLUSIVE died=0 of ([0-9]+) not_run=\1( |$)" "$RES"; then echo "fast failure: $k: no step ran (the client ended before the first step)"; rc_ $k 79; continue; fi
  if grep -q "map loaded=False, crashed=True" "$OUTD/run_client.log" 2>/dev/null; then echo "fast failure: $k: the client died at its start twice"; rc_ $k 79; continue; fi
  if grep -q "^INCOMPLETE" "$RES"; then echo "$k: later: $(grep '^INCOMPLETE' "$RES" | head -1 | cut -c1-120)"; rc_ $k 79; continue; fi
  sed -i "1s/\$/ host=$P3_HOST one-start$OOMNOTE/" "$RES"; cp "$RES" "$OUTD/"
  n3 "cat >> $D/verify59-n3/floor3/$LOGF" < "$RES" || { rc_ $k 1; continue; }
  echo "$k: $(tail -1 "$RES" | cut -c1-100)"
  # a walk with falls, dead pawns or steps nobody could judge is a FINDING, not "done and fine": rc 74 (the row is done, the note says FINDING; the result is in walkq.log)
  if [ "$k" = walk ]; then wc=$(grep -m1 '^WALK-CHECK' "$RES" | cut -c1-110); case "$wc" in ""|"WALK-CHECK OK"*) ;; *) rc_ walk 74; echo "walk: FINDING: $wc";; esac; fi
done
blockcheck
[ "$(cat "$OUTD/walk.rc" 2>/dev/null)" = 74 ] && case "$KS" in *,*) ;; *) exit 74;; esac    # one kind claimed: the lane takes the exit code of the script
exit 0
