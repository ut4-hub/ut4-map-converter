#!/usr/bin/env python3
"""utcc_pairs.py <data dir> --manifest manifest.tsv --paks <paks dir> [--apply] [--defer redump_maps.txt] [--commit SHA]
                 [--catalog maps.json] [--dumper-dll DLL] [--mem 4g] [--mem-big 12g] [--stage DIR]

Names that cannot stay as they are become <Map>__utcc<id> (the suffix keeps directory names, repo paths and bundle tags
unique; both members of a pair carry it):
  * a pak name used by two UTCC entries with DIFFERENT content (only the first was extracted);
  * an unclean pak file name ("CTF-Utulek-WindowsNoEditor (1)").
Per member: an existing extraction of that content is RENAMED (no re-dump; when the old name is in --defer and its
re-dump is not finished yet the pair is left for a later run), a missing one is dumped (one dumper at a time, only
when the host has the memory free; never into swap) with MAPPORT_EXTRACT_AS.  Then mapsrc_batch.py exports + verifies
the new name and the old export + record are removed once the new one is LOSSLESS.  A renamed dir that is named in
--defer leaves a stub extract/<old>/ holding REDUMP_V2 so a running utcc_redump.sh does not dump the old name again.
Without --apply: the plan only.  Idempotent.  Run utcc_status.sh records afterwards.
"""
import os, sys, json, glob, argparse, subprocess, collections, shutil
HERE = os.path.dirname(os.path.abspath(__file__)); REPO = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, REPO); sys.path.insert(0, HERE)
import utcc_lib
ap = argparse.ArgumentParser()
ap.add_argument("data"); ap.add_argument("--manifest", required=True); ap.add_argument("--paks", required=True); ap.add_argument("--apply", action="store_true")
ap.add_argument("--defer"); ap.add_argument("--commit", default=""); ap.add_argument("--catalog"); ap.add_argument("--dumper-dll")
ap.add_argument("--mem", default="4g"); ap.add_argument("--mem-big", default="12g"); ap.add_argument("--stage"); ap.add_argument("--only")
a = ap.parse_args()
D = os.path.abspath(a.data); X = os.path.join(D, "extract"); O = os.path.join(D, "mapsrc-out")
S = os.path.abspath(a.stage or os.path.join(D, "utcc-stage"))
def mapname(f):
    for s in ("-WindowsNoEditor.pak", ".pak"):
        if f.endswith(s): return f[:-len(s)]
    return f
def rd(p):
    try: return open(p).read().strip()
    except OSError: return ""
def avail_gb(): return int([l for l in open("/proc/meminfo") if l.startswith("MemAvailable")][0].split()[1]) // 1048576
L = [l.rstrip("\n").split("\t") for l in open(a.manifest, encoding="utf-8", errors="replace") if l.strip()]
by_id = {r.get("utcc_id"): r for r in (dict(zip([c.strip().lower() for c in L[0]], r)) for r in L[1:])}
defer = set(l.strip() for l in open(a.defer) if l.strip()) if a.defer and os.path.exists(a.defer) else set()
pak_of = collections.defaultdict(list)
for p in sorted(glob.glob(os.path.join(a.paks, "*", "*.pak"))):
    i = os.path.basename(os.path.dirname(p))
    if (by_id.get(i) or {}).get("status", "ok") == "ok": pak_of[mapname(os.path.basename(p))].append((i, p))
def lossless(name):
    try: return json.load(open(os.path.join(O, name, "mapsrc", "provenance.json")))["audit"]["roundtrip_lossless"] is True
    except Exception: return False
plan = []
for name, ids in sorted(pak_of.items()):
    if a.only and name not in a.only.split(","): continue
    groups = collections.OrderedDict()                   # content (md5) -> ids, lowest id first
    for i, p in sorted(ids, key=lambda t: int(t[0]) if t[0].isdigit() else 0):
        groups.setdefault((by_id.get(i) or {}).get("md5_actual", "").lower() or i, []).append((i, p))
    if len(groups) < 2 and utcc_lib.CLEAN.match(name): continue
    if not os.path.exists(os.path.join(X, name, "DONE")) and not os.path.exists(os.path.join(X, name, "RENAMED")) and len(groups) < 2 \
       and not any(utcc_lib.pub_name(name, i) in os.listdir(X) for i, _ in ids):
        continue                                        # an unclean name whose pak never gave a map (DM-Goop!)
    if not utcc_lib.CLEAN.match(name) and not os.path.isdir(os.path.join(X, name)) and not any(utcc_lib.pub_name(name, i) in os.listdir(X) for i, _ in ids):
        continue                                        # an unclean name that was never a map (no extraction at all)
    for md5, g in groups.items():
        plan.append((name, utcc_lib.pub_name(name, g[0][0]), g[0][0], g[0][1], md5))
