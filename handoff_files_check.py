#!/usr/bin/env python3
"""handoff_files_check.py <Map> <editor RecoveredMaps dir> <handoff root>

Before a repair: every file of the map's own meshes and materials in the tree the EDITOR loads (<editor RecoveredMaps dir>) must be the hand-off's file.
Compared (sha256): everything under <handoff root>/<Map>/Content/RecoveredMaps except CollFix/ (per-host output of the collision-fix step), the level
<Map>.umap and <Map>_BuiltData (a repair rewrites both).  A file that differs or is missing prints its name; nothing is copied.
Prints one line  HANDOFF-FILES OK|FAIL|SKIP ...  and exits 0 (OK, SKIP) or 1 (FAIL).  SKIP = no hand-off folder for the map (a map never handed off).
FR-LavaGiant 2026-12-26: a staging copy held an older BSP_5_N than the hand-off; the editor tree was right, but nothing said so."""
import hashlib, os, sys

SKIP_DIRS = ("CollFix",)
EXT = (".uasset", ".uexp", ".ubulk", ".uptnl", ".umap")

def sha(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""): h.update(b)
    return h.hexdigest()

def own(rel, m):
    parts = rel.split("/")
    if parts[0] in SKIP_DIRS: return False
    if rel in (m + ".umap", m + "_BuiltData.uasset", m + "_BuiltData.uexp"): return False
    return rel.endswith(EXT)

def check(m, tree, ho_root):
    base = os.path.join(ho_root, m, "Content", "RecoveredMaps")
    if not os.path.isdir(base): return "SKIP", "no hand-off folder for %s" % m, []
    n, bad = 0, []
    for dp, _d, fs in os.walk(base):
        for f in sorted(fs):
            p = os.path.join(dp, f); rel = os.path.relpath(p, base).replace(os.sep, "/")
            if not own(rel, m): continue
            n += 1; q = os.path.join(tree, rel)
            if not os.path.isfile(q): bad.append((rel, "missing in the editor tree"))
            elif os.path.getsize(q) != os.path.getsize(p) or sha(q) != sha(p): bad.append((rel, "differs from the hand-off"))
    if bad: return "FAIL", "%d of %d own files are not the hand-off's: %s" % (len(bad), n, ", ".join("%s (%s)" % b for b in bad[:12]) + (" ..." if len(bad) > 12 else "")), bad
    return "OK", "%d own files identical to the hand-off (CollFix, level and BuiltData not compared)" % n, []

if __name__ == "__main__":
    if len(sys.argv) != 4: print("usage: handoff_files_check.py <Map> <editor RecoveredMaps dir> <handoff root>"); sys.exit(2)
    v, msg, _ = check(*sys.argv[1:4])
    print("HANDOFF-FILES %s %s" % (v, msg)); sys.exit(1 if v == "FAIL" else 0)
