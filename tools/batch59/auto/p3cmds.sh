#!/usr/bin/env bash
# p3cmds.sh look|drop|walk      the commands of the phase 3 preparation slots ON HOST-B (called by p3lane.sh through p3.conf; env P3_MAP P3_PAK P3_SHA P3_OUT P3_HOST).
# They only wrap the phase 3 worker's own scripts (/mnt/nvme/ut4/verify59/p3/p3drop.sh, p3walk.sh), which take its slot lock (flock on p3/slot.lock) for the whole run,
# rsync the current pak from host-a and append their result to host-a's dropq.log / walkq.log in the old format (what release_map.py reads).
# Exit codes (p3lane.sh -> bq.py p3-done):  0 done;  78 skipped (the note says why: nothing to run for this map, or the phase 3 worker has it);  79 later (not counted as a try);  other = failed.
# drop / walk: a map without a hand-made dropq.list line / volrisk spec gets one made by p3spec.py from the build's own outputs (nav output, floor check, collision QA,
# source map volumes; no Unreal): the file is piped over ssh to host-a and run there (python3 - ...), it writes ONLY when no line / spec exists (hand-made ones win).
# Env overrides: P3_DIR (phase 3 worker's directory on host-b), N3 (ssh target of host-a), N3DIR (host-a mapport dir), CHECKDIR (host-b batch59check dir), P3_MAX_CLIENTS (default 2).
set -u
_HD="$(cd "$(dirname "${BASH_SOURCE[0]:-$0}")" && pwd)"; for _p in "$_HD" "$_HD/.." "$_HD/../.." "$_HD/../../.."; do [ -f "$_p/hostenv.sh" ] && { . "$_p/hostenv.sh"; break; }; done; type hostenv_need >/dev/null 2>&1 || { echo "$0: hostenv.sh not found next to the scripts" >&2; exit 78; }
hostenv_need SSH_BATCH ID_BATCH
K="${1:?look|drop|walk}"; M="${P3_MAP:?}"; SHA="${P3_SHA:?}"
P3="${P3_DIR:-/mnt/nvme/ut4/verify59/p3}"; N3="${N3:-$SSH_BATCH}"; D="${N3DIR:-/mnt/nvme/ut4/mapport}"; CK="${CHECKDIR:-/mnt/nvme/ut4/mapport/batch59check}"
n3() { ssh -o BatchMode=yes -o ConnectTimeout=20 "$N3" "$@"; }
GEN="${P3SPEC:-$_HD/p3spec.py}"      # the generator lives next to this script; it runs on host-a (reads host-a's build outputs): piped over ssh
gen() { [ -f "$GEN" ] || { echo "no generator $GEN"; return 1; }; n3 "P3S_BASE=$D python3 - $1 $M --write" < "$GEN"; }
[ -e "$P3/claims/$M" ] && { echo "skipped: the phase 3 worker has $M (claims/$M)"; exit 78; }
# the pak the worker's scripts will rsync (host-a recovered/<Map>/paks) must be the one that passed: same sha256 as the test queue's
cur=$(n3 "sha256sum $D/recovered/$M/paks/$M-Recovered-LinuxNoEditor.pak 2>/dev/null | cut -d' ' -f1")
[ "$K" = look ] || [ "$cur" = "$SHA" ] || { echo "skipped: $ID_BATCH recovered/$M/paks is not the pak that passed (${cur:0:12} vs ${SHA:0:12})"; exit 78; }
# looks and drops in one client start (batch59_check.sh, CHECK_DROPS=1): when the check run already put this pak's complete drop result into dropq.log there is nothing to run
if [ "$K" = drop ]; then pm5=$(n3 "md5sum $D/recovered/$M/paks/$M-Recovered-LinuxNoEditor.pak 2>/dev/null | cut -c1-12"); [ -z "$pm5" ] || ! n3 "grep -q ' $M .* pak=$pm5' $D/verify59-n3/floor3/dropq.log" || { echo "done: the check run already made the drop result for this pak (looks and drops in one client start)"; exit 0; }; fi
clients=$(docker ps --format '{{.Names}}' 2>/dev/null | grep -c ut4view); [ "$K" = look ] || [ "${clients:-0}" -lt "${P3_MAX_CLIENTS:-2}" ] || { echo "later: $clients clients run on this host (max ${P3_MAX_CLIENTS:-2})"; exit 79; }
case "$K" in
  look)   # the pictures come from host-b's check loop (batch59check); here: present for this pak, or ask for them (touch host-a checkq/<Map>)
    c="$CK/$M/view/v1/$M/contact.png"; pm=$(n3 "stat -c %Y $D/recovered/$M/paks/$M-Recovered-LinuxNoEditor.pak 2>/dev/null"); cm=$(stat -c %Y "$c" 2>/dev/null || echo 0)
    if [ -f "$c" ] && [ "${pm:-0}" -le "$cm" ]; then ln -sfn "$CK/$M/view/v1/$M" "$P3_OUT/look" 2>/dev/null; echo "looks present: $CK/$M/view/v1/$M"; exit 0; fi
    n3 "touch $D/work-mapport/batch59/checkq/$M" && echo "skipped: looks requested (checkq/$M touched); the check loop makes them" ; exit 78;;
  drop)
    l=$(n3 "grep -m1 '^$M|' $D/verify59-n3/floor3/dropq.list")
    if [ -z "$l" ]; then
      g=$(gen drop 2>&1 | cut -c1-300); [ -z "$g" ] || echo "$g"
      l=$(n3 "grep -m1 '^$M|' $D/verify59-n3/floor3/dropq.list"); [ -n "$l" ] || { echo "skipped: no dropq.list line for $M and p3spec.py made none: $(echo "$g" | tail -1 | cut -c1-120)"; exit 78; }
    fi
    IFS='|' read -r _ _ a b c <<< "$l"; bash "$P3/p3drop.sh" "$M" "$a" "$b" "$c";;
  walk)
    n3 "test -f $D/verify59-n3/volrisk/specs/$M.json" || { g=$(gen walk 2>&1 | cut -c1-300); [ -z "$g" ] || echo "$g"; }
    n3 "test -f $D/verify59-n3/volrisk/specs/$M.json" || { echo "skipped: no volrisk spec for $M and p3spec.py made none: $(echo "$g" | tail -1 | cut -c1-120)"; exit 78; }
    [ -f "$P3/volrisk/specs/$M.json" ] || scp -q -o BatchMode=yes "$N3:$D/verify59-n3/volrisk/specs/$M.json" "$P3/volrisk/specs/$M.json" || exit 1
    bash "$P3/p3walk.sh" "$M";;
  *) echo "unknown kind $K"; exit 2;;
esac
