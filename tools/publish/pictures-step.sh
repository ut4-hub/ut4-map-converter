#!/usr/bin/env bash
# Catalog picture step: at most once per 6 h, own 25 min limit, own clone and commit; any failure is logged and ignored
# (always exits 0). Called from tick.sh in the background:  bash ~/ut4-publish/pictures-step.sh >>~/ut4-publish/pictures.log 2>&1 &
# Force a run: FORCE=1 bash pictures-step.sh
W=$HOME/ut4-publish/work/catalog-pictures; STAMP=$HOME/ut4-publish/pictures.stamp; LOCK=$HOME/ut4-publish/pictures.lock
PY=$HOME/ut4-publish/work/cp-scratch/venv/bin/python
now=$(date +%s)
[ -z "$FORCE" ] && [ -f $STAMP ] && [ $((now - $(cat $STAMP))) -lt 21600 ] && exit 0
[ -e $LOCK ] && [ $((now - $(stat -f %m $LOCK))) -lt 3000 ] && exit 0     # another run (or a stale lock younger than 50 min)
touch $LOCK; echo $now > $STAMP
echo "=== $(date '+%F %T') pictures step"
(
  cd $W || exit 1
  git stash -q 2>/dev/null; git pull -q --rebase || exit 1
  $PY tools/build_previews.py > /tmp/pictures-step.out 2>&1 || { tail -3 /tmp/pictures-step.out; exit 1; }
  grep -E "^\(|warning" /tmp/pictures-step.out
  git add -A docs tools
  git diff --cached --quiet && { echo "no change"; exit 0; }
  git commit -q -m "catalog: pictures update (automatic step)" && git pull --rebase -q && git push -q origin main && echo pushed
) &
pid=$!
( sleep 1500; kill $pid 2>/dev/null ) & killer=$!
wait $pid; rc=$?
kill $killer 2>/dev/null
rm -f $LOCK
[ $rc -ne 0 ] && echo "pictures step failed rc=$rc (ignored)"
exit 0
