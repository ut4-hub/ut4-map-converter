#!/usr/bin/env python3
"""leg_drift.py --work <work dir> --clone <converter clone of this host> [--bh user@ip --bd <batch host's mapport>] [--map <Map>]

Compares the installed legs with the head of origin/fidelity-v4 (2026-12-25: rebake.sh was 10 commits behind on three hosts, the
floor and objective checks and the collision-scene flush were in the repository and ran nowhere).  Called at the start of every
convert and rebake; it never stops a build.
  - <work>/<Map>_legs.txt: the git blob of every leg this build ran with (which maps lack a fix = one grep);
  - a DRIFT line in the batch host's batch59/host_alerts.tsv for legs that differ from the head, or are called but missing,
    without a line in tools/batch59/drift_ok.tsv (<file> TAB <reason>, at the head).  The same set is logged once in 6 hours.
The head comes from the batch host's clone (fetched there), so a host without repository access sees it too.

CLASSES (leg_classes.tsv at the head: LEVEL changes level/content/pak, CHECK decides a gate or guard, OTHER = the rest) and the INSTALLED STATE (<work>/install.log,
what install_legs.sh put there, file + checksum + commit):
  - LEVEL or CHECK whose checksum was never installed (not in the file's install history) = somebody changed it by hand, or an install ran half through: after 60 s
    (an install may be running right now) it is looked at again, and if it still stands the line is "LEG-DRIFT STOP ..." and the exit code is 3 (the callers end the build, TROUBLE).
  - LEVEL or CHECK that is an installed version but not the newest of the repository = no stop; "LEG-BEHIND <n>: <file> lacks <commit subject>" (also in <Map>_legbehind.txt for the build file).
  - OTHER: one INFO line with the number.  A leg without install history cannot be judged against the installed state: it is only compared with the head.
"""
import argparse, hashlib, os, re, socket, subprocess, sys, time
ap = argparse.ArgumentParser(); ap.add_argument("--work", required=True); ap.add_argument("--clone", required=True); ap.add_argument("--legs", help="where the scripts of this build are (a job's own copy); default --work")
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "auto"))
import autolib as A
ap.add_argument("--bh", default=A.local_env(("SSH_BATCH",))["SSH_BATCH"]); ap.add_argument("--bd", default="/mnt/nvme/ut4/mapport"); ap.add_argument("--map"); ap.add_argument("--print", action="store_true", dest="show"); ap.add_argument("--recheck-secs", type=float, default=60.0); ap.add_argument("--install-log"); ap.add_argument("--classes", help="leg_classes.tsv to use instead of the head's (tests)")
a = ap.parse_args(); local = os.path.isdir(a.bd + "/work-mapport/batch59/claims") and os.path.realpath(a.work) == os.path.realpath(a.bd + "/work-mapport")
CLONE_RUN = {"ready_record.py", "batch59_worker.sh", "batch59_worker_remote.sh", "batch59_remote_lib.sh", "build_from_mapsrc.sh", "mapsrc.py", "stage_handoff.sh", "publish_ready.sh"}
def bh(cmd, inp=None):
    c = ["bash", "-c", cmd] if local else ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=15", a.bh, cmd]
    return subprocess.run(c, input=inp, capture_output=True, text=True, timeout=90)
def blob(p):
    d = open(p, "rb").read(); return hashlib.sha1(b"blob %d\0" % len(d) + d).hexdigest()
g = "cd %s/ut4-map-converter && { timeout 30 git fetch -q origin || echo FETCHFAIL; git ls-tree -r origin/fidelity-v4; echo ==OK; git show origin/fidelity-v4:tools/batch59/drift_ok.tsv 2>/dev/null; echo ==CL; git show origin/fidelity-v4:tools/batch59/leg_classes.tsv 2>/dev/null; true; }" % a.bd
out = bh(g).stdout
if "==OK" not in out: print("LEG-DRIFT NA the head could not be read"); sys.exit(0)
tree, okt = out.split("==OK", 1); tip = {}
okt, clt = (okt.split("==CL", 1) + [""])[:2]
clt = open(a.classes).read() if a.classes else clt
classes = {l.split("\t")[0]: l.split("\t")[1].strip() for l in clt.splitlines() if "\t" in l and not l.startswith("#")}
for l in tree.splitlines():
    x = re.match(r"\d+ blob (\w+)\t(.+\.(?:py|sh))$", l)
    if x and (("/" not in x[2]) or x[2].startswith(("tools/batch59/", "gates/"))) and x[2].count("/") <= 2:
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
def sha16(p):
    return hashlib.sha256(open(p, "rb").read()).hexdigest()[:16]
