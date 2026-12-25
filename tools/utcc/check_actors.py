#!/usr/bin/env python3
"""check_actors.py <extract/Map or actors.json> <mapsrc-out/Map> [--json]   (read-only, no engine)

Second opinion on an export, independent of `mapsrc.py verify`.  verify compares the dumper's export table with the
table rebuilt from the export object by object, but both go through the same split_graph(): an actor the DUMPER left out of
actors.json is missing on both sides.  This check adds:
  1. the dumper's own export count (extract.log "Exports: N", when that line exists) == len(actors.json)
  2. len(actors.json) == number of objects in map.json + bundle/level/bsp.json.gz + nav.json.gz (sub-objects included)
  3. per class: the pak's level children (Outer == PersistentLevel) == the root objects of the export that stand in the level
  4. the set of object ids of the three buckets together (the "all buckets" id list) with its sha
It reads ALL THREE buckets.  map.json alone is not the level: since c4a0955 (12-23) a level actor over HEAVY_BYTES (400 kB of
JSON: a landscape with hundreds of components, foliage, a huge Blueprint) is written to bundle/level/bsp.json.gz and is NOT in
map.json (FR-Mars' "Terrain").  Exports made before that commit keep such actors in map.json.  Compare exports by the id list of
the three buckets, never by map.json alone.
Exit 0 = OK, 1 = a difference (printed), 2 = unusable input."""
import os, sys, json, gzip, hashlib, re, collections, tarfile, tempfile, shutil
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, os.path.dirname(os.path.dirname(HERE)))
import mapsrc

def leaf(c): return (c or "").rsplit(".", 1)[-1].rsplit("'", 1)[0]

def buckets(outdir):
    """-> (map.json dict, {'map','bsp','nav': [objects]}); bundle/ directory or, without it, the tarball's level/"""
    S = os.path.join(outdir, "mapsrc"); B = os.path.join(outdir, "bundle"); tmp = None
    if not os.path.isdir(os.path.join(B, "level")):
        tars = [f for f in os.listdir(outdir) if f.endswith(".mapsrc-bundle.tar.gz")]
        if not tars: raise SystemExit("no bundle/level and no bundle tarball in %s" % outdir)
        tmp = B = tempfile.mkdtemp(prefix="_check_actors_", dir=outdir)
        with tarfile.open(os.path.join(outdir, tars[0])) as tf:
            for ti in tf:
                if ti.isfile() and ti.name.lstrip("./").startswith("level/") and ".." not in ti.name:
                    dst = os.path.join(B, ti.name.lstrip("./")); os.makedirs(os.path.dirname(dst), exist_ok=True)
                    with tf.extractfile(ti) as s, open(dst, "wb") as o: shutil.copyfileobj(s, o)
    try: return mapsrc.load_buckets(S, B)
    finally:
        if tmp: shutil.rmtree(tmp, ignore_errors=True)

def check(actors_json, outdir, extract_log=None):
    """-> (problems [str], info {})"""
    ex = json.load(open(actors_json, encoding="utf-8"))
    m, bk = buckets(outdir)
    ids = []; lvl = collections.Counter(); where = {}
    def walk(o):
        ids.append(o["id"])
        for s in o.get("sub", []): walk(s)
    for k, objs in bk.items():
        for o in objs:
            walk(o)
            if "$owner" not in o and o.get("$root", "level") == "level":
                lvl[o.get("type") or leaf(o.get("class"))] += 1
                if "Landscape" in leaf(o.get("class")) and "Component" not in leaf(o.get("class")): where[o["id"]] = k
    pak = collections.Counter(e["Type"] for e in ex if e.get("Outer") == "PersistentLevel")
    problems = []
    if extract_log and os.path.exists(extract_log):
        mm = re.findall(r"^Exports: (\d+)", open(extract_log, errors="replace").read(), re.M)
        if mm and int(mm[0]) != len(ex): problems.append("dumper said %s exports, actors.json has %d" % (mm[0], len(ex)))
    if len(ids) != len(ex): problems.append("%d objects in the three buckets, %d in actors.json" % (len(ids), len(ex)))
    if len(set(ids)) != len(ids): problems.append("duplicate object ids in the buckets: %d" % (len(ids) - len(set(ids))))
    for t in sorted(set(pak) | set(lvl)):
        if pak.get(t, 0) != lvl.get(t, 0): problems.append("level class %s: pak %d, export %d" % (t, pak.get(t, 0), lvl.get(t, 0)))
    return problems, {"objects": len(ids), "idsha": hashlib.sha256("\n".join(sorted(ids)).encode()).hexdigest()[:16],
                      "level_children": sum(lvl.values()), "landscape_buckets": where}

def main():
    a = [x for x in sys.argv[1:] if not x.startswith("--")]
    if len(a) != 2: print(__doc__); sys.exit(2)
    src, out = a
    aj = src if src.endswith(".json") else os.path.join(src, "actors.json")
    lg = os.path.join(os.path.dirname(aj), "extract.log")
    try: problems, info = check(aj, out.rstrip("/"), lg)
    except (OSError, ValueError, KeyError) as e: print("UNUSABLE %r" % e); sys.exit(2)
    if "--json" in sys.argv: print(json.dumps({"problems": problems, **info}))
    else:
        print("%s: objects=%d level_children=%d idsha=%s landscape=%s -> %s" % (os.path.basename(out.rstrip("/")), info["objects"], info["level_children"], info["idsha"],
              info["landscape_buckets"] or "-", "OK" if not problems else "DIFFERENCE"))
        for p in problems: print("  " + p)
    sys.exit(1 if problems else 0)

if __name__ == "__main__": main()
