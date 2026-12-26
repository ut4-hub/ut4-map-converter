#!/usr/bin/env python3
"""cc_cross.py MAP=PAK=HANDOFF ...  - READ-ONLY, needs no reference cook: the same mesh asset (same hand-off .uasset bytes) must cook to the same collision in every pak.
Per mesh package: groups of paks by the fingerprint of the cooked triangle mesh (vertices+indices).  More than one group for one asset = the cook is not stable (e.g. a stale or mixed derived-data cache).
Unreadable packages are listed apart and never join a group."""
import sys, os, hashlib, collections
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import cc_compare as C, cooked_coll as cc
def main(args):
    G = collections.defaultdict(lambda: collections.defaultdict(list)); bad = []
    for a in args:
        m, pak, ho = a.split("=", 2); S = C.Src(pak)
        for k in sorted(S.files):
            if "/collfix/" not in k and "_bsp_" not in k: continue
            src = os.path.join(ho, "Content", k.replace("recoverymaps", "RecoveredMaps"))
            hp = None
            for r, _, fs in os.walk(os.path.join(ho, "Content", "RecoveredMaps")):
                for f in fs:
                    if f.endswith(".uasset") and C.Src.key(os.path.relpath(os.path.join(r, f), ho).replace(os.sep, "/")) == k: hp = os.path.join(r, f)
            if not hp: continue
            asset = hashlib.sha256(open(hp, "rb").read()).hexdigest()[:12]
            s = S.summary(k)
            if s["status"] == "unreadable": bad.append((m, k, s.get("why"))); continue
            fp = "empty" if s["status"] == "empty" else hashlib.sha256(b"".join(repr((x["v"], x["ix"])).encode() for x in s["meshes"])).hexdigest()[:12]
            nv = sum(x["n"] for x in s["meshes"]); nt = sum(x["t"] for x in s["meshes"])
            G[(k, asset)][(fp, nv, nt)].append(m)
    n = 0
    for (k, asset), fps in sorted(G.items()):
        tot = sum(len(v) for v in fps.values())
        if len(fps) > 1:
            n += 1; print("UNSTABLE %s (asset %s, %d paks)" % (k, asset, tot))
            for (fp, nv, nt), ms in sorted(fps.items(), key=lambda x: -len(x[1])): print("    %s verts %d tris %d: %s" % (fp, nv, nt, " ".join(ms)))
    print("groups with 2+ paks: %d; same package name under 2+ asset versions: %d" % (sum(1 for f in G.values() if sum(len(v) for v in f.values())>1), len(set(k for k,_ in G) ) and sum(1 for k in set(k for k,_ in G) if len([1 for kk,_ in G if kk==k])>1)))
    print("SUMMARY: %d mesh assets seen in >0 paks, %d unstable, %d unreadable" % (len(G), n, len(bad)))
    for b in bad: print("UNREADABLE", *b)
main(sys.argv[1:])
