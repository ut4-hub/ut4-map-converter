#!/usr/bin/env bash
. "${UT_PUBLISH_ENV:-$HOME/ut4-publish/hosts.env}" || { echo "no hosts.env (see tools/publish/hosts.env.example)"; exit 1; }
# The Mac cook step of one publish pass, run in the BACKGROUND by tick.sh (so Linux and Windows uploads never wait for it).
# Own lock (mac.lock: a second copy exits at once), time limit MAC_STEP_LIMIT (default 3 h; a single cook takes about 10-20 min).
# At the limit: stop only the processes this step started (its own child tree, each by PID after reading its command line), one line in drain.log with the map name.
# usage: mac-step.sh <converter dir> <basepak list>
CONV=$1; BP=$2; LOG=${MAC_STEP_LOG:-$HOME/ut4-publish/drain.log}; LOCK=${MAC_LOCK:-$HOME/ut4-publish/mac.lock}; OUT=${MAC_STEP_OUT:-$HOME/ut4-publish/mac-step.out}; SCR=${MAC_SCRATCH:-$HOME/ut4-publish/mac-scratch}; LIMIT=${MAC_STEP_LIMIT:-10800}
tree() { local p=$1 c; echo $p; for c in $(ps -axo pid=,ppid= | awk -v p=$p '$2==p{print $1}'); do tree $c; done; }
( cd "$CONV" && exec lockf -k -t 0 "$LOCK" bash batch59_mac.sh $UT_QUEUE_SSH /mnt/nvme/ut4/mapport /mnt/ut4-ddc/handoff "$BP" ) > "$OUT" 2>&1 &
S=$!; t0=$(date +%s)
while kill -0 $S 2>/dev/null; do
  if [ $(( $(date +%s) - t0 )) -ge "$LIMIT" ]; then
    M=$(ls -t $SCR/*_mac.status 2>/dev/null | head -1 | sed 's#.*/##; s#_mac.status##')
    echo "$(date '+%F %T') [mac] TIME LIMIT ${LIMIT}s: stopping the Mac step (map ${M:-?}), pid $S and its children" >> $LOG
    for p in $(tree $S | sort -rn); do
      cmd=$(ps -o command= -p $p 2>/dev/null); [ -n "$cmd" ] || continue
      case "$cmd" in *batch59_mac.sh*|*mac_cook_pak.sh*|*UnrealTournamentEditor*|*"ssh "*|*rsync*|*lockf*|*sleep*|*shasum*|*"cp "*) kill $p 2>/dev/null; echo "$(date '+%F %T') [mac] stopped pid $p: $(echo "$cmd" | cut -c1-100)" >> $LOG;; *) echo "$(date '+%F %T') [mac] left pid $p alone (unexpected command): $(echo "$cmd" | cut -c1-100)" >> $LOG;; esac
    done
    break
  fi
  sleep 5
done
[ -s "$OUT" ] && tail -n 4 "$OUT" | sed 's/^/[mac] /' >> $LOG
