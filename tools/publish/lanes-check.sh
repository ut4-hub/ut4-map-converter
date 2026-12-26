#!/usr/bin/env bash
. "${UT_PUBLISH_ENV:-$HOME/ut4-publish/hosts.env}" || { echo "no hosts.env (see tools/publish/hosts.env.example)"; exit 1; }
# Called at the start of every publish pass: restart a host's map lanes when their heartbeat is older than 20 minutes
# (host rebooted or the watch died). The start commands do nothing when everything runs.
S="ssh -n -o BatchMode=yes -o ConnectTimeout=10"
chk() { # name, ssh target, command printing the heartbeat epoch, start script
  local e now age
  now=$(date +%s)
  e=$($S "$2" "$3" 2>/dev/null | tr -dc 0-9)
  if [ -z "$e" ]; then
    $S "$2" true 2>/dev/null || { echo "[lanes] ALERT $1: not reachable"; return; }
    e=0
  fi
  age=$(( (now - e) / 60 ))
  if [ "$age" -le 20 ]; then echo "[lanes] $1 ok (${age} min)"; return; fi
  if $S "$2" "bash $4" >/dev/null 2>&1; then echo "[lanes] ALERT $1: no heartbeat, started again"; else echo "[lanes] ALERT $1: no heartbeat, start FAILED"; fi
}
N3=/mnt/nvme/ut4/mapport/work-mapport; N2=/mnt/nvme/ut4/mapport-w/work-mapport; NX=${UT_BUILD2_WORK:?}
chk queue  $UT_QUEUE_SSH "sed -n 's/.*(epoch \([0-9]*\)).*/\1/p' $N3/batch59/auto/STATUS.md | head -1" $N3/auto/start_auto.sh &
chk handoff  $UT_HANDOFF_SSH "cat $N2/batch59/auto-lanes/watch.beat" $N2/auto/start_auto.sh &
chk build2 "$UT_BUILD2_SSH"            "cat $NX/batch59/auto-lanes/watch.beat" $NX/auto/start_auto.sh &
wait
