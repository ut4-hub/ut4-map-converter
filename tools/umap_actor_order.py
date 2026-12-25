#!/usr/bin/env python3
"""umap_actor_order.py -- the persistent level's Actors array of an UNCOOKED UE4 .umap, read straight from the package.

Level->Actors is the CSG order of the level's brushes.  The 5.9 T3D exporter does not write actors in that order (it
walks the level's inner objects: grouped by class, alphabetical), so a mapsrc made from a T3D export of a found
source has its brushes in the wrong order and the BSP rebuilt from it differs wherever a subtract brush overlaps.

  umap_actor_order.py <map.umap>                      print the order (JSON list of actor object names)
  umap_actor_order.py <map.umap> --names              also list every export name (to look for an actor)
  umap_actor_order.py <map.umap> --apply <mapsrc dir> reorder mapsrc/map.json "actors" to that order (in place);
                                                      actors the level does not list keep their relative order at the end

Reads package versions 4.0 .. 4.15 era (legacy file version -2 .. -7, FileVersionUE4 up to 516).
"""
import struct, sys, json, os

def read_package(path):
    d = open(path, "rb").read(); p = [0]
    def i32():
        v = struct.unpack_from("<i", d, p[0])[0]; p[0] += 4; return v
    def fstr():
        n = i32()
        if n >= 0: s = d[p[0]:p[0] + n][:-1].decode("latin1"); p[0] += n
        else: s = d[p[0]:p[0] - 2 * n][:-2].decode("utf-16-le"); p[0] += -2 * n
        return s
    tag = i32() & 0xffffffff; legacy = i32()
    if tag != 0x9e2a83c1 or not (-7 <= legacy <= -2): raise SystemExit("not a readable UE4 package: tag %x legacy %d" % (tag, legacy))
    if legacy != -4: i32()                       # LegacyUE3Version
    ue4 = i32(); i32()                           # FileVersionUE4, licensee
    if legacy <= -2:                             # custom versions: enums (-2), guids with names (-3..-5), optimized (<= -6)
        for _ in range(i32()):
            if legacy == -2: p[0] += 8
            elif legacy >= -5: p[0] += 20; fstr()
            else: p[0] += 20
    if ue4 == 0: raise SystemExit("unversioned (cooked) package")
    i32(); fstr(); flags = i32() & 0xffffffff    # TotalHeaderSize, FolderName, PackageFlags
    nname = i32(); oname = i32()
    if ue4 >= 459: i32(); i32()                  # gatherable text data
    nexp = i32(); oexp = i32()
    p[0] = oname; names = []
    for _ in range(nname):
        names.append(fstr())
        if ue4 >= 504: p[0] += 4                 # name hashes
    esz = 12 + (4 if ue4 >= 508 else 0) + 8 + 4 + (16 if ue4 >= 511 else 8) + 12 + 16 + 4 + (4 if ue4 >= 365 else 0) \
        + (4 if ue4 >= 485 else 0) + (20 if ue4 >= 507 else 0)
    exps = []
    for k in range(nexp):
        q = oexp + k * esz + 8 + (4 if ue4 >= 508 else 0)
        outer, ni, nn, _fl = struct.unpack_from("<iiiI", d, q); q += 16
        size, off = struct.unpack_from("<qq" if ue4 >= 511 else "<ii", d, q)
        if not (0 <= ni < nname and 0 <= off <= len(d) and 0 <= size <= len(d)):
            raise SystemExit("export table does not parse (ue4 version %d, entry %d)" % (ue4, k))
        exps.append((names[ni] + ("_%d" % (nn - 1) if nn else ""), outer, size, off))
    return d, ue4, flags, exps

def actor_order(path):
    d, ue4, flags, exps = read_package(path)
    lv = [k for k, e in enumerate(exps) if e[0] == "PersistentLevel"]
    if not lv: raise SystemExit("no PersistentLevel export")
    lv = lv[0]; _n, _o, size, off = exps[lv]; nexp = len(exps)
    kids = {k + 1 for k, e in enumerate(exps) if e[1] == lv + 1}
    best = None                                   # ULevel::Serialize writes TArray<AActor*> Actors: count, then export indices
    for o in range(off, off + size - 8):
        n = struct.unpack_from("<i", d, o)[0]
        if n < 3 or o + 4 + 4 * n > off + size: continue
        arr = struct.unpack_from("<%di" % n, d, o + 4)
        if min(arr) < 0 or max(arr) > nexp: continue
        good = sum(1 for v in arr if v in kids)
        if good >= 0.9 * n and (best is None or good > best[0]): best = (good, n, o, arr)
    if not best: raise SystemExit("Actors array not found in the level export")
    good, n, o, arr = best
    info = "ue4 version %d, %s, %d exports, Actors[%d] (%d level children)" % (ue4, "cooked" if flags & 0x80000000 else "uncooked", nexp, n, len(kids))
    return [exps[v - 1][0] if v > 0 else None for v in arr], info, [e[0] for e in exps]

def apply(order, mapsrc):
    mp = os.path.join(mapsrc, "map.json") if os.path.isdir(mapsrc) else mapsrc
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
    import mapsrc as ms
    m = json.load(open(mp)); acts = m["actors"]
    rank = {n: i for i, n in enumerate(order) if n}
    before = [a["name"] for a in acts]
    acts.sort(key=lambda a: rank.get(a["name"], 1 << 30))          # stable: unlisted actors stay in their order, last
    after = [a["name"] for a in acts]
    br = lambda names: [n for n in names if any(a["name"] == n and a.get("class", "").endswith(".Brush") for a in acts)]
    ms.dump_json(m, mp, per_line_key=("actors", "level_objects"))
    # level actors over HEAVY_BYTES are NOT in map.json (bundle/level/bsp.json.gz); the CSG order rebuild_exports keeps is map.json's
    # sequence, so they cannot be reordered here - but they are counted, not silently ignored
    try:
        outside = [o["name"] for o in ms.level_actors(os.path.dirname(mp), warn=False)[1][len(acts):]]
    except Exception:
        outside = None
    print("level actors in the bundle's bsp/nav bucket (not reordered here): %s" % ("unknown (no bundle)" if outside is None else "%d, %d of them listed by the level" % (len(outside), sum(1 for n in outside if n in rank))))
    print("reordered %s: %d actors, %d listed by the level, %d moved; brush order changed: %s" % (
        mp, len(acts), sum(1 for n in after if n in rank), sum(1 for x, y in zip(before, after) if x != y), br(before) != br(after)))

if __name__ == "__main__":
    if len(sys.argv) < 2: print(__doc__); sys.exit(2)
    order, info, names = actor_order(sys.argv[1])
    print(info, file=sys.stderr)
    if "--apply" in sys.argv: apply(order, sys.argv[sys.argv.index("--apply") + 1])
    elif "--names" in sys.argv: print(json.dumps({"actors": order, "exports": names}))
    else: print(json.dumps(order))
