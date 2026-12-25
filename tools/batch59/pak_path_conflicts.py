#!/usr/bin/env python3
"""pak_path_conflicts.py - package paths that several map paks ship with DIFFERENT content.

With several map paks mounted the client resolves a package path from ONE of them, for every map.  A path that two
map paks carry with different bytes (a stock mesh one map's build edited, a shared CollFix / MatFix copy rewritten
between two builds) therefore shows one map the other map's version.  This lists those paths per platform.
Pure Python, no editor, reads only.

Inputs (any mix; every source yields rows  platform, pak, file path, content hash):
  --recovered DIR [--platform Linux]   every DIR/<Map>/cooked/<Plat>/ tree (the kept cooked closure the pak step
                                       packs; files are hashed with sha256).  With --work DIR the pak's own response
                                       file <work>/<Map>-rebake-<Plat>.rsp limits the tree to what the pak holds;
                                       without it (or without the file) --base-list FILE drops what the client's
                                       base pak ships (the pak step's rule), else the whole kept closure counts.
  --pak-lists DIR                      DIR/<Plat>/<pak name>.txt = saved output of `UnrealPak <pak> -List`
                                       (hash = the sha1 UnrealPak prints per entry; comparable between paks made by
                                       the same UnrealPak with the same compression).  For published paks.
  --rows FILE                          TSV: platform, pak, path, hash (any other tool's listing).
  --maps A,B,C                         only these maps / paks.
Output:
  --out FILE.tsv   platform, package, paks, distinct, kind, groups ("<hash12>: MapA,MapB | <hash12>: MapC")
  stdout           summary per platform: paths in conflict, maps involved, worst maps, by kind.
A package = its files together (.uasset/.umap + .uexp + .ubulk ...): it conflicts when any of them differs.
Paths under RecoveredMaps/ that only one pak carries never show up (unique by construction); the shared
RecoveredMaps/CollFix and MatFix copies do, as kind "shared-copy"; everything else is kind "stock".
Exit code: 0 no conflict, 1 conflicts, 2 usage / no input.
"""
import argparse, hashlib, os, re, sys, collections

