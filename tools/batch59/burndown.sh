#!/usr/bin/env bash
# burndown.sh: collects the publisher's state (this machine) and the queues of the build hosts, then runs burndown.py on host-a.
set -euo pipefail
_HD="$(cd "$(dirname "${BASH_SOURCE[0]:-$0}")" && pwd)"; for _p in "$_HD" "$_HD/.." "$_HD/../.." "$_HD/../../.."; do [ -f "$_p/hostenv.sh" ] && { . "$_p/hostenv.sh"; break; }; done; type hostenv_need >/dev/null 2>&1 || { echo "$0: hostenv.sh not found next to the scripts" >&2; exit 78; }
hostenv_need ID_BATCH ID_CHECK ID_ROOTLESS SSH_BATCH SSH_CHECK SSH_ROOTLESS DIR_ROOTLESS
HERE=$(cd "$(dirname "$0")" && pwd); T=$(mktemp -d); trap 'rm -rf "$T"' EXIT
slot() { ssh "$2" "cat '$3' 2>/dev/null || true" > "$T/${1/\//_}.queue"; ssh "$2" "grep -E '^[0-9TZ:-]+ (START|END) ' '$4' 2>/dev/null | tail -n 1 | grep ' START ' || true" > "$T/${1/\//_}.running"; }
N3=/mnt/nvme/ut4/mapport/work-mapport/takeover; N2=/mnt/nvme/ut4/mapport-w/work-mapport; NX=$DIR_ROOTLESS/work-mapport
slot $ID_BATCH/1 $SSH_BATCH $N3/rerun.queue $N3/rerunq.log; slot $ID_BATCH/2 $SSH_BATCH $N3/rerun2.queue $N3/rerunq2.log
slot $ID_CHECK/r $SSH_CHECK $N2/rerun.queue $N2/rerunq.log 
slot $ID_ROOTLESS/1 $SSH_ROOTLESS $NX/takeover/rerun1.queue $NX/takeover/rerunq1.log
ssh $SSH_ROOTLESS "tail -n 1 $NX/batch59/nxchain.out | grep ' START ' || true" >> "$T/${ID_ROOTLESS}_0.running"
python3 -I - "$T" "${PUBLISH_STATE:-$HOME/.ut4-publish-59.json}" > "$T/in.json" <<'P'
import sys, os, json
d = sys.argv[1]; q = {}
for f in os.listdir(d):
    n, k = os.path.splitext(f)
    if k in (".queue", ".running"): q.setdefault(n.replace("_", "/"), {})[k[1:]] = open(os.path.join(d, f)).read()
print(json.dumps({"state": json.load(open(sys.argv[2])), "queues": q}))
P
scp -q "$HERE/burndown.py" "$T/in.json" $SSH_BATCH:/tmp/
ssh $SSH_BATCH 'MAPPORT_DATA=/mnt/nvme/ut4/mapport python3 /tmp/burndown.py < /tmp/in.json; rm -f /tmp/in.json'
