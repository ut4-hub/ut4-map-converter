#!/bin/bash
. "${UT_PUBLISH_ENV:-$HOME/ut4-publish/hosts.env}" || { echo "no hosts.env (see tools/publish/hosts.env.example)"; exit 1; }
# writes the list of maps released on Linux (record "ready" = phase 3 passed, no hold) to the share; the Windows VM's poller cooks only these, in exactly this level.
# Level checksum: from the record, otherwise from the file next to the Linux pak. Released maps without one AND without a finished Windows cook are named in the log.
ssh -n -o BatchMode=yes -o ConnectTimeout=10 $UT_QUEUE_SSH 'cd /mnt/nvme/ut4/mapport/work-mapport && T=$(mktemp) && python3 - $T <<P
import json,glob,os,re,sys
out=[]; bad=[]
for f in sorted(glob.glob("ready/*.json")):
    try: j=json.load(open(f))
    except Exception: continue
    m=j.get("map") or os.path.basename(f)[:-5]
    if j.get("status")!="ready" or os.path.exists("batch59/claims/%s/hold"%m): continue
    l=(j.get("paks") or {}).get("linux") or {}; s=l.get("level_sha256") or ""
    if not re.fullmatch("[0-9a-f]{64}",s):
        try: s=open((l.get("path") or "")+".level_sha256").read().split()[0]
        except Exception: s=""
    if re.fullmatch("[0-9a-f]{64}",s): out.append(m+"\t"+s)
    elif not os.path.exists("/mnt/ut4-ddc/handoff/%s/win64/DONE"%m): bad.append(m)
open(sys.argv[1],"w").write("".join(x+"\n" for x in out))
if bad: print("released, but no level checksum and no Windows cook:"," ".join(bad))
P
n=$(wc -l < $T); D=/mnt/ut4-ddc/handoff-released.tsv
if [ "$n" -gt 0 ]; then cp $T $D.new && chmod 664 $D.new && mv $D.new $D && echo "released list for Windows: $n maps"; else echo "released list for Windows: empty, old list kept"; fi; rm -f $T'
