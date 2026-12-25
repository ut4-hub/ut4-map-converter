#!/usr/bin/env bash
# burndown.sh: collects the publisher's state (this machine) and the queues of the build hosts, then runs burndown.py on node3.
set -euo pipefail
HERE=$(cd "$(dirname "$0")" && pwd); T=$(mktemp -d); trap 'rm -rf "$T"' EXIT
slot() { ssh "$2" "cat '$3' 2>/dev/null || true" > "$T/${1/\//_}.queue"; ssh "$2" "grep -E '^[0-9TZ:-]+ (START|END) ' '$4' 2>/dev/null | tail -n 1 | grep ' START ' || true" > "$T/${1/\//_}.running"; }
N3=/mnt/nvme/ut4/mapport/work-mapport/takeover; N2=/mnt/nvme/ut4/mapport-w/work-mapport; NX=/mnt/vms/ut4-edworker/work-mapport
slot node3/1 pick@192.168.69.3 $N3/rerun.queue $N3/rerunq.log; slot node3/2 pick@192.168.69.3 $N3/rerun2.queue $N3/rerunq2.log
slot node2/r pick@192.168.69.2 $N2/rerun.queue $N2/rerunq.log 
slot nixtop/1 nixtop $NX/takeover/rerun1.queue $NX/takeover/rerunq1.log
ssh nixtop "tail -n 1 $NX/batch59/nxchain.out | grep ' START ' || true" >> "$T/nixtop_0.running"
python3 -I - "$T" "${PUBLISH_STATE:-$HOME/.ut4-publish-59.json}" > "$T/in.json" <<'P'
import sys, os, json
d = sys.argv[1]; q = {}
for f in os.listdir(d):
    n, k = os.path.splitext(f)
    if k in (".queue", ".running"): q.setdefault(n.replace("_", "/"), {})[k[1:]] = open(os.path.join(d, f)).read()
print(json.dumps({"state": json.load(open(sys.argv[2])), "queues": q}))
P
scp -q "$HERE/burndown.py" "$T/in.json" pick@192.168.69.3:/tmp/
ssh pick@192.168.69.3 'MAPPORT_DATA=/mnt/nvme/ut4/mapport python3 /tmp/burndown.py < /tmp/in.json; rm -f /tmp/in.json'
