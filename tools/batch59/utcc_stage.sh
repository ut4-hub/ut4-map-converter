#!/usr/bin/env bash
# utcc_stage.sh <list file on the batch host> [count]
# Stage the next <count> (default 6) not-yet-staged, not-yet-claimed maps of a mass-pass list on the batch host
# (host-a): copy <Map>/mapsrc + <Map>.mapsrc-bundle.tar.gz from the extraction host (host-c) into the batch host's
# mapsrc-out, where the workers of every host find them (batch59_worker.sh skips a map with no mapsrc there, so a
# map that is not staged yet is simply passed over and taken on a later pass of the list).
# MODE=relay (default): run on a machine that can ssh to both hosts; the data is piped through it (no trust between
#   the two hosts is needed).   MODE=pull: run with SRC reachable from the batch host by ssh key (rsync on the batch host).
# The copy lands under a temp name and is renamed when complete and its bundle sha256 matches the source's.
set -uo pipefail
_HD="$(cd "$(dirname "${BASH_SOURCE[0]:-$0}")" && pwd)"; for _p in "$_HD" "$_HD/.." "$_HD/../.." "$_HD/../../.."; do [ -f "$_p/hostenv.sh" ] && { . "$_p/hostenv.sh"; break; }; done; type hostenv_need >/dev/null 2>&1 || { echo "$0: hostenv.sh not found next to the scripts" >&2; exit 78; }
hostenv_need SSH_TEST SSH_BATCH
LIST="${1:?list file on the batch host}"; N="${2:-6}"
. "$(cd "$(dirname "$(readlink -f "$0")")/../.." && pwd)/map_name_ok.sh"     # the one name rule: a refused name is never staged
SRC="${UTCC_SRC:-$SSH_TEST}"; SRCDIR="${UTCC_SRCDIR:-/mnt/nvme/ut4/mapport/mapsrc-out}"
# UTCC_DST=local: this script runs ON the batch host (use with MODE=pull)
DST="${UTCC_DST:-$SSH_BATCH}"; DSTBASE="${UTCC_DSTBASE:-/mnt/nvme/ut4/mapport}"; MODE="${MODE:-relay}"
d() { if [ "$DST" = local ]; then bash -c "$1"; else ssh -n "$DST" "$1"; fi; }
# UTCC_NEED_RECORD=<dir on the source>: stage a map only when its mapsrc-only record exists there (a map waiting for its
# re-dump has none yet, so the old export is never staged)
# names that have no bundle on the source never get staged: say so every time, write one alert line per name on the batch
# host (batch59/host_alerts.tsv) and leave them out, or they take the <count> places of maps that could be staged
have=$(ssh -n "$SRC" "cd $SRCDIR && for d in *; do [ -f \"\$d/\$d.mapsrc-bundle.tar.gz\" ] && echo \"\$d\"; done; true") || have=""
[ -n "$have" ] || { echo "FATAL: cannot list the bundles on $SRC:$SRCDIR"; exit 1; }
missing=$(d "cat '$LIST'" | grep -v '^$' | grep -vxF -f <(printf '%s\n' "$have") || true)
[ -n "$missing" ] && missing=$(printf '%s\n' "$missing" | while IFS= read -r M; do d "[ -d $DSTBASE/mapsrc-out/$(printf '%q' "$M")/mapsrc ]" || echo "$M"; done)
[ -n "$missing" ] && printf '%s\n' "$missing" | while IFS= read -r M; do
  echo "ERROR $M: listed in $LIST but no bundle on $SRC and no mapsrc on the batch host"
  A="$DSTBASE/work-mapport/batch59/host_alerts.tsv"; T="LISTED MAP HAS NO SOURCE: $M"
  d "grep -qF -- $(printf '%q' "$T") $A 2>/dev/null || printf '%s\\t%s\\t%s\\t%s\\n' '$(date -u +%FT%TZ)' stager $(printf '%q' "$T") $(printf '%q' "$LIST") >> $A"
