#!/usr/bin/env python3
"""leg_drift.py --work <work dir> --clone <converter clone of this host> [--bh user@ip --bd <batch host's mapport>] [--map <Map>]

Compares the installed legs with the head of origin/fidelity-v4 (2026-12-25: rebake.sh was 10 commits behind on three hosts, the
floor and objective checks and the collision-scene flush were in the repository and ran nowhere).  Called at the start of every
convert and rebake; it never stops a build.
  - <work>/<Map>_legs.txt: the git blob of every leg this build ran with (which maps lack a fix = one grep);
  - a DRIFT line in the batch host's batch59/host_alerts.tsv for legs that differ from the head, or are called but missing,
    without a line in tools/batch59/drift_ok.tsv (<file> TAB <reason>, at the head).  The same set is logged once in 6 hours.
The head comes from the batch host's clone (fetched there), so a host without repository access sees it too.
"""
import argparse, hashlib, os, re, socket, subprocess, sys, time
ap = argparse.ArgumentParser(); ap.add_argument("--work", required=True); ap.add_argument("--clone", required=True); ap.add_argument("--legs", help="where the scripts of this build are (a job's own copy); default --work")
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "auto"))
import autolib as A
ap.add_argument("--bh", default=A.local_env(("SSH_BATCH",))["SSH_BATCH"]); ap.add_argument("--bd", default="/mnt/nvme/ut4/mapport"); ap.add_argument("--map"); ap.add_argument("--print", action="store_true", dest="show")
a = ap.parse_args(); local = os.path.isdir(a.bd + "/work-mapport/batch59/claims") and os.path.realpath(a.work) == os.path.realpath(a.bd + "/work-mapport")
CLONE_RUN = {"ready_record.py", "batch59_worker.sh", "batch59_worker_remote.sh", "batch59_remote_lib.sh", "build_from_mapsrc.sh", "mapsrc.py", "stage_handoff.sh", "publish_ready.sh"}
def bh(cmd, inp=None):
    c = ["bash", "-c", cmd] if local else ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=15", a.bh, cmd]
    return subprocess.run(c, input=inp, capture_output=True, text=True, timeout=90)
def blob(p):
    d = open(p, "rb").read(); return hashlib.sha1(b"blob %d\0" % len(d) + d).hexdigest()
g = "cd %s/ut4-map-converter && { timeout 30 git fetch -q origin || echo FETCHFAIL; git ls-tree -r origin/fidelity-v4; echo ==OK; git show origin/fidelity-v4:tools/batch59/drift_ok.tsv 2>/dev/null; echo ==RT; git show origin/fidelity-v4:runtime.sh 2>/dev/null | grep '^FOLDERS='; true; }" % a.bd
out = bh(g).stdout
if "==OK" not in out: print("LEG-DRIFT NA the head could not be read"); sys.exit(0)
tree, okt = out.split("==OK", 1); tip = {}
okt, _, rt = okt.partition("==RT"); folders = (re.search(r'FOLDERS="([^"]*)"', rt) or [0, ""])[1].split()      # a head with folders (runtime.sh): its scripts lie in <folder>/ and run from the flat folder
for l in tree.splitlines():
    x = re.match(r"\d+ blob (\w+)\t(.+\.(?:py|sh))$", l)
    if x and (("/" not in x[2]) or x[2].startswith(("tools/batch59/", "gates/")) or x[2].split("/")[0] in folders) and x[2].count("/") <= 2:
        b = os.path.basename(x[2])
        if b not in tip or "/" not in x[2]: tip[b] = (x[1], x[2])
ok = {l.split("\t")[0]: l.split("\t")[1] for l in okt.splitlines() if "\t" in l and not l.startswith("#")}
legs = a.legs or a.work
live, drift = {}, []
def rd(p):
    try: return open(p, errors="replace").read()
    except OSError: return ""
for f in sorted(os.listdir(legs)) + ["gates/" + f for f in (sorted(os.listdir(legs + "/gates")) if os.path.isdir(legs + "/gates") else [])]:
    b = os.path.basename(f)
    if b in tip and b not in CLONE_RUN and os.path.isfile(legs + "/" + f): live[b] = blob(legs + "/" + f)
for b in CLONE_RUN:
    for sub in ("", "tools/batch59/"):
        if os.path.isfile("%s/%s%s" % (a.clone, sub, b)): live[b] = blob("%s/%s%s" % (a.clone, sub, b)); break
for b, h in sorted(live.items()):
    if h != tip[b][0] and b not in ok: drift.append("%s live=%s head=%s" % (b, h[:8], tip[b][0][:8]))
called = set(re.findall(r"\$(?:W|SC|\{W\}|MAPPORT_WORK)/([A-Za-z0-9_]+\.(?:py|sh))", rd(legs + "/convert_map.sh") + rd(legs + "/rebake.sh")))
for b in sorted(called - set(live)):
    if not os.path.exists(legs + "/" + b) and b not in ok: drift.append("%s MISSING%s" % (b, "" if b in tip else " (not in the repository)"))
if a.map: open("%s/%s_legs.txt" % (a.work, a.map), "w").write("".join("%s\t%s\n" % (h, b) for b, h in sorted(live.items())))
line = ("LEG-DRIFT FAIL %d of %d legs differ: %s" % (len(drift), len(live), "; ".join(drift))) if drift else "LEG-DRIFT OK %d legs" % len(live); print(line[:1500])
if drift and not a.show:
    sig = hashlib.sha1("\n".join(drift).encode()).hexdigest(); s = a.work + "/.leg_drift"; old = rd(s).split()
    if len(old) != 2 or old[0] != sig or time.time() - float(old[1]) > 21600:
        bh("cat >> %s/work-mapport/batch59/host_alerts.tsv" % a.bd, "%s\t%s\tDRIFT\t%s\n" % (time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), socket.gethostname(), ("; ".join(drift))[:1200]))
        open(s, "w").write("%s %f" % (sig, time.time()))