def install_hist(path):
    h = {}
    for l in rd(path).splitlines():
        c = l.split("\t")
        if len(c) >= 4 and not l.startswith("#"): h.setdefault(os.path.basename(c[2]), []).append((c[3], c[1]))     # file -> [(sha16, commit)] oldest first
    return h
called_all = called | set(re.findall(r"(?<![A-Za-z0-9_.-])([A-Za-z0-9_]+\.(?:py|sh))\b", rd(legs + "/convert_map.sh") + rd(legs + "/rebake.sh")))
def klass(b): return classes.get(b) or ("LEVEL" if b in called_all else "OTHER")
def path_of(b, base):
    for sub in ("", "tools/batch59/"):
        if os.path.isfile("%s/%s%s" % (base, sub, b)): return "%s/%s%s" % (base, sub, b)
    return None
def copy_sha(b):
    p = path_of(b, a.clone) if b in CLONE_RUN else (legs + "/" + b if os.path.isfile(legs + "/" + b) else (legs + "/gates/" + b if os.path.isfile(legs + "/gates/" + b) else None))
    return sha16(p) if p else None
ilog = a.install_log or os.path.join(a.work, "install.log")
def unknown_to_install():
    """LEVEL/CHECK legs whose checksum is in no install of that file (history known, copy not in it)"""
    hist = install_hist(ilog); bad = []
    for b in sorted(live):
        if klass(b) in ("LEVEL", "CHECK") and hist.get(b) and b in tip:
            c = copy_sha(b)
            if c and c not in [x[0] for x in hist[b]]: bad.append(b)
    return bad
stop = unknown_to_install()
if stop and a.recheck_secs > 0:
    time.sleep(a.recheck_secs); stop = [b for b in unknown_to_install() if b in stop]          # an install that was running has finished by now
hist = install_hist(ilog); behind, other = [], 0
beh = [b for b in sorted(live) if b in tip and live[b] != tip[b][0] and b not in ok]
need = {}
for b in beh:
    if klass(b) == "OTHER": other += 1; continue
    inst = [x for x in hist.get(b, []) if x[0] == copy_sha(b)]
    need[b] = inst[-1][1] if inst else None
if need:
    cmd = "cd %s/ut4-map-converter && { %s; }" % (a.bd, "; ".join("echo \"##%s\"; %s" % (b, ("git log --format=%%s %s..origin/fidelity-v4 -- %s 2>/dev/null | head -3" % (c, tip[b][1])) if c else "echo '(not installed through install_legs: no commit known)'") for b, c in need.items()))
    o = bh(cmd).stdout; cur = None; sub = {}
    for l in o.splitlines():
        if l.startswith("##"): cur = l[2:]; sub[cur] = []
        elif cur: sub[cur].append(l.strip())
    for b in need: behind.append((b, klass(b), "; ".join(x for x in sub.get(b, []) if x) or "(commit subject not known)"))
if a.map: open("%s/%s_legbehind.txt" % (a.work, a.map), "w").write("".join("%s\t%s\t%s\n" % x for x in behind))
if a.map: open("%s/%s_legs.txt" % (a.work, a.map), "w").write("".join("%s\t%s\n" % (h, b) for b, h in sorted(live.items())))
line = ("LEG-DRIFT FAIL %d of %d legs differ: %s" % (len(drift), len(live), "; ".join(drift))) if drift else "LEG-DRIFT OK %d legs" % len(live)
parts = []
if behind: parts.append("LEG-BEHIND %d: %s" % (len(behind), "; ".join("%s lacks %s" % (b, s_) for b, _c, s_ in behind)))
if other: parts.append("LEG-INFO %d other legs (not level, not check) are behind the head" % other)
if stop: line = "LEG-DRIFT STOP %d LEVEL/CHECK legs are not an installed version (changed by hand, or an install ran half through): %s" % (len(stop), ", ".join(stop))
elif behind or other: line = "LEG-DRIFT BEHIND %d level/check, %d other legs differ from the head | %s" % (len(behind), other, " | ".join(parts))
print(line[:1500])
if drift and not a.show:
    sig = hashlib.sha1("\n".join(drift).encode()).hexdigest(); s = a.work + "/.leg_drift"; old = rd(s).split()
    if len(old) != 2 or old[0] != sig or time.time() - float(old[1]) > 21600:
        bh("cat >> %s/work-mapport/batch59/host_alerts.tsv" % a.bd, "%s\t%s\tDRIFT\t%s\n" % (time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), socket.gethostname(), ("; ".join(drift))[:1200]))
        open(s, "w").write("%s %f" % (sig, time.time()))
if stop and not a.show: sys.exit(3)