def sha256_file(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()

def norm(path):
    """pak-relative file path -> ('UnrealTournament/Content/X/Y', '.uasset')"""
    path = re.sub(r"^(\.\./)+", "", path.replace("\\", "/")).lstrip("/")
    base, ext = os.path.splitext(path)
    return base, ext.lower()

def rows_from_recovered(root, plat, work, base_list, only):
    base = None
    if base_list:
        base = {l.strip() for l in open(base_list, encoding="utf-8", errors="replace") if l.strip()}
    for m in sorted(os.listdir(root)):
        d = os.path.join(root, m, "cooked", plat)
        if (only and m not in only) or not os.path.isdir(d):
            continue
        files = None; how = "kept closure"
        rsp = os.path.join(work, "%s-rebake-%s.rsp" % (m, plat)) if work else None
        if rsp and os.path.isfile(rsp):
            files = []
            for line in open(rsp, encoding="utf-8", errors="replace"):
                mm = re.match(r'"([^"]+)" "([^"]+)"', line)
                if not mm: continue
                rel = re.sub(r"^(\.\./)+", "", mm.group(2))
                src = os.path.join(d, rel)                 # the kept tree is the pak source
                if os.path.isfile(src): files.append((rel, src))
            how = "pak response file"
        if files is None:
            files = []
            for dp, _, fns in os.walk(d):
                for fn in fns:
                    src = os.path.join(dp, fn); rel = os.path.relpath(src, d).replace(os.sep, "/")
                    if base is not None and rel in base: continue
                    files.append((rel, src))
            if base is not None: how = "kept closure minus base list"
        sys.stderr.write("%s %s: %d files (%s)\n" % (plat, m, len(files), how))
        for rel, src in files:
            yield plat, m, rel, sha256_file(src)

def rows_from_pak_lists(root, only):
    for plat in sorted(os.listdir(root)):
        pd = os.path.join(root, plat)
        if not os.path.isdir(pd): continue
        for fn in sorted(os.listdir(pd)):
            if not fn.endswith(".txt"): continue
            pak = re.sub(r"(-Recovered)?-[A-Za-z0-9]+NoEditor(\.pak)?$", "", fn[:-4])
            if only and pak not in only: continue
            mount = ""; n = 0
            for line in open(os.path.join(pd, fn), encoding="utf-8", errors="replace"):
                mm = re.search(r'mount point "?([^"\s]+)"?', line, re.I)
                if mm: mount = mm.group(1)
                mm = re.search(r'"([^"]+)" offset: *\d+, *size: *\d+ bytes, *sha1: *([0-9A-Fa-f]+)', line)
                if not mm: continue
                n += 1
                yield plat, pak, re.sub(r"^(\.\./)+", "", mount + mm.group(1)).lstrip("/"), mm.group(2).lower()
            sys.stderr.write("%s %s: %d entries (UnrealPak -List)\n" % (plat, pak, n))

def rows_from_tsv(f, only):
    for line in open(f, encoding="utf-8", errors="replace"):
        p = line.rstrip("\n").split("\t")
        if len(p) >= 4 and p[0] != "platform" and (not only or p[1] in only):
            yield p[0], p[1], p[2], p[3]

def kind_of(pkg):
    if "/Content/RecoveredMaps/" in pkg:
        return "shared-copy"
    return "stock"

def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--recovered"); ap.add_argument("--platform", default="Linux"); ap.add_argument("--work")
    ap.add_argument("--base-list"); ap.add_argument("--pak-lists"); ap.add_argument("--rows", action="append", default=[])
    ap.add_argument("--maps"); ap.add_argument("--out"); ap.add_argument("--dump-rows", help="write the hashed rows (reuse with --rows)")
    ap.add_argument("--top", type=int, default=15)
    a = ap.parse_args()
    only = set(a.maps.split(",")) if a.maps else None
    rows = []
    if a.recovered:
        for plat in a.platform.split(","):
            rows += list(rows_from_recovered(a.recovered, plat, a.work, a.base_list, only))
    if a.pak_lists: rows += list(rows_from_pak_lists(a.pak_lists, only))
    for f in a.rows: rows += list(rows_from_tsv(f, only))
    if not rows:
        sys.stderr.write("no input rows\n"); return 2
    if a.dump_rows:
        with open(a.dump_rows, "w") as f:
            f.write("platform\tpak\tpath\thash\n")
            for r in rows: f.write("\t".join(r) + "\n")
    # platform -> package -> pak -> {ext: hash}
    T = collections.defaultdict(lambda: collections.defaultdict(lambda: collections.defaultdict(dict)))
    paks = collections.defaultdict(set)
    for plat, pak, path, h in rows:
        base, ext = norm(path); T[plat][base][pak][ext] = h; paks[plat].add(pak)
    out = open(a.out, "w") if a.out else None
    if out: out.write("platform\tpackage\tpaks\tdistinct\tkind\tgroups\n")
    total = 0
    for plat in sorted(T):
        conf = []; shared = 0
        for pkg, bypak in T[plat].items():
            if len(bypak) < 2: continue
            shared += 1
            groups = collections.defaultdict(list)
            for pak, exts in bypak.items():
                sig = hashlib.sha1(";".join("%s=%s" % kv for kv in sorted(exts.items())).encode()).hexdigest()[:12]
                groups[sig].append(pak)
            if len(groups) > 1:
                conf.append((pkg, len(bypak), groups))
        conf.sort(key=lambda c: (kind_of(c[0]), -c[1], c[0]))
        per_map = collections.Counter(); per_map_stock = collections.Counter(); kinds = collections.Counter()
        for pkg, n, groups in conf:
            k = kind_of(pkg); kinds[k] += 1
            for g in groups.values():
                for mname in g:
                    per_map[mname] += 1
                    if k == "stock": per_map_stock[mname] += 1
            if out:
                gs = " | ".join("%s: %s" % (s, ",".join(sorted(g))) for s, g in sorted(groups.items(), key=lambda kv: (-len(kv[1]), kv[0])))
                out.write("%s\t%s\t%d\t%d\t%s\t%s\n" % (plat, pkg, n, len(groups), k, gs))
        total += len(conf)
        print("== %s: paks=%d packages_in_2+_paks=%d IN CONFLICT=%d (stock=%d shared-copy=%d) maps_involved=%d"
              % (plat, len(paks[plat]), shared, len(conf), kinds["stock"], kinds["shared-copy"], len(per_map)))
        if conf:
            print("   worst maps (conflicting paths; stock among them): " + ", ".join(
                "%s %d (%d)" % (mname, c, per_map_stock[mname]) for mname, c in per_map.most_common(a.top)))
    if out:
        out.close(); print("wrote %s" % a.out)
    return 1 if total else 0

if __name__ == "__main__":
    sys.exit(main())
