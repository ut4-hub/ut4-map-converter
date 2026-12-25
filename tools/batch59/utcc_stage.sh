#!/usr/bin/env bash
# utcc_stage.sh <list file on the batch host> [count]
# Stage the next <count> (default 6) not-yet-staged, not-yet-claimed maps of a mass-pass list on the batch host
# (node3): copy <Map>/mapsrc + <Map>.mapsrc-bundle.tar.gz from the extraction host (node1) into the batch host's
# mapsrc-out, where the workers of every host find them (batch59_worker.sh skips a map with no mapsrc there, so a
# map that is not staged yet is simply passed over and taken on a later pass of the list).
# MODE=relay (default): run on a machine that can ssh to both hosts; the data is piped through it (no trust between
#   the two hosts is needed).   MODE=pull: run with SRC reachable from the batch host by ssh key (rsync on the batch host).
# The copy lands under a temp name and is renamed when complete and its bundle sha256 matches the source's.
set -uo pipefail
LIST="${1:?list file on the batch host}"; N="${2:-6}"
SRC="${UTCC_SRC:-pick@192.168.69.1}"; SRCDIR="${UTCC_SRCDIR:-/mnt/nvme/ut4/mapport/mapsrc-out}"
DST="${UTCC_DST:-pick@192.168.69.3}"; DSTBASE="${UTCC_DSTBASE:-/mnt/nvme/ut4/mapport}"; MODE="${MODE:-relay}"
todo=$(ssh -n "$DST" "cd $DSTBASE && n=0; while read -r M; do [ -n \"\$M\" ] || continue; [ -d work-mapport/batch59/claims/\"\$M\" ] && continue; [ -d mapsrc-out/\"\$M\"/mapsrc ] && continue; echo \"\$M\"; n=\$((n+1)); [ \$n -ge $N ] && break; done < '$LIST'")
[ -n "$todo" ] || { echo "nothing to stage from $LIST"; exit 0; }
printf '%s\n' "$todo" | while IFS= read -r M; do
  q=$(printf '%q' "$M"); t0=$(date +%s)
  want=$(ssh -n "$SRC" "sha256sum $SRCDIR/$q/$q.mapsrc-bundle.tar.gz 2>/dev/null | cut -d' ' -f1")
  [ -n "$want" ] || { echo "SKIP $M: no bundle on the source"; continue; }
  ssh -n "$DST" "rm -rf $DSTBASE/mapsrc-out/.staging.$q && mkdir -p $DSTBASE/mapsrc-out/.staging.$q"
  if [ "$MODE" = pull ]; then
    ssh -n "$DST" "rsync -a $SRC:$SRCDIR/$q/mapsrc $SRC:$SRCDIR/$q/$q.mapsrc-bundle.tar.gz $DSTBASE/mapsrc-out/.staging.$q/"
  else
    ssh -n "$SRC" "tar -C $SRCDIR/$q -cf - mapsrc $q.mapsrc-bundle.tar.gz" | ssh "$DST" "tar -C $DSTBASE/mapsrc-out/.staging.$q -xf -"
  fi
  got=$(ssh -n "$DST" "sha256sum $DSTBASE/mapsrc-out/.staging.$q/$q.mapsrc-bundle.tar.gz 2>/dev/null | cut -d' ' -f1")
  if [ "$got" = "$want" ] && ssh -n "$DST" "[ -f $DSTBASE/mapsrc-out/.staging.$q/mapsrc/map.json ] || ls $DSTBASE/mapsrc-out/.staging.$q/mapsrc/map.json.gz >/dev/null 2>&1"; then
    ssh -n "$DST" "[ -e $DSTBASE/mapsrc-out/$q ] || mv $DSTBASE/mapsrc-out/.staging.$q $DSTBASE/mapsrc-out/$q"; echo "STAGED $M $(( $(date +%s)-t0 ))s sha=${got:0:12}"
  else
    ssh -n "$DST" "rm -rf $DSTBASE/mapsrc-out/.staging.$q"; echo "FAIL $M: bundle sha mismatch or no map.json (want ${want:0:12} got ${got:0:12})"
  fi
done