done
# names without their record yet are left out of the <count> places too, and are named in the output
if [ -n "${UTCC_NEED_RECORD:-}" ]; then
  recs=$(ssh -n "$SRC" "cd $UTCC_NEED_RECORD && ls | sed -n 's/\\.json\$//p'") || recs=""
  [ -n "$recs" ] || { echo "FATAL: cannot list the records on $SRC:$UTCC_NEED_RECORD"; exit 1; }
  norec=$(d "cat '$LIST'" | grep -v '^$' | grep -vxF -f <(printf '%s\n' "$recs") || true)
  [ -n "$norec" ] && norec=$(printf '%s\n' "$norec" | while IFS= read -r M; do d "[ -d $DSTBASE/mapsrc-out/$(printf '%q' "$M")/mapsrc ]" || echo "$M"; done)
  [ -n "$norec" ] && { printf '%s\n' "$norec" | sed 's/^/NO RECORD, not staged: /'; missing=$(printf '%s\n%s\n' "$missing" "$norec"); }
fi
MISS64=$(printf '%s\n' "$missing" | base64 | tr -d '\n')
todo=$(d "cd $DSTBASE && n=0; while read -r M; do [ -n \"\$M\" ] || continue; echo $MISS64 | base64 -d | grep -qxF -- \"\$M\" && continue; [ -d work-mapport/batch59/claims/\"\$M\" ] && continue; [ -d mapsrc-out/\"\$M\"/mapsrc ] && continue; echo \"\$M\"; n=\$((n+1)); [ \$n -ge $N ] && break; done < '$LIST'")
[ -n "$todo" ] || { echo "nothing to stage from $LIST"; exit 0; }
printf '%s\n' "$todo" | while IFS= read -r M; do
  map_name_ok "$M" 2>/dev/null || { echo "SKIP $M: $(map_name_ok "$M" 2>&1 | cut -c1-160) (list it under an alias name)"; continue; }
  q=$(printf '%q' "$M"); t0=$(date +%s)
  want=$(ssh -n "$SRC" "sha256sum $SRCDIR/$q/$q.mapsrc-bundle.tar.gz 2>/dev/null | cut -d' ' -f1")
  [ -n "$want" ] || { echo "SKIP $M: no bundle on the source"; continue; }
  d "rm -rf $DSTBASE/mapsrc-out/.staging.$q && mkdir -p $DSTBASE/mapsrc-out/.staging.$q"
  if [ "$MODE" = pull ]; then
    d "rsync -a $SRC:$SRCDIR/$q/mapsrc $SRC:$SRCDIR/$q/$q.mapsrc-bundle.tar.gz $DSTBASE/mapsrc-out/.staging.$q/"
  else
    ssh -n "$SRC" "tar -C $SRCDIR/$q -cf - mapsrc $q.mapsrc-bundle.tar.gz" | { [ "$DST" = local ] && bash -c "tar -C $DSTBASE/mapsrc-out/.staging.$q -xf -" || ssh "$DST" "tar -C $DSTBASE/mapsrc-out/.staging.$q -xf -"; }
  fi
  got=$(d "sha256sum $DSTBASE/mapsrc-out/.staging.$q/$q.mapsrc-bundle.tar.gz 2>/dev/null | cut -d' ' -f1")
  if [ "$got" = "$want" ] && d "[ -f $DSTBASE/mapsrc-out/.staging.$q/mapsrc/map.json ] || ls $DSTBASE/mapsrc-out/.staging.$q/mapsrc/map.json.gz >/dev/null 2>&1"; then
    d "[ -e $DSTBASE/mapsrc-out/$q ] || mv $DSTBASE/mapsrc-out/.staging.$q $DSTBASE/mapsrc-out/$q"; echo "STAGED $M $(( $(date +%s)-t0 ))s sha=${got:0:12}"
  else
    d "rm -rf $DSTBASE/mapsrc-out/.staging.$q"; echo "FAIL $M: bundle sha mismatch or no map.json (want ${want:0:12} got ${got:0:12})"
  fi
done
