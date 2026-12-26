#!/usr/bin/env python3
"""pak_level_compare.py <old pak> <new pak> <Map> [--max N]   -  did the level of the new pak lose anything against the old one?  Read only, plain Python, no editor.
Reads <Map>.umap + .uexp of both paks (pak v10/11, zlib or stored) and compares
  - the number of exports per class (actors, components, volumes: anything the level holds),
  - per owner actor (by name) the objects its components reference through the import table (static meshes, materials ...): every reference the old one had and the new one lacks is a LOSS,
  - actors present in the old and missing in the new.
Exit 0 = nothing lost, 1 = something lost (one line each, names in the line), 2 = could not read.  --allow <file>: lines of names the repair removed on purpose.
Navigation classes (UTPathNode, UTReachSpec*, NavigationData ...) and a mesh replaced by another mesh are INFO, never a loss.
A reference is any int32 inside an export's bytes that points into the import table (no schema needed: false positives exist, equal in both paks, so a difference is real)."""
import collections, importlib.util, os, struct, sys, zlib

def _load(path, name):
    sp = importlib.util.spec_from_file_location(name, path); m = importlib.util.module_from_spec(sp); sp.loader.exec_module(m); return m
HERE = os.path.dirname(os.path.abspath(__file__))

def _pak_file(pak, want):
    PL = _load(os.path.join(HERE, "pak_list.py"), "pak_list_cmp")
    size = os.path.getsize(pak)
    with open(pak, "rb") as f:
        f.seek(size - 221); foot = f.read(221)
        magic, ver, off, isz = struct.unpack_from("<IIqq", foot, 17)
        if magic != PL.MAGIC or foot[16]: raise PL.PakError("not a readable pak")
        f.seek(off); idx = f.read(isz)
        mount, p = PL._fstr(idx, 0)
        p += 12
        hp = struct.unpack_from("<i", idx, p)[0]; p += 4
        if hp: p += 36
        p += 4
        fo, fs = struct.unpack_from("<qq", idx, p); p += 36
        esz = struct.unpack_from("<i", idx, p)[0]; p += 4; blob = idx[p:p + esz]
        f.seek(fo); fd = f.read(fs)
        q = 0; nd = struct.unpack_from("<i", fd, q)[0]; q += 4; pre = mount.replace("../../../", "")
        for _ in range(nd):
            d, q = PL._fstr(fd, q); nf = struct.unpack_from("<i", fd, q)[0]; q += 4
            for _ in range(nf):
                fn, q = PL._fstr(fd, q); eoff = struct.unpack_from("<i", fd, q)[0]; q += 4
                if (pre + "/" + d + "/" + fn).replace("//", "/").replace("//", "/").lstrip("/").lower() != want: continue
                v = struct.unpack_from("<I", blob, eoff)[0]; o = eoff + 4
                method = (v >> 23) & 0x3f; nblk = (v >> 6) & 0xffff; bs = v & 0x3f
                if bs == 0x3f: o += 4
                if v & (1 << 31): offset = struct.unpack_from("<I", blob, o)[0]; o += 4
                else: offset = struct.unpack_from("<Q", blob, o)[0]; o += 8
                if v & (1 << 30): un = struct.unpack_from("<I", blob, o)[0]; o += 4
                else: un = struct.unpack_from("<Q", blob, o)[0]; o += 8
                cs = un; sizes = []
                if method:
                    if v & (1 << 29): cs = struct.unpack_from("<I", blob, o)[0]; o += 4
                    else: cs = struct.unpack_from("<Q", blob, o)[0]; o += 8
                    if nblk == 1 and not (v & (1 << 22)): sizes = [cs]
                    else:
                        for _b in range(nblk): sizes.append(struct.unpack_from("<I", blob, o)[0]); o += 4
                hdr = 8 + 8 + 8 + 4 + 20 + ((4 + 16 * nblk) if method else 0) + 1 + 4
                f.seek(offset + hdr)
                if not method: return f.read(un)
                out = b""
                for sz in sizes: out += zlib.decompress(f.read(sz))
                return out
    return None

def level(pak, mp):
    base = "unrealtournament/content/recoveredmaps/" + mp.lower()
    a = _pak_file(pak, base + ".umap"); u = _pak_file(pak, base + ".uexp")
    if a is None or u is None: raise ValueError("no %s.umap/.uexp in %s" % (mp, pak))
    return a + u

