#!/usr/bin/env bash
. "${UT_PUBLISH_ENV:-$HOME/ut4-publish/hosts.env}" || { echo "no hosts.env (see tools/publish/hosts.env.example)"; exit 1; }
# One publish pass (edited freely; the loop re-reads this file every iteration).
export UT4_INSTALL=$HOME/ut4-publish/clones/pub-ui MAPSRC_REPO=$HOME/ut4-publish/clones/pub-ms
CONV=${UT_CONVERTER:?set UT_CONVERTER in hosts.env}
export MAC_SCRATCH=$HOME/ut4-publish/mac-scratch   # internal disk: the UE59Mac image and its host drive are nearly full
export MAC_CONTENT_OVERLAY=$HOME/ut4-publish/work/stockcmp/restore/new MAC_STOCK_LIST=$HOME/ut4-publish/work/stockcmp/restore/stock-packages.txt   # correct stock files over the read-only Mac tree (188 files, 2026-12-26)
echo "=== $(date '+%F %T') tick"
(cd $UT4_INSTALL && git pull -q --ff-only 2>/dev/null)
# 0) map build lanes alive on every host?
bash $HOME/ut4-publish/lanes-check.sh
# 1) Mac cooks for ready maps that lack a Mac pak (skips itself if another cook is running)
BP=$HOME/ut4-publish/basepak-mac.txt
gh release download client-mac-59-nightly -R ut4-hub/ut4-install -p basepak-mac.txt -O "$BP.new" --clobber 2>/dev/null && mv "$BP.new" "$BP"
# the Mac needs no network share any more (2026-12-26): batch59_mac.sh fetches each hand-off by rsync over ssh; nothing here may touch ~/mnt
export MAC_DDC_MAX_GB=10 MAC_FREE_MARGIN_GB=12   # below 12 GB free no Mac cook starts (disk was nearly full 2026-12-26)
# the Mac step runs in the BACKGROUND (own lock mac.lock, time limit MAC_STEP_LIMIT, see mac-step.sh): a hanging cook never holds up the Linux and Windows uploads below
if [ -e $HOME/ut4-publish/MAC_HOLD ]; then echo "[mac] hold: $(head -1 $HOME/ut4-publish/MAC_HOLD)"
elif [ -s "$BP" ] && [ -d /Volumes/UE59Mac ]; then
  nohup bash $HOME/ut4-publish/mac-step.sh $CONV "$BP" >/dev/null 2>&1 < /dev/null &
  echo "[mac] step started in the background (or already running)"
else echo "[mac] skipped (basepak/volume missing)"; fi
# 2) drain ready records: linux+mac paks, archive, bundles, mapsrc
(cd $MAPSRC_REPO && git fetch -q origin && { git show-ref -q --verify refs/remotes/origin/mapsrc-59 && git checkout -q -B mapsrc-59 origin/mapsrc-59 || git checkout -q -B mapsrc-59 origin/main; })
(cd $CONV && lockf -k $HOME/ut4-publish/release.lock bash publish_ready.sh $UT_QUEUE_SSH:/mnt/nvme/ut4/mapport/work-mapport/ready 2>&1 | grep -E 'published|bundle |pushed|done:|FAIL|refus|REFUSE|is not public|ready, but|error')
# 2b) UTCC community map source (engine-free records) -> ut4-mapsrc-{ctf,dm,misc} + index entries; its own clones and pinned script
if [ -e $HOME/ut4-publish/UTCC_ON ]; then
  U=$HOME/ut4-publish/utcc
  UTCC_REPOS_DIR=$U MAPSRC_REPO=$U/ut4-map-sources-utcc STATE=$U/state.json STAGE=$U/stage \
    bash $U/conv/publish_utcc.sh --live --batch ${UTCC_BATCH:-40} $UT_PLAY_SSH:/mnt/nvme/ut4/mapport/utcc-stage/ready 2>&1 | grep -E 'pushed|done:|FAIL|REFUSE' | sed 's/^/[utcc] /'
fi
# 2c) tell the Windows VM which maps are released on Linux (its poller cooks only these; the paks are uploaded by step 3)
bash $HOME/ut4-publish/released-list.sh 2>&1 | tail -3
# 3) windows paks cooked by the VM poller
if [ -e $HOME/ut4-publish/WIN_HOLD ]; then echo "[win] hold: $(head -1 $HOME/ut4-publish/WIN_HOLD)"; else
lockf -k $HOME/ut4-publish/release.lock bash $HOME/ut4-publish/publish-win.sh 2>&1 | tail -4
fi
# 4) merge map sources into main
bash $HOME/ut4-publish/merge-mapsrc.sh 2>&1 | grep -v "nothing to do" | tail -3
# 5) catalog pictures: at most every 6 h, in the background, own lock, limit and commit; never blocks publishing
bash $HOME/ut4-publish/pictures-step.sh >> $HOME/ut4-publish/pictures.log 2>&1 &
