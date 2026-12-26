#!/usr/bin/env bash
# p3cmds_rl.sh drop|walk     the commands of the phase 3 DROP and WALK slot on the rootless build host (host-d; called by p3lane.sh through p3.conf; env P3_MAP P3_PAK P3_SHA P3_OUT P3_HOST P3_BASE).
# Same inputs and same result files as p3cmds.sh (host-b), but the client runs through client_guard.sh: memory check (mapport_wait_budget + a floor of 4 GB available), the host's BAKE LOCK for
# the whole run (one of bake / big copy / client run at a time; a waiting bake takes the next turn), the client's container capped (P3R_MEM).  No looks here: the pictures of this GPU show streaks.
# Result: appended to host-a's dropq.log / walkq.log (header line + " host=<this host>"), copy in $P3_OUT.  For the first SPOT_N (10) runs of the slot one, picked at random by the slot itself, is
# repeated on host-b through its own phase 3 scripts and compared with p3cmp.py: "spot check ... AGREE|DIFFER" is the last line of the note.
# Exit codes (p3lane.sh -> bq.py p3-done):  0 done;  76 a finding here: the job goes back, not for this host;  78 skipped (the note says why);  79 later (memory / lock not free, client killed for memory: not counted as a try);  other = failed.
# Env: P3_BASE (this host's base dir: has mapport_host.env, checker-client/, work-mapport/; set by p3lane.sh), P3R_CLIENT, CLIENT_CAP/P3R_MEM (6g default), N3 N3DIR P3_DIR (as p3cmds.sh), SPOT_N.
set -u
_HD="$(cd "$(dirname "${BASH_SOURCE[0]:-$0}")" && pwd)"; for _p in "$_HD" "$_HD/.." "$_HD/../.." "$_HD/../../.."; do [ -f "$_p/hostenv.sh" ] && { . "$_p/hostenv.sh"; break; }; done; type hostenv_need >/dev/null 2>&1 || { echo "$0: hostenv.sh not found next to the scripts" >&2; exit 78; }
hostenv_need SSH_BATCH ID_BATCH SSH_CHECK
K="${1:?drop|walk}"; M="${P3_MAP:?}"; SHA="${P3_SHA:?}"; B="${P3_BASE:?P3_BASE}"; N3="${N3:-$SSH_BATCH}"; D="${N3DIR:-/mnt/nvme/ut4/mapport}"; P3="${P3_DIR:-/mnt/nvme/ut4/verify59/p3}"
W="$B/p3slot"; mkdir -p "$W/paks" "$W/out/vp"; CK="${CHECKTOOLS:-$_HD/../check}"
n3() { ssh -o BatchMode=yes -o ConnectTimeout=20 "$N3" "$@"; }
GEN="${P3SPEC:-$_HD/p3spec.py}"; gen() { [ -f "$GEN" ] || { echo "no generator $GEN"; return 1; }; n3 "P3S_BASE=$D python3 - $1 $M --write" < "$GEN"; }
[ -e "$B/GUARD_TRIPPED" ] && { echo "later: the health guard of this host has tripped"; exit 79; }
cur=$(n3 "sha256sum $D/recovered/$M/paks/$M-Recovered-LinuxNoEditor.pak 2>/dev/null | cut -d' ' -f1")
[ "$cur" = "$SHA" ] || { echo "skipped: recovered/$M/paks is not the pak that passed (${cur:0:12} vs ${SHA:0:12})"; exit 78; }
# looks and drops in one client start (batch59_check.sh, CHECK_DROPS=1): when the check run already put this pak's complete drop result into dropq.log there is nothing to run
if [ "$K" = drop ]; then pm5=$(n3 "md5sum $D/recovered/$M/paks/$M-Recovered-LinuxNoEditor.pak 2>/dev/null | cut -c1-12"); [ -z "$pm5" ] || ! n3 "awk -v m=' $M ' -v p='pak=$pm5 ' '/^== /{ok=(index(\$0,m) && index(\$0 \" \",p) && \$0 !~ / (hand|probe|extra-nodes)/); a=0; b=0; c=0} ok && /^-- low1/{a=1} ok && /^-- low2/{b=1} ok && /^-- low3/{c=1} ok && a && b && c{f=1} END{exit !f}' $D/verify59-n3/floor3/dropq.log" || { echo "done: the check run already made the drop result for this pak (looks and drops in one client start)"; exit 0; }; fi   # only a block with this pak AND the three low points counts: a hand probe block (extra nodes, one point) never settles the row (FR-Mars 2026-12-26: 9 s)
R="rl-$(echo "$M" | cut -d- -f2- | tr -cd 'A-Za-z0-9' | cut -c1-14)-$(date -u +%H%M)-$K"
case "$K" in
  drop) l=$(n3 "grep -m1 '^$M|' $D/verify59-n3/floor3/dropq.list")
        if [ -z "$l" ]; then g=$(gen drop 2>&1 | cut -c1-300); [ -z "$g" ] || echo "$g"; l=$(n3 "grep -m1 '^$M|' $D/verify59-n3/floor3/dropq.list"); fi
        [ -n "$l" ] || { echo "skipped: no dropq.list line for $M and p3spec.py made none: $(echo "${g:-}" | tail -1 | cut -c1-120)"; exit 78; }
        IFS='|' read -r _ _ a b c <<< "$l"; ARGS=("$a" "$b" "$c"); LOGF=dropq.log;;
  walk) sg=$(gen stale 2>&1 | tail -2 | tr '\n' ' ' | cut -c1-200); case "$sg" in *"set aside"*) echo "walk: $sg";; esac    # a spec of an older generator whose warm-up point is a red start is set aside and made again (as in p3cmds_all.sh)
        n3 "test -f $D/verify59-n3/volrisk/specs/$M.json" || { g=$(gen walk 2>&1 | cut -c1-300); [ -z "$g" ] || echo "$g"; }
        n3 "test -f $D/verify59-n3/volrisk/specs/$M.json" || { echo "skipped: no volrisk spec for $M and p3spec.py made none: $(echo "${g:-}" | tail -1 | cut -c1-120)"; exit 78; }
        scp -q -o BatchMode=yes "$N3:$D/verify59-n3/volrisk/specs/$M.json" "$W/$M.spec.json" || exit 1; ARGS=("$W/$M.spec.json"); LOGF=walkq.log;;
  *) echo "unknown kind $K"; exit 2;;