rc = 0
for old, new, uid, pak, md5 in plan:
    xo, xn = os.path.join(X, old), os.path.join(X, new)
    have_new = os.path.exists(os.path.join(xn, "DONE")); old_is = os.path.exists(os.path.join(xo, "DONE")) and rd(os.path.join(xo, "pak.md5")).lower() == md5
    if have_new and lossless(new): act = "done"
    elif have_new: act = "export"
    elif old_is and old in defer and not os.path.exists(os.path.join(xo, "REDUMP_V2")): act = "wait (the old name's re-dump is not finished)"
    elif old_is: act = "rename+export"
    elif os.path.exists(os.path.join(xo, "DONE")) or not os.path.isdir(xo) or os.path.exists(os.path.join(xo, "RENAMED")): act = "dump+export"
    else: act = "wait (extract/%s exists without DONE)" % old
    print("%-34s -> %-40s utcc %-5s %s" % (old, new, uid, act), flush=True)
    if not a.apply or act == "done" or act.startswith("wait"):
        continue
    if act == "rename+export":
        os.rename(xo, xn)
        if old in defer:
            os.makedirs(xo); open(os.path.join(xo, "REDUMP_V2"), "w").write("renamed to %s\n" % new); open(os.path.join(xo, "RENAMED"), "w").write(new + "\n")
    elif act == "dump+export":
        ok = False
        for cap in (a.mem, a.mem_big):
            need = int(cap.rstrip("g")) + 3
            if avail_gb() < need:
                print("  not dumped at %s: %d GB available, %d needed (run again later)" % (cap, avail_gb(), need)); continue
            env = dict(os.environ, MAPPORT_EXTRACT_AS=new, MAPPORT_EXTRACT=X, MAPPORT_DUMPER_MEM=cap)
            if a.dumper_dll: env["MAPPORT_DUMPER_DLL"] = a.dumper_dll
            shutil.rmtree(xn, ignore_errors=True)
            r = subprocess.run(["nice", "-n", "10", "bash", os.path.join(REPO, "extract_batch.sh"), "-j", "1", pak], env=env, capture_output=True, text=True, cwd=D)
            print("  dump at %s: %s" % (cap, ([l for l in r.stdout.splitlines() if l.startswith(("OK", "FAIL"))] or [r.stdout.strip()[-150:]])[0][:150]))
            log = rd(os.path.join(xn, "extract.log"))
            ok = os.path.exists(os.path.join(xn, "DONE")) and "Out of memory" not in log
            if ok:
                open(os.path.join(xn, "REDUMP_V2"), "w").write("first dump already with the newer dumper\n") if a.dumper_dll else None
                break
        if not ok:
            rc = 1; print("  FAIL %s: not dumped" % new); continue
    cmd = [sys.executable, os.path.join(REPO, "mapsrc_batch.py"), X, O, "--only", new, "--commit", a.commit]
    if a.catalog: cmd += ["--catalog", a.catalog]
    cmd += ["--manifest", a.manifest]
    r = subprocess.run(["nice", "-n", "10"] + cmd, capture_output=True, text=True, cwd=D)
    if lossless(new):
        print("  exported %s LOSSLESS" % new)
        if os.path.isdir(os.path.join(O, old)) and not os.path.exists(os.path.join(xo, "DONE")):
            try: os.remove(os.path.join(S, "ready", old + ".json"))
            except OSError: pass
            shutil.rmtree(os.path.join(O, old)); print("  removed the old export mapsrc-out/%s and its record" % old)
    else:
        rc = 1; print("  FAIL %s: export not LOSSLESS: %s" % (new, (r.stdout + r.stderr).strip()[-200:]))
sys.exit(rc)
