#!/usr/bin/env python3
"""handoff_files_check.py <Map> <editor RecoveredMaps dir> <handoff root>          (the check, before a repair)
   handoff_files_check.py snapshot <Map> <editor RecoveredMaps dir> <handoff root> <backup dir>   (at the start of a run)
   handoff_files_check.py restore  <Map> <editor RecoveredMaps dir> <handoff root> <backup dir>   (after a FAILED run)

Before a repair: every file of the map's own meshes and materials in the tree the EDITOR loads (<editor RecoveredMaps dir>) must be the hand-off's file.
Compared (sha256): everything under <handoff root>/<Map>/Content/RecoveredMaps except CollFix/ (per-host output of the collision-fix step), the level
<Map>.umap and <Map>_BuiltData (a repair rewrites both).  A file that differs or is missing prints its name; nothing is copied.
Two kinds of file (decided from the hand-off folders of ALL maps, never from a name): a file only this map's hand-off holds is the map's OWN (exclusive); a file
that another map's hand-off holds as well (M_RecoveredPBR and the other master materials, shared MatFix files) is SHARED.  An exclusive file that differs or is
missing = FAIL.  A shared one is only a NOTE in the OK line (the host's version of a shared master goes into this map's cook; the other maps' hand-offs carry their own).
Prints one line  HANDOFF-FILES OK|FAIL|SKIP ...  and exits 0 (OK, SKIP) or 1 (FAIL).  SKIP = no hand-off folder for the map (a map never handed off).
FR-LavaGiant 2026-12-26: a staging copy held an older BSP_5_N than the hand-off; the editor tree was right, but nothing said so.

snapshot / restore: a run that FAILS must not leave the map's own files changed (FR-LavaGiant 2026-12-26 10:34Z: a nav repair rewrote the mesh MatFix/sleeping_dragon_N, the run ended
rc 28, the next repair died at this check).  snapshot copies every EXCLUSIVE own file of the hand-off that exists in the tree into <backup dir>/own/files/ with a manifest
(rel, sha256, size, kind); prints one SHARED-MASTERS line with the sha of each shared file in the tree.  restore puts back EXACTLY the exclusive files whose content changed since the
snapshot (a copy next to the file, checked, then renamed over it: atomic; the file time comes back too), one line per file; a file whose content is not the one this run left
(somebody wrote it meanwhile) is skipped and said so.  Shared files are never put back: another map's run may have written them on purpose; a changed one is a NOTE line with both shas."""
import hashlib, os, shutil, sys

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


def own_files(m, ho_root):
    """[(rel, hand-off path)] of the map's own files in its hand-off folder; None when there is no hand-off folder"""
    base = os.path.join(ho_root, m, "Content", "RecoveredMaps")
    if not os.path.isdir(base): return None
    out = []
    for dp, _d, fs in os.walk(base):
        for f in sorted(fs):
            p = os.path.join(dp, f); rel = os.path.relpath(p, base).replace(os.sep, "/")
            if own(rel, m): out.append((rel, p))
    return sorted(out)


def shared_set(m, ho_root, rels):
    """the rels that another map's hand-off folder holds as well (from the folders, not from names)"""
    others = []
    try: names = sorted(os.listdir(ho_root))
    except OSError: names = []
    for d in names:
        if d == m or d.startswith("."): continue
        b = os.path.join(ho_root, d, "Content", "RecoveredMaps")
        if os.path.isdir(b): others.append(b)
    return set(r for r in rels if any(os.path.isfile(os.path.join(b, r)) for b in others))


def check(m, tree, ho_root):
    files = own_files(m, ho_root)
    if files is None: return "SKIP", "no hand-off folder for %s" % m, []
    shared = shared_set(m, ho_root, [r for r, _ in files])
    n, bad, notes = 0, [], []
    for rel, p in files:
        n += 1; q = os.path.join(tree, rel)
        if not os.path.isfile(q): why = "missing in the editor tree"
        elif os.path.getsize(q) != os.path.getsize(p) or sha(q) != sha(p): why = "differs from the hand-off"
        else: continue
        (notes if rel in shared else bad).append((rel, why))
    tail = "" if not notes else "; NOTE %d shared file%s (another map's hand-off holds them too) not the hand-off's: %s" % (
        len(notes), "" if len(notes) == 1 else "s", ", ".join("%s (%s)" % b for b in notes[:8]) + (" ..." if len(notes) > 8 else ""))
    if bad: return "FAIL", "%d of %d own files are not the hand-off's: %s%s" % (len(bad), n, ", ".join("%s (%s)" % b for b in bad[:12]) + (" ..." if len(bad) > 12 else ""), tail), bad
    return "OK", "%d own files identical to the hand-off (CollFix, level and BuiltData not compared)%s" % (n - len(notes), tail), []