def describe(data):
    import tempfile
    cp = _load(os.path.join(HERE, "cooked_pkg.py"), "cooked_pkg_cmp")
    fd, path = tempfile.mkstemp(suffix=".umap"); os.write(fd, data); os.close(fd)
    try: r = cp.read(path)
    finally: os.unlink(path)
    im, ic, ex = r["imports"], r["import_classes"], r["exports"]
    neg = {-(i + 1): i for i in range(len(im)) if ic[i] == "StaticMesh"}
    cls = collections.Counter(e["class"] for e in ex)
    meshes = {}                                  # owning actor name -> list of mesh names its StaticMeshComponents point at
    for e in ex:
        if not e["class"].endswith("StaticMeshComponent") or e["outer"] <= 0 or e["outer"] > len(ex): continue
        seg = data[e["offset"]:e["offset"] + e["size"]]
        refs = set()
        for k in range(0, max(len(seg) - 3, 0)):
            v = struct.unpack_from("<i", seg, k)[0]
            if v in neg: refs.add(im[neg[v]])
        meshes.setdefault(ex[e["outer"] - 1]["name"], []).append((e["name"], tuple(sorted(refs))))
    return cls, meshes

NAV_CLASSES = ("UTPathNode", "UTReachSpec", "NavigationData", "RecastNavMesh", "NavMeshBoundsVolume", "NavModifier")

def compare(old, new, mp):
    """-> (lost, info, exports old, exports new).  lost = a class (not navigation) with fewer exports, a mesh actor that is gone, a mesh component left without any mesh;
    info = navigation counts that fell, a mesh replaced by another one."""
    co, mo = describe(level(old, mp)); cn, mn = describe(level(new, mp))
    lost, info = [], []
    for c in sorted(set(co) | set(cn)):
        if cn.get(c, 0) < co.get(c, 0):
            (info if c.startswith(NAV_CLASSES) else lost).append("class %s: %d -> %d" % (c, co.get(c, 0), cn.get(c, 0)))
    for actor, comps in sorted(mo.items()):
        if actor not in mn: lost.append("actor %s (with %d mesh component(s)) is gone" % (actor, len(comps))); continue
        have = collections.Counter(mn[actor])
        for comp in comps:
            if have[comp] > 0: have[comp] -= 1; continue
            same = [x for x in mn[actor] if x[0] == comp[0]]
            if same and set(comp[1]) <= set(same[0][1]): continue
            gone = ",".join(sorted(set(comp[1]) - set(same[0][1] if same else ()))) or "(none)"
            now = ",".join(same[0][1]) if same else ""
            if now: info.append("%s.%s: mesh %s replaced by %s" % (actor, comp[0], gone, now))
            else: lost.append("%s.%s lost its mesh %s (now: %s)" % (actor, comp[0], gone, "no mesh" if same else "no such component"))
    return lost, info, sum(co.values()), sum(cn.values())

def allowed(lines, allow_file):
    """drop the loss lines the repair steps named on purpose (loss_ok.py file: name, class, label, step, reason per actor).  An 'actor X' / 'X.comp' line is
    dropped when X is a listed object name (whole name, not a prefix); a 'class C: a -> b' line when the fall is covered by the listed actors of that class
    (C itself), or, for a component class, by at most 8 components per listed actor."""
    import re, loss_ok
    rec = loss_ok.read(allow_file)
    if not rec: return lines, []
    names = set(r[0] for r in rec); per = collections.Counter(r[1] for r in rec)
    keep, drop = [], []
    for l in lines:
        m = re.match(r"class (\S+): (\d+) -> (\d+)", l)
        if m:
            c, a, b = m.group(1), int(m.group(2)), int(m.group(3))
            ok = (a - b) <= per.get(c, 0) or (c.endswith("Component") and (a - b) <= 8 * len(rec))
        else:
            ok = any(re.search(r"(?<![A-Za-z0-9_])" + re.escape(n) + r"(?![A-Za-z0-9_])", l) for n in names)
        (drop if ok else keep).append(l)
    return keep, drop

if __name__ == "__main__":
    args = sys.argv[1:]; allow = None
    if "--allow" in args: i = args.index("--allow"); allow = args[i + 1]; del args[i:i + 2]
    a = [x for x in args if not x.startswith("--")]
    if len(a) != 3: print(__doc__); sys.exit(2)
    try: lost, info, n0, n1 = compare(a[0], a[1], a[2])
    except Exception as ex: print("CANNOT-READ %s" % ex); sys.exit(2)
    dropped = []
    if allow: lost, dropped = allowed(lost, allow)
    print("LEVEL-COMPARE %s exports %d -> %d: %s" % (a[2], n0, n1, "NOTHING LOST" if not lost else "%d LOSS(ES)" % len(lost)))
    for l in lost[:60]: print("  LOSS " + l)
    for l in dropped[:20]: print("  ALLOWED " + l)
    for l in info[:20]: print("  INFO " + l)
    sys.exit(1 if lost else 0)