esac
PAK="$W/paks/$M-Recovered-LinuxNoEditor.pak"
ionice -c3 nice -n 19 rsync -a --bwlimit="${P3_BWLIMIT:-30m}" "$N3:$D/recovered/$M/paks/$M-Recovered-LinuxNoEditor.pak" "$PAK" || exit 1
scp -q -o BatchMode=yes "$N3:$D/recovered/$M/viewpoints.json" "$W/out/vp/$M.json" || exit 1
export P3R_CLIENT="${P3R_CLIENT:-$B/checker-client/Linux}" P3R_OUT="$W/out" P3R_TOOLS="$CK" P3R_MEM="${P3R_MEM:-${CLIENT_CAP:-6g}}" CROUCH=1
MAPPORT_BAKE_LOCK="${MAPPORT_BAKE_LOCK:-$B/work-mapport/batch59/bake.lock}" MAPPORT_HOST_ENV="$B/mapport_host.env" MAPPORT_ENV_SH="${MAPPORT_ENV_SH:-$B/ut4-map-converter/mapport_env.sh}" CLIENT_CAP="${CLIENT_CAP:-6g}" \
  bash "$CK/client_guard.sh" "$R" -- bash "$CK/p3run.sh" "$K" "$R" "$M" "$PAK" "${ARGS[@]}" > "$P3_OUT/run_client.log" 2>&1; rc=$?
[ "$rc" = 79 ] && { echo "later: client run stopped or not started (memory / bake lock): $(tail -1 "$P3_OUT/run_client.log" | cut -c1-100)"; exit 79; }
[ "$rc" = 0 ] || { echo "client run failed rc=$rc: $(tail -1 "$P3_OUT/run_client.log" | cut -c1-100)"; exit "$rc"; }
if grep -q "oom=true" "$W/out/view_$R.log" 2>/dev/null; then echo "later: the client was killed by its memory cap (oom=true): no verdict"; exit 79; fi
RES="$W/out/${K}_$R.res"; [ -s "$RES" ] || { echo "no result file $RES"; exit 1; }
grep -q "^INCOMPLETE" "$RES" && { echo "later: $(grep '^INCOMPLETE' "$RES" | head -1 | cut -c1-120)"; exit 79; }
sed -i "1s/\$/ host=$P3_HOST/" "$RES"; cp "$RES" "$P3_OUT/"
# a finding of this host never holds a map by itself: it goes to <log>.repeat (not to the log the release tool reads) and host-b runs the job again (bq.py p3-done rc 76)
bad=""; grep -q "^VOLUME-CLIENT OK" "$RES" || bad="volumes"; grep -q "^WALK-CHECK" "$RES" && ! grep -q "^WALK-CHECK OK" "$RES" && bad="walk"
[ "$K" = drop ] && awk '/^-- low/{l=1} /^-- /&&!/^-- low/{l=0} l&&(/NO-UTCharacter/||/=-[0-9]/||/MOVE_None/){x=1} END{exit !x}' "$RES" && bad="drop point died"
if [ -n "$bad" ]; then n3 "cat >> $D/verify59-n3/floor3/$LOGF.repeat" < "$RES" || exit 1; echo "finding on $P3_HOST ($bad): repeated on host-b before it counts; see $LOGF.repeat"; exit 76; fi
n3 "cat >> $D/verify59-n3/floor3/$LOGF" < "$RES" || exit 1
spot=""
SN="${SPOT_N:-10}"; n=$(cat "$W/spot.n" 2>/dev/null || echo 0); n=$((n+1)); echo "$n" > "$W/spot.n"
if [ "$n" -le "$SN" ]; then
  [ -s "$W/spot.pick" ] || echo $(( RANDOM % SN + 1 )) > "$W/spot.pick"
  if [ "$n" = "$(cat "$W/spot.pick")" ]; then
    if [ "$K" = drop ]; then ssh -o BatchMode=yes "$SSH_CHECK" "bash $P3/p3drop.sh $M '${ARGS[0]}' '${ARGS[1]}' '${ARGS[2]}'" > "$P3_OUT/spot_other.res" 2>&1
    else ssh -o BatchMode=yes "$SSH_CHECK" "[ -f $P3/volrisk/specs/$M.json ] || scp -q $N3:$D/verify59-n3/volrisk/specs/$M.json $P3/volrisk/specs/$M.json; bash $P3/p3walk.sh $M" > "$P3_OUT/spot_other.res" 2>&1; fi
    if r=$(python3 -I "$CK/p3cmp.py" "$RES" "$P3_OUT/spot_other.res" 2>&1); then spot="spot check (run $n of the first $SN) on host-b: AGREE"; else spot="spot check (run $n of the first $SN) on host-b: DIFFER: $(echo "$r" | head -2 | tr '\n' ';' | cut -c1-200)"; fi
  fi
fi
tail -1 "$RES" | cut -c1-100; [ -z "$spot" ] || echo "$spot"
exit 0