def snapshot(m, tree, ho_root, bk):
    files = own_files(m, ho_root)
    if files is None:
        print("OWN-FILES snapshot: no hand-off folder for %s, no own files to back up" % m); return 0
    shared = shared_set(m, ho_root, [r for r, _ in files])
    d = os.path.join(bk, "own"); fd = os.path.join(d, "files"); os.makedirs(fd, exist_ok=True)
    rows, nex, nsh, masters = [], 0, 0, []
    for rel, _p in files:
        q = os.path.join(tree, rel)
        if not os.path.isfile(q): continue
        s = sha(q); kind = "shared" if rel in shared else "exclusive"
        if kind == "exclusive":
            dst = os.path.join(fd, rel); os.makedirs(os.path.dirname(dst), exist_ok=True)
            shutil.copy2(q, dst); os.chmod(dst, os.stat(dst).st_mode | 0o200)
            if sha(dst) != s: print("OWN-FILES snapshot FAILED: the copy of %s is not the file" % rel); return 1
            nex += 1
        else:
            nsh += 1; masters.append("%s=%s" % (rel, s[:12]))
        rows.append((rel, s, os.path.getsize(q), kind))
    with open(os.path.join(d, "manifest.tsv"), "w") as f:
        for r in rows: f.write("%s\t%s\t%d\t%s\n" % r)
    print("OWN-FILES snapshot: %d exclusive own files backed up in %s, %d shared files noted" % (nex, d, nsh))
    if masters: print("SHARED-MASTERS (the host's version, goes into this map's cook): " + " ".join(masters))
    return 0


def put_back(dest, backup, want_sha, cur_sha):
    """the exclusive file <dest> goes back to <backup>'s content, atomically.  cur_sha = what the run left (hashed before); the file is hashed again right before the rename:
    a different content now = somebody else wrote it meanwhile, nothing is touched.  Returns "restored" or the reason it was not."""
    tmp = "%s.restore.%d" % (dest, os.getpid())
    try:
        shutil.copy2(backup, tmp); os.chmod(tmp, os.stat(tmp).st_mode | 0o200)
        if sha(tmp) != want_sha: return "the copy is not the backup"
        now = sha(dest) if os.path.isfile(dest) else None
        if now != cur_sha: return "changed meanwhile (not the state this run left)"
        os.replace(tmp, dest); tmp = None
        return "restored"
    finally:
        if tmp and os.path.exists(tmp):
            try: os.remove(tmp)
            except OSError: pass


def restore(m, tree, ho_root, bk):
    mf = os.path.join(bk, "own", "manifest.tsv")
    if not os.path.isfile(mf):
        print("OWN-FILES restore: no snapshot in %s, nothing put back" % bk); return 0
    back = same = skipped = shared_changed = 0
    for line in open(mf):
        f = line.rstrip("\n").split("\t")
        if len(f) != 4: continue
        rel, want, _size, kind = f; dest = os.path.join(tree, rel)
        cur = sha(dest) if os.path.isfile(dest) else None
        if cur == want: same += 1; continue
        if kind != "exclusive":
            shared_changed += 1
            print("OWN-NOTE shared file %s was changed by this run (%s -> %s) and is NOT put back: other maps use it" % (rel, want[:12], (cur or "missing")[:12])); continue
        r = put_back(dest, os.path.join(bk, "own", "files", rel), want, cur)
        if r == "restored": back += 1; print("OWN-RESTORED %s (%s -> %s)" % (rel, (cur or "missing")[:12], want[:12]))
        else: skipped += 1; print("OWN-SKIPPED %s: %s" % (rel, r))
    print("OWN-FILES restore: %d put back, %d unchanged, %d shared changed (kept), %d skipped" % (back, same, shared_changed, skipped))
    return 1 if skipped else 0


if __name__ == "__main__":
    a = sys.argv[1:]
    if a and a[0] in ("snapshot", "restore") and len(a) == 5:
        sys.exit((snapshot if a[0] == "snapshot" else restore)(*a[1:]))
    if len(a) != 3: print("usage: handoff_files_check.py <Map> <editor RecoveredMaps dir> <handoff root>  |  snapshot|restore <Map> <dir> <root> <backup dir>"); sys.exit(2)
    v, msg, _ = check(*a)
    print("HANDOFF-FILES %s %s" % (v, msg)); sys.exit(1 if v == "FAIL" else 0)
