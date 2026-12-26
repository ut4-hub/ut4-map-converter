#!/usr/bin/env python3
"""mapsrc v1 -- engine-independent map source (see ut4-map-sources docs/MAPSRC-v1.md).

  mapsrc.py export  <extract/Map> <out/Map> [--gametype FlagRun] [--author A] [--utcc URL]
                    [--origin cooked-pak|uncooked-source] [--converter-commit SHA]
  mapsrc.py restore <mapsrc/Map> <bundle dir|bundle.tar.gz> <workdir>
  mapsrc.py verify  <extract/Map>/actors.json <mapsrc/Map> <bundle dir|tar>
  mapsrc.py pack    <out/Map>            (re-pack bundle/ -> deterministic tar.gz + digest)
  mapsrc.py gz      <mapsrc/Map> [--over-mb 50]   (files over the limit -> <file>.gz, deterministic; restore and
                    verify read <file>.gz wherever <file> is missing)
  mapsrc.py record  <published.tsv> <repo root>   (fill bundle.json oci ref/digest after publishing)

`export` turns the editor-free extraction of a cooked pak (extract_batch.sh:
actors.json with true ClassPath, meshes/, textures/, materials/, other/,
landheights.json) into mapsrc:

  <out>/<Map>/mapsrc/      small text, lives in git
      map.json             header + every level actor (class, components,
                           all properties, references by stable id)
      index.json           derived views: lights, post-process, volumes,
                           player starts, pickups, Blitz links, counts
      materials/*.json     material / material-instance parameters + textures
      landscape.json       landscape components -> heightmap files
      assets.json          every bundle file: kind, original /Game path, sha256
      external.json        base-game assets the map references (not shipped)
      provenance.json      source pak, hashes, tool commits, verdicts
      original.pak.sha256
      bundle.json          bundle file name, sha256, size, OCI reference
  <out>/<Map>/bundle/      heavy, content-addressed, published as an OCI artifact
      level/bsp.json       built BSP model (source brushes do not survive a cook)
      level/nav.json       original path-node graph (QA oracle, not an input)
      level/order.json     original object order (build-reproducibility hint)
      meshes/*.json        geometry v2 (all UV channels, tangents, colours, collision)
      textures/*.png (+ .meta.json)   heightmaps/*.png (16-bit)   other/*.json
  <out>/<Map>/<Map>.mapsrc-bundle.tar.gz   deterministic tar of bundle/

`restore` is the exact inverse for the level data: it regenerates the
dump-shaped export list + recover layout the import legs consume, so
build_from_mapsrc needs no pak.  `verify` proves the round trip is lossless
(canonical object-graph equality with the original dump).

Pure python, no engine, no third-party modules.
"""
import os, sys, json, re, gzip, hashlib, tarfile, io, struct, zlib, shutil, argparse, time

MAPSRC_VERSION = 1
# exports that are heavy built geometry -> bundle/level/bsp.json
BSP_CLASSES = {"Model", "ModelComponent", "Polys"}
# exports that are the original (derived) navigation graph -> bundle/level/nav.json
NAV_PREFIX = ("UTReachSpec", "UTPathNode", "UTRecastNavMesh", "RecastNavMesh", "AbstractNavData",
              "NavigationData", "UTPathLink")
# cook-platform byproducts: never source
STRIP_KEYS = {"CookedFormatData"}
# a single level object larger than this goes to the bundle (level/bsp.json.gz)
HEAVY_BYTES = 400000

# All bundles are TAGS of one package (a new org package is private until
# flipped by hand, so one package means one flip): <OCI_REPO>:<map>-v<N>
OCI_REPO = "ghcr.io/ut4-hub/mapsrc"
def oci_tag(name, version=MAPSRC_VERSION):
    return re.sub(r"[^a-z0-9._-]+", "-", name.lower()) + "-v%d" % version

def read_published(tsv):
    """docs/data/mapsrc-published.tsv rows (map, ref, digest, bundle_sha256); a missing file = no rows"""
    rows = []
    try:
        for line in open(tsv, encoding="utf-8"):
            c = line.rstrip("\n").split("\t")
            if len(c) >= 4 and c[0] != "map" and not c[0].startswith("#"): rows.append(c[:4])
    except OSError:
        pass
    return rows

def next_ref(name, bundle_sha, rows, version=MAPSRC_VERSION):
    """(ref, state) for a map's bundle.  A tag that was published is NEVER overwritten: same content (bundle sha256 listed for the map) = the tag it was published
    under, state 'same' (no push); other content = the next free -vN above every tag the map has in rows, state 'new'; the map has no row = its first tag, 'first'."""
    base = re.sub(r"[^a-z0-9._-]+", "-", name.lower()); mine = [r for r in rows if r[0] == name or r[1].rsplit(":", 1)[-1].rsplit("-v", 1)[0] == base]
    for r in mine:
        if r[3] == bundle_sha: return r[1], "same"
    if not mine: return "%s:%s" % (OCI_REPO, oci_tag(name, version)), "first"
    top = max([int(m.group(1)) for r in mine for m in [re.search(r"-v(\d+)$", r[1])] if m] or [version])
    return "%s:%s-v%d" % (OCI_REPO, base, top + 1), "new"

def leaf(cp):
    return (cp or "").rsplit(".", 1)[-1]

def game_path(p):
    p = re.sub(r"\.\d+$", "", p or "")
    for pre, rep in (("UnrealTournament/Content/", "/Game/"), ("/UnrealTournament/Content/", "/Game/"),
                     ("Engine/Content/", "/Engine/")):
        if p.startswith(pre):
            return rep + p[len(pre):]
    return p

def is_ref(v):
    return isinstance(v, dict) and "ObjectPath" in v and "ObjectName" in v and len(v) == 2

# --------------------------------------------------------------------------
# export list  ->  id-keyed object graph
# --------------------------------------------------------------------------
class Graph(object):
    def __init__(self, exports):
        self.ex = exports
        n = len(exports)
        self.level = next((i for i, e in enumerate(exports) if e.get("Type") == "Level"), None)
        self.children = {}
        for i, e in enumerate(exports):
            self.children.setdefault(e.get("OuterIdx", -1), []).append(i)
        # the map package path = prefix of every internal ObjectPath
        self.pkg = None
        for e in exports:
            for v in (e.get("Properties") or {}).values():
                if is_ref(v) and ":PersistentLevel" in v["ObjectName"]:
                    self.pkg = re.sub(r"\.\d+$", "", v["ObjectPath"]); break
            if self.pkg: break
        self.pkgleaf = (self.pkg or "Map").rsplit("/", 1)[-1]
        # stable ids: names along the outer chain, rooted at the level
        self.ids = [None] * n
        used = {}
        def mk(i):
            if self.ids[i] is not None:
                return self.ids[i]
            e = exports[i]
            o = e.get("OuterIdx", -1)
            if o == self.level:
                base = e["Name"]
            elif o is None or o < 0:
                base = "~" + e["Name"]
            else:
                base = mk(o) + "." + e["Name"]
            k = used.get(base, 0); used[base] = k + 1
            self.ids[i] = base if k == 0 else "%s#%d" % (base, k)
            return self.ids[i]
        sys.setrecursionlimit(10000)
        for i in range(n):
            mk(i)

    def std_objname(self, i):
        e = self.ex[i]
        path, j = [], i
        while j is not None and j >= 0:
            path.append(self.ex[j]["Name"]); j = self.ex[j].get("OuterIdx", -1)
        path.reverse()
        return std_name(e.get("Type"), self.pkgleaf, path)

    def norm(self, v):
        if isinstance(v, list):
            return [self.norm(x) for x in v]
        if isinstance(v, dict):
            if is_ref(v):
                m = re.search(r"^(.*)\.(\d+)$", v["ObjectPath"])
                if m and m.group(1) == self.pkg and int(m.group(2)) < len(self.ex):
                    i = int(m.group(2))
                    r = {"$ref": self.ids[i]}
                    if v["ObjectName"] != self.std_objname(i):
                        r["$name"] = v["ObjectName"]
                    return r
                mm = re.match(r"^([^']*)'(.*)'$", v["ObjectName"])
                cls, inner = (mm.group(1), mm.group(2)) if mm else ("", v["ObjectName"])
                gp = game_path(v["ObjectPath"])
                r = {"$asset": "%s.%s" % (gp, inner), "$class": cls}
                r["$path"] = v["ObjectPath"]          # exact original spelling (export index)
                return r
            return {k: self.norm(x) for k, x in v.items() if k not in STRIP_KEYS}
        return v

    def obj(self, i):
        e = self.ex[i]
        o = {"id": self.ids[i], "name": e["Name"], "class": e.get("ClassPath") or e.get("Type")}
        if e.get("Type") and e.get("Type") != leaf(e.get("ClassPath")):
            o["type"] = e["Type"]
        if e.get("Flags"):
            o["flags"] = e["Flags"]
        if e.get("ArchetypePath"):
            o["archetype"] = e["ArchetypePath"]
        if isinstance(e.get("Properties"), dict) and e["Properties"]:
            o["props"] = self.norm(e["Properties"])
        extra = {k: self.norm(v) for k, v in e.items()
                 if k not in ("Type", "Name", "Outer", "Class", "ClassPath", "ArchetypePath", "OuterIdx",
                              "Flags", "Properties") and k not in STRIP_KEYS}
        if extra:
            o["data"] = extra
        std_class = "UScriptClass'%s'" % e.get("Type")
        if e.get("Class") not in (None, std_class):
            o["$class"] = e["Class"]
        elif e.get("Class") is None:
            o["$class"] = None
        if "Outer" in e:
            oi = e.get("OuterIdx", -1)
            std_outer = self.ex[oi]["Name"] if oi is not None and oi >= 0 else None
            if e["Outer"] != std_outer:
                o["$outer"] = self.norm(e["Outer"]) if isinstance(e["Outer"], (dict, list)) else e["Outer"]
        else:
            o["$outer"] = "<absent>"
        # the level's children are the map's root objects (emitted on their own)
        subs = [] if i == self.level else [self.obj(c) for c in self.children.get(i, [])]
        if subs:
            o["sub"] = subs
        return o

def std_name(typ, pkgleaf, path):
    """CUE4Parse spelling of an in-package object reference"""
    if "PersistentLevel" in path:
        return "%s'%s:%s'" % (typ, pkgleaf, ".".join(path[path.index("PersistentLevel"):]))
    return "%s'%s'" % (typ, path[-1])

def bucket_of(e):
    t = e.get("Type") or ""
    c = leaf(e.get("ClassPath")) or t
    if t in BSP_CLASSES or c in BSP_CLASSES:
        return "bsp"
    if t.startswith(NAV_PREFIX) or c.startswith(NAV_PREFIX):
        return "nav"
    return "map"

def split_graph(exports):
    """-> (graph, {'map': [...], 'bsp': [...], 'nav': [...]}) of TOP-LEVEL objects
    (level children + package-level objects); sub-objects ride with their owner
    unless they belong to another bucket (then they are hoisted, keeping $owner)."""
    g = Graph(exports)
    out = {"map": [], "bsp": [], "nav": []}
    def emit(i):
        full = g.obj(i)          # sub-objects ride with their owner
        return full
    roots = [i for i, e in enumerate(exports) if e.get("OuterIdx", -1) in (g.level, -1, None)]
    for i in roots:
        b = bucket_of(exports[i])
        r = emit(i)
        # heavy level objects (landscape proxies, foliage, huge procedural
        # actors) are bulk data, not reviewable text: they ride in the bundle
        # with the built geometry so map.json stays small and diffable
        if b == "map" and exports[i].get("OuterIdx", -1) == g.level and \
           len(json.dumps(r, separators=(",", ":"))) > HEAVY_BYTES:
            b = "bsp"
        r["$root"] = "level" if exports[i].get("OuterIdx", -1) == g.level else "package"
        out[b].append(r)
    return g, out

# --------------------------------------------------------------------------
# object graph -> export list (inverse)
# --------------------------------------------------------------------------
def rebuild_exports(buckets, pkg, order=None):
    pkgleaf = pkg.rsplit("/", 1)[-1]
    flat = []            # (obj, outer_id or None, root kind)
    def walk(o, outer_id, root):
        flat.append((o, outer_id, root))
        for s in o.get("sub", []):
            walk(s, o["id"], None)
    hoisted = []
    for b in ("map", "bsp", "nav"):
        for o in buckets.get(b, []):
            if "$owner" in o:
                hoisted.append(o)
            else:
                walk(o, None, o.get("$root", "level"))
    for o in hoisted:
        walk(o, o["$owner"], None)
    if order:
        # original export order (bundle level/order.json.gz).  The format does
        # not depend on it, but several import legs resolve duplicate names by
        # "first/last export wins", so reproducing the order makes a build from
        # mapsrc behave exactly like a build from the pak.
        rank = {i_d: n for n, i_d in enumerate(order)}
        flat.sort(key=lambda t: rank.get(t[0]["id"], len(rank)))
    # map.json lists the level's actors in LEVEL ORDER (Level->Actors: the CSG order of the brushes).  The export-order
    # hint must not override it: the actors keep the slots the hint gave to actors, in map.json's sequence.  For a
    # mapsrc exported from a pak both orders agree and nothing moves.
    seq = [o["id"] for o in buckets.get("map", []) if "$owner" not in o and o.get("$root", "level") == "level"
           and (o.get("type") or leaf(o["class"])) != "Level"]
    want = set(seq)
    slots = [i for i, (o, outer_id, root) in enumerate(flat) if outer_id is None and root == "level" and o["id"] in want]
    if len(slots) == len(seq):
        by_id = {flat[i][0]["id"]: flat[i] for i in slots}
        for i, rid in zip(slots, seq):
            flat[i] = by_id[rid]
    # the Level export must exist to anchor level-rooted objects
    idx = {o["id"]: i for i, (o, _, _) in enumerate(flat)}
    level_i = next((i for i, (o, _, _) in enumerate(flat) if (o.get("type") or leaf(o["class"])) == "Level"), None)
    names = {o["id"]: o["name"] for o, _, _ in flat}
    types = {o["id"]: (o.get("type") or leaf(o["class"])) for o, _, _ in flat}
    outer_of = {}
    for o, outer_id, root in flat:
        outer_of[o["id"]] = outer_id if outer_id is not None else ("<level>" if root == "level" else None)
    def chain(i_id):
        path, cur = [], i_id
        while cur is not None:
            if cur == "<level>":
                lv = flat[level_i][0]["id"]
                path.append(names[lv]); cur = outer_of[lv]; continue
            path.append(names[cur]); cur = outer_of[cur]
        path.reverse()
        return path
    def std_objname(i_id):
        return std_name(types[i_id], pkgleaf, chain(i_id))
    def den(v):
        if isinstance(v, list):
            return [den(x) for x in v]
        if isinstance(v, dict):
            if "$ref" in v:
                return {"ObjectName": v.get("$name") or std_objname(v["$ref"]),
                        "ObjectPath": "%s.%d" % (pkg, idx[v["$ref"]])}
            if "$asset" in v:
                inner = v["$asset"].split(".", 1)[1] if "." in v["$asset"] else ""
                return {"ObjectName": "%s'%s'" % (v.get("$class", ""), inner) if v.get("$class") is not None else inner,
                        "ObjectPath": v.get("$path") or v["$asset"].split(".", 1)[0]}
            return {k: den(x) for k, x in v.items()}
        return v
    exports = []
    for o, outer_id, root in flat:
        t = o.get("type") or leaf(o["class"])
        e = {"Type": t, "Name": o["name"]}
        oid = outer_of[o["id"]]
        oi = level_i if oid == "<level>" else (idx[oid] if oid is not None else -1)
        if o.get("$outer") != "<absent>":
            e["Outer"] = den(o["$outer"]) if "$outer" in o else (flat[oi][0]["name"] if oi is not None and oi >= 0 else None)
        if "$class" in o:
            if o["$class"] is not None:
                e["Class"] = o["$class"]
        else:
            e["Class"] = "UScriptClass'%s'" % t
        if "props" in o:
            e["Properties"] = den(o["props"])
        for k, v in (o.get("data") or {}).items():
            e[k] = den(v)
        e["ClassPath"] = o["class"] if "/" in o["class"] else None
        e["ArchetypePath"] = o.get("archetype")
        e["OuterIdx"] = oi if oi is not None else -1
        e["Flags"] = o.get("flags", 0)
        exports.append(e)
    return exports

def canon(exports):
    """order-independent canonical form of an export list (for verify)"""
    g, b = split_graph(exports)
    def flat(o, acc):
        subs = o.pop("sub", [])
        acc[o["id"]] = o
        for s in subs:
            flat(s, acc)
    acc = {}
    for k in ("map", "bsp", "nav"):
        for o in b[k]:
            o.pop("$root", None); o.pop("$owner", None)
            flat(o, acc)
    return g.pkg, acc

# --------------------------------------------------------------------------
# helpers
# --------------------------------------------------------------------------
def sha256_file(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for blk in iter(lambda: f.read(1 << 20), b""):
            h.update(blk)
    return h.hexdigest()

# ---- large text files stored gzip-compressed (<file>.gz) in a git repo: every reader goes through these
GZ_OVER_BYTES = 50 * 1000 * 1000
def src_path(p):
    """the file itself, or its .gz twin when only that exists"""
    return p if os.path.exists(p) or not os.path.exists(p + ".gz") else p + ".gz"

def open_src(p, mode="r"):
    """open a mapsrc text file that may be stored as <p>.gz (mode r = utf-8 text, rb = bytes)"""
    q = src_path(p)
    if q.endswith(".gz") and not p.endswith(".gz"):
        return gzip.open(q, "rt", encoding="utf-8") if mode == "r" else gzip.open(q, "rb")
    return open(q, encoding="utf-8") if mode == "r" else open(q, "rb")

def load_src(p):
    with open_src(p) as f:
        return json.load(f)

def copy_src(p, dst):
    """copy a mapsrc file to dst as PLAIN bytes, whether it is stored plain or as .gz"""
    with open_src(p, "rb") as i, open(dst, "wb") as o:
        shutil.copyfileobj(i, o, 1 << 20)

def gzip_det(src, dst, level=6):
    """deterministic gzip: no file name, mtime 0 (same input + same zlib => same bytes)"""
    with open(src, "rb") as i, open(dst, "wb") as raw:
        with gzip.GzipFile(filename="", mode="wb", fileobj=raw, mtime=0, compresslevel=level) as gz:
            shutil.copyfileobj(i, gz, 1 << 20)

def gz_large(S, over=GZ_OVER_BYTES):
    """replace every file under S larger than `over` bytes by <file>.gz; -> [(rel, plain bytes, plain sha256, gz bytes)]"""
    done = []
    for root, _d, fs in os.walk(S):
        for f in sorted(fs):
            p = os.path.join(root, f)
            if f.endswith(".gz") or os.path.islink(p) or os.path.getsize(p) <= over:
                continue
            n, h = os.path.getsize(p), sha256_file(p)
            gzip_det(p, p + ".gz.tmp"); os.replace(p + ".gz.tmp", p + ".gz"); os.remove(p)
            done.append((os.path.relpath(p, S), n, h, os.path.getsize(p + ".gz")))
    return sorted(done)

def dump_json(o, p, per_line_key=None):
    """compact but diffable: top-level lists under per_line_key get one element per line"""
    with open(p, "w", encoding="utf-8") as f:
        if per_line_key and isinstance(o, dict):
            f.write("{\n")
            keys = list(o.keys())
            for ki, k in enumerate(keys):
                v = o[k]
                if k in per_line_key and isinstance(v, list):
                    f.write(" %s: [\n" % json.dumps(k))
                    for i, x in enumerate(v):
                        f.write("  " + json.dumps(x, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
                                + (",\n" if i < len(v) - 1 else "\n"))
                    f.write(" ]")
                else:
                    f.write(" %s: %s" % (json.dumps(k), json.dumps(v, sort_keys=True, ensure_ascii=False, indent=None)))
                f.write(",\n" if ki < len(keys) - 1 else "\n")
            f.write("}\n")
        else:
            json.dump(o, f, sort_keys=True, ensure_ascii=False, indent=1)
            f.write("\n")

def png16(path, rows):
    """rows: list of rows of 0..65535 ints -> 16-bit grayscale PNG"""
    h, w = len(rows), len(rows[0])
    raw = b"".join(b"\x00" + struct.pack(">%dH" % w, *[max(0, min(65535, int(x))) for x in r]) for r in rows)
    def chunk(t, d):
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xffffffff)
    with open(path, "wb") as f:
        f.write(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 16, 0, 0, 0, 0))
                + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b""))

def read_png16(path):
    d = open(path, "rb").read()
    pos, idat, w, h = 8, b"", 0, 0
    while pos < len(d):
        n, t = struct.unpack(">I4s", d[pos:pos + 8]); body = d[pos + 8:pos + 8 + n]; pos += 12 + n
        if t == b"IHDR": w, h = struct.unpack(">II", body[:8])
        elif t == b"IDAT": idat += body
    raw = zlib.decompress(idat)
    rows, st = [], 1 + 2 * w
    for y in range(h):
        rows.append(list(struct.unpack(">%dH" % w, raw[y * st + 1:(y + 1) * st])))
    return rows

def pack_bundle(bdir, tar_path):
    """deterministic tar.gz (sorted, mtime 0, uid 0) -> sha256"""
    files = []
    for root, _d, fs in os.walk(bdir):
        for f in fs:
            files.append(os.path.relpath(os.path.join(root, f), bdir))
    with open(tar_path, "wb") as raw:
        with gzip.GzipFile(filename="", mode="wb", fileobj=raw, mtime=0, compresslevel=6) as gz:
            with tarfile.open(fileobj=gz, mode="w", format=tarfile.PAX_FORMAT) as tf:
                for rel in sorted(files):
                    ti = tf.gettarinfo(os.path.join(bdir, rel), arcname=rel)
                    ti.mtime = 0; ti.uid = ti.gid = 0; ti.uname = ti.gname = ""; ti.mode = 0o644
                    ti.pax_headers = {}
                    with open(os.path.join(bdir, rel), "rb") as fh:
                        tf.addfile(ti, fh)
    return sha256_file(tar_path), os.path.getsize(tar_path), len(files)

LIGHT_HINT = ("Light",)
def build_index(map_objs):
    ix = {"lights": [], "post_process": [], "fog_sky": [], "reflection_captures": [], "volumes": [],
          "player_starts": [], "pickups": [], "jump_pads_lifts": [], "cameras": [],
          "blitz": {"flag_spawners": [], "delivery_points": [], "team_doors": [], "rally_points": [],
                    "door_links": []},
          "static_mesh_actors": 0, "class_counts": {}}
    for o in map_objs:
        if o.get("$root") != "level":
            continue
        c = leaf(o["class"]); c0 = c[:-2] if c.endswith("_C") else c
        ix["class_counts"][c] = ix["class_counts"].get(c, 0) + 1
        i = o["id"]
        has_brush = any(leaf(s["class"]) == "BrushComponent" for s in o.get("sub", []))
        if c == "StaticMeshActor": ix["static_mesh_actors"] += 1
        elif "PostProcessVolume" in c: ix["post_process"].append(i)
        elif "ReflectionCapture" in c: ix["reflection_captures"].append(i)
        elif "Fog" in c or "Sky" in c and "Light" not in c: ix["fog_sky"].append(i)
        elif "Light" in c and "Lightmass" not in c: ix["lights"].append(i)
        elif "PlayerStart" in c: ix["player_starts"].append(i)
        elif "FlagSpawner" in c or "FlagBase" in c: ix["blitz"]["flag_spawners"].append(i)
        elif "DeliveryPoint" in c: ix["blitz"]["delivery_points"].append(i)
        elif "TeamDoor" in c: ix["blitz"]["team_doors"].append(i)
        elif "RallyPoint" in c:
            ix["blitz"]["rally_points"].append(i)
            ca = (o.get("props") or {}).get("ControlledActors")
            if isinstance(ca, list):
                ix["blitz"]["door_links"].append({"rally": i, "doors": [x.get("$ref") for x in ca if isinstance(x, dict)]})
        elif "JumpPad" in c or "Lift" in c or "Teleporter" in c: ix["jump_pads_lifts"].append(i)
        elif "Camera" in c or "LineUpZone" in c: ix["cameras"].append(i)
        elif has_brush: ix["volumes"].append(i)
        elif any(k in c0 for k in ("Pickup", "WeaponBase", "PowerupBase", "Health", "Armor", "SupplyChest", "Ammo")):
            ix["pickups"].append(i)
    return ix

def summary_of(map_objs):
    """Title/Author/... from the UTLevelSummary object"""
    out = {}
    def scan(o):
        if leaf(o["class"]).endswith("LevelSummary"):
            for k, v in (o.get("props") or {}).items():
                if isinstance(v, dict) and ("SourceString" in v or "CultureInvariantString" in v):
                    v = v.get("SourceString", v.get("CultureInvariantString"))
                if isinstance(v, (str, int, float)):
                    out[k] = v
        for s in o.get("sub", []):
            scan(s)
    for o in map_objs:
        scan(o)
    return out

# --------------------------------------------------------------------------
# commands
# --------------------------------------------------------------------------
def case_free(fn, used):
    """fn, or fn with __2, __3... before the extension when ANOTHER name equal but for upper/lower case has it already
    (used: {written name in lower case: original name}); the same fn again keeps the name it got the first time"""
    st, ext = os.path.splitext(fn); n, k = fn, 2
    while used.get(n.lower(), fn) != fn:
        n = "%s__%d%s" % (st, k, ext); k += 1
    used[n.lower()] = fn
    return n

def cmd_export(a):
    X = a.extract.rstrip("/")
    name = a.name or os.path.basename(X)
    out = os.path.join(a.out, name)
    S, B = os.path.join(out, "mapsrc"), os.path.join(out, "bundle")
    for d in (S, B):
        shutil.rmtree(d, ignore_errors=True)
    for d in (S, os.path.join(S, "materials"), os.path.join(B, "level")):
        os.makedirs(d)
    exports = json.load(open(os.path.join(X, "actors.json"), encoding="utf-8"))
    if "ClassPath" not in exports[0]:
        sys.exit("FATAL: dump has no ClassPath (needs dumper v4+)")
    g, bk = split_graph(exports)
    summ = summary_of(bk["map"])
    actors = [o for o in bk["map"] if o.get("$root") == "level"]
    level_objs = [o for o in bk["map"] if o.get("$root") != "level"]
    header = {
        "mapsrc_version": MAPSRC_VERSION, "name": name, "gametype": a.gametype,
        "title": summ.get("Title"), "author": a.author or summ.get("Author"),
        "source_url": a.utcc, "origin": a.origin,
        "engine_origin": "UE4.15 (Unreal Tournament 2017)", "units": "cm, left-handed Z-up, degrees",
        "package": g.pkg,
        "note": "Community map - the work of its author(s); preserved for re-cooking, not relicensed.",
    }
    dump_json(dict(header, actors=actors, level_objects=level_objs), os.path.join(S, "map.json"),
              per_line_key=("actors", "level_objects"))
    dump_json(build_index(bk["map"]), os.path.join(S, "index.json"))
    with gzip.GzipFile(os.path.join(B, "level", "bsp.json.gz"), "wb", mtime=0) as f:
        f.write(json.dumps({"mapsrc_version": 1, "objects": bk["bsp"]}, sort_keys=True, separators=(",", ":")).encode())
    with gzip.GzipFile(os.path.join(B, "level", "nav.json.gz"), "wb", mtime=0) as f:
        f.write(json.dumps({"mapsrc_version": 1, "objects": bk["nav"]}, sort_keys=True, separators=(",", ":")).encode())
    with gzip.GzipFile(os.path.join(B, "level", "order.json.gz"), "wb", mtime=0) as f:
        f.write(json.dumps({"mapsrc_version": 1, "ids": g.ids}, separators=(",", ":")).encode())
    # ---- assets
    assets, mats, used = [], 0, {}
    man = []
    if os.path.exists(os.path.join(X, "manifest.json")):
        man = json.load(open(os.path.join(X, "manifest.json")))
    for m in man:
        kind, rel = m.get("kind"), m.get("file")
        if kind == "missing" or not rel or not os.path.exists(os.path.join(X, rel)):
            continue
        src = os.path.join(X, rel)
        if kind == "material":
            # Red.json and RED.json are ONE file on the Mac/Windows clones of the sources repo: the later one gets a suffix
            # (readers go by this entry's "file"; path and name stay the asset's own)
            fn = case_free(os.path.basename(rel), used)
            dst = os.path.join(S, "materials", fn); shutil.copyfile(src, dst); mats += 1
            assets.append({"kind": kind, "path": m["path"], "name": m.get("name"), "file": "mapsrc/materials/" + fn,
                           "in": "git", "sha256": sha256_file(dst), "size": os.path.getsize(dst)})
            continue
        dst = os.path.join(B, rel); os.makedirs(os.path.dirname(dst), exist_ok=True)
        shutil.copyfile(src, dst)
        ent = {"kind": kind, "path": m["path"], "name": m.get("name"), "file": rel, "in": "bundle",
               "sha256": sha256_file(dst), "size": os.path.getsize(dst)}
        if kind == "texture" and os.path.exists(src + ".meta.json"):
            shutil.copyfile(src + ".meta.json", dst + ".meta.json")
            ent["meta"] = json.load(open(src + ".meta.json"))
        assets.append(ent)
    if os.path.isdir(os.path.join(X, "other")):
        for f in sorted(os.listdir(os.path.join(X, "other"))):
            # (a map exported as <Map>__utcc<id> still has the package of <Map>)
            if "_maps_" in f.lower() and f.lower().endswith(re.sub(r"__utcc\d+$", "", name).lower() + ".json"):
                continue                       # the map package itself == map.json
            dst = os.path.join(B, "other", f); os.makedirs(os.path.dirname(dst), exist_ok=True)
            shutil.copyfile(os.path.join(X, "other", f), dst)
            assets.append({"kind": "other", "file": "other/" + f, "in": "bundle", "sha256": sha256_file(dst),
                           "size": os.path.getsize(dst)})
    # ---- landscape: grids -> 16-bit PNG
    lh_path = os.path.join(X, "landheights.json")
    land = {"components": []}
    if os.path.exists(lh_path):
        try:
            lh = json.load(open(lh_path))
        except Exception:
            lh = {}
        if lh.get("comps"):
            os.makedirs(os.path.join(B, "heightmaps"))
            land = {k: v for k, v in lh.items() if k != "comps"}
            land["encoding"] = "16-bit grayscale PNG; worldZ = (H - 32768) / 128 * rootScale.Z + rootLoc.Z"
            land["components"] = []
            for ci, c in enumerate(lh["comps"]):
                fn = "heightmaps/comp_%04d_%s_%s.png" % (ci, c.get("bx"), c.get("by"))
                png16(os.path.join(B, fn), c["heights"])
                meta = {k: v for k, v in c.items() if k != "heights"}
                meta["file"] = fn; meta["sha256"] = sha256_file(os.path.join(B, fn))
                land["components"].append(meta)
                assets.append({"kind": "heightmap", "file": fn, "in": "bundle", "sha256": meta["sha256"],
                               "size": os.path.getsize(os.path.join(B, fn))})
    dump_json(land, os.path.join(S, "landscape.json"))
    # ---- external references (base-game assets the map needs but does not ship)
    shipped = set(x["path"].lower() for x in assets if x.get("path"))
    ext = {}
    def scan(v):
        if isinstance(v, dict):
            if "$asset" in v:
                p = v["$asset"].split(".", 1)[0]
                if p.lower() not in shipped and p != g.pkg:
                    ext.setdefault(p, v.get("$class") or "")
            else:
                for x in v.values(): scan(x)
        elif isinstance(v, list):
            for x in v: scan(x)
    scan(bk["map"]); scan(bk["bsp"])
    dump_json({"packages": [{"path": p, "class": c} for p, c in sorted(ext.items())]}, os.path.join(S, "external.json"),
              per_line_key=("packages",))
    for lv in ("level/bsp.json.gz", "level/nav.json.gz", "level/order.json.gz"):
        assets.append({"kind": "level", "file": lv, "in": "bundle", "sha256": sha256_file(os.path.join(B, lv)),
                       "size": os.path.getsize(os.path.join(B, lv))})
    dump_json({"mapsrc_version": 1, "assets": sorted(assets, key=lambda x: x["file"])}, os.path.join(S, "assets.json"),
              per_line_key=("assets",))
    # ---- bundle + provenance
    tar = os.path.join(out, "%s.mapsrc-bundle.tar.gz" % name)
    digest, size, nfiles = pack_bundle(B, tar)
    oci_name = oci_tag(name)
    dump_json({"mapsrc_version": 1, "file": os.path.basename(tar), "sha256": digest, "size": size, "files": nfiles,
               "media_type": "application/vnd.ut4.mapsrc.bundle.v1.tar+gzip",
               "oci": {"ref": "%s:%s" % (OCI_REPO, oci_name), "digest": None, "published": False}},
              os.path.join(S, "bundle.json"))
    rd = lambda f: open(os.path.join(X, f)).read().strip() if os.path.exists(os.path.join(X, f)) else None
    pak_sha = rd("pak.sha256")
    if pak_sha:
        open(os.path.join(S, "original.pak.sha256"), "w").write("%s  %s\n" % (pak_sha, rd("pak.name") or ""))
    prov = {"mapsrc_version": 1, "map": name, "title": summ.get("Title"), "author": a.author or summ.get("Author"),
            "source_url": a.utcc, "origin": a.origin,
            "source_pak": {"name": rd("pak.name"), "sha256": pak_sha, "md5": rd("pak.md5")},
            "tools": {"converter": "ut4-hub/ut4-map-converter", "converter_commit": a.converter_commit,
                      "dumper": "CUE4Parse@57e6351 (GAME_UE4_15) + dumper/Program.cs"},
            "counts": {"exports": len(exports), "actors": len(actors), "materials": mats,
                       "bundle_files": nfiles, "external_packages": len(ext)},
            "audit": {"self_audit": None, "oracle_score": None, "roundtrip_lossless": None},
            "exported_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
    dump_json(prov, os.path.join(S, "provenance.json"))
    print("mapsrc %s: actors=%d materials=%d bundle=%d files %.1f MB sha256=%s git=%.1f MB" % (
        name, len(actors), mats, nfiles, size / 1e6, digest[:16],
        sum(os.path.getsize(os.path.join(r, f)) for r, _d, fs in os.walk(S) for f in fs) / 1e6))

def open_bundle(b, tmp):
    if os.path.isdir(b):
        return b
    os.makedirs(tmp, exist_ok=True)
    with tarfile.open(b) as tf:
        tf.extractall(tmp)
    return tmp

def load_buckets(S, B):
    m = load_src(os.path.join(S, "map.json"))
    bk = {"map": m["actors"] + m["level_objects"]}
    for k in ("bsp", "nav"):
        with gzip.open(os.path.join(B, "level", k + ".json.gz"), "rb") as f:
            bk[k] = json.loads(f.read().decode())["objects"]
    op = os.path.join(B, "level", "order.json.gz")
    if os.path.exists(op):
        with gzip.open(op, "rb") as f:
            m["$order"] = json.loads(f.read().decode())["ids"]
    return m, bk

def load_all_buckets(mapdir):
    """(map.json dict, {'map','bsp','nav': [objects]}) of an export directory (<Map>/ holding mapsrc/ and bundle/ or the bundle tarball;
    a bare mapsrc/ dir is accepted, its bundle sits next to it).  map.json ALONE is not the level: a level actor over HEAVY_BYTES
    (a landscape, foliage, a huge Blueprint) is written to bundle/level/bsp.json.gz.  Raises FileNotFoundError without a bundle."""
    mapdir = mapdir.rstrip("/")
    S = os.path.join(mapdir, "mapsrc") if os.path.isdir(os.path.join(mapdir, "mapsrc")) else mapdir
    base = os.path.dirname(S) if os.path.basename(S) == "mapsrc" else S
    B = os.path.join(base, "bundle"); tmp = None
    if not os.path.isfile(os.path.join(B, "level", "bsp.json.gz")):
        tars = [f for f in os.listdir(base) if f.endswith(".mapsrc-bundle.tar.gz")]
        if not tars:
            raise FileNotFoundError("no bundle/level and no bundle tarball next to %s" % S)
        import tempfile
        tmp = B = tempfile.mkdtemp(prefix="_level_", dir=base)
        with tarfile.open(os.path.join(base, tars[0])) as tf:
            for ti in tf:
                if ti.isfile() and ti.name.lstrip("./").startswith("level/") and ".." not in ti.name:
                    dst = os.path.join(B, ti.name.lstrip("./")); os.makedirs(os.path.dirname(dst), exist_ok=True)
                    with tf.extractfile(ti) as src, open(dst, "wb") as out:
                        shutil.copyfileobj(src, out)
    try:
        return load_buckets(S, B)
    finally:
        if tmp:
            shutil.rmtree(tmp, ignore_errors=True)

def level_actors(mapdir, warn=True):
    """every level-root actor of an export, from ALL THREE buckets (map.json actors, then the bsp and nav buckets' level roots).
    Without a bundle only map.json's actors can be returned (a warning says that heavy actors are then invisible)."""
    try:
        m, bk = load_all_buckets(mapdir)
    except FileNotFoundError as e:
        S = mapdir.rstrip("/"); S = os.path.join(S, "mapsrc") if os.path.isdir(os.path.join(S, "mapsrc")) else S
        m = load_src(os.path.join(S, "map.json")); bk = {"map": m["actors"]}
        if warn:
            print("warning: %s; only map.json's actors are visible (heavy actors live in bundle/level/bsp.json.gz)" % e, file=sys.stderr)
    out = list(bk.get("map", [])[:len(m["actors"])])
    for k in ("bsp", "nav"):
        out += [o for o in bk.get(k, []) if "$owner" not in o and o.get("$root", "level") == "level"]
    return m, out

def cmd_restore(a):
    """mapsrc + bundle -> the inputs the import legs read:
       <work>/<Map>-actors.json, <Map>-landheights.json, recovered-assets/<Map>/"""
    S = a.mapsrc.rstrip("/")
    S = os.path.join(S, "mapsrc") if os.path.isdir(os.path.join(S, "mapsrc")) else S
    B = open_bundle(a.bundle, os.path.join(a.work, "_bundle_tmp"))
    m, bk = load_buckets(S, B)
    name = m["name"]
    want = load_src(os.path.join(S, "bundle.json"))
    ex = rebuild_exports(bk, m["package"], m.get("$order"))
    json.dump(ex, open(os.path.join(a.work, "%s-actors.json" % name), "w"))
    land = load_src(os.path.join(S, "landscape.json"))
    lh = {k: v for k, v in land.items() if k not in ("components", "encoding")}
    lh["comps"] = []
    for c in land.get("components", []):
        d = {k: v for k, v in c.items() if k not in ("file", "sha256")}
        d["heights"] = read_png16(os.path.join(B, c["file"]))
        lh["comps"].append(d)
    json.dump(lh, open(os.path.join(a.work, "%s-landheights.json" % name), "w"))
    R = os.path.join(a.work, "recovered-assets", name)
    shutil.rmtree(R, ignore_errors=True)
    man = []
    for x in load_src(os.path.join(S, "assets.json"))["assets"]:
        if x["kind"] not in ("mesh", "texture", "material"):
            continue
        sub = {"mesh": "meshes", "texture": "textures", "material": "materials"}[x["kind"]]
        src = os.path.join(S, "materials", os.path.basename(x["file"])) if x["in"] == "git" else os.path.join(B, x["file"])
        dst = os.path.join(R, sub, os.path.basename(x["file"])); os.makedirs(os.path.dirname(dst), exist_ok=True)
        copy_src(src, dst)                      # a material stored as .json.gz in git comes back plain
        if os.path.exists(src + ".meta.json"):
            shutil.copyfile(src + ".meta.json", dst + ".meta.json")
        man.append({"path": x["path"], "kind": x["kind"], "file": "%s/%s" % (sub, os.path.basename(x["file"])), "name": x.get("name")})
    # cube textures (dumper cubemaps/: .raw first mip, .json meta, .png preview): next to the textures, for import_cubemaps.py
    nc = 0
    for x in load_src(os.path.join(S, "assets.json"))["assets"]:
        if x["kind"] in ("texturecube-raw", "texturecube-meta", "texturecube"):
            src = os.path.join(B, x["file"]); dst = os.path.join(R, "cubemaps", os.path.basename(x["file"]))
            if os.path.exists(src):
                os.makedirs(os.path.dirname(dst), exist_ok=True); shutil.copyfile(src, dst); nc += x["kind"] == "texturecube-raw"
    # authored-collision truth the collision legs read (was a pak-only dumppkg
    # step): one file per shipped mesh holding its original BodySetup
    T = os.path.join(a.work, "truth415", name)
    shutil.rmtree(T, ignore_errors=True); os.makedirs(T)
    for x in man:
        if x["kind"] != "mesh":
            continue
        try:
            col = json.load(open(os.path.join(R, x["file"]))).get("collision")
        except Exception:
            col = None
        rel = x["path"][len("/Game/"):] if x["path"].startswith("/Game/") else x["path"].lstrip("/")
        json.dump([{"Type": "BodySetup", "Name": "BodySetup", "Properties": col or {}}],
                  open(os.path.join(T, rel.replace("/", "_") + ".json"), "w"))
    # class packages of the map's own Blueprints (bundle other/*.json holding a BlueprintGeneratedClass): the
    # component templates restore_bp_actors.py needs (was a pak-only dumppkg step of the bp-static leg)
    D = os.path.join(a.work, "%s-bpdump" % name)
    nbp = 0
    for x in load_src(os.path.join(S, "assets.json"))["assets"]:
        if x["kind"] != "other" or x.get("in") == "git":
            continue
        src = os.path.join(B, x["file"])
        try:
            if os.path.getsize(src) > 64 * 1024 * 1024 or '"BlueprintGeneratedClass"' not in open(src, encoding="utf-8", errors="replace").read():
                continue
        except Exception:
            continue
        os.makedirs(D, exist_ok=True)
        shutil.copyfile(src, os.path.join(D, os.path.basename(x["file"]))); nbp += 1
    os.makedirs(R, exist_ok=True)
    json.dump(man, open(os.path.join(R, "manifest.json"), "w"), indent=1)
    with open(os.path.join(a.work, "%s-pak-pkgs.txt" % name), "w") as f:
        f.write("".join(sorted(set(x["path"] + "\n" for x in man))))
    print("restored %s: exports=%d landscape_comps=%d assets=%d blueprint_class_dumps=%d (bundle sha256 expected %s)" % (
        name, len(ex), len(lh["comps"]), len(man), nbp, want["sha256"][:16]))

def cmd_verify(a):
    S = a.mapsrc.rstrip("/")
    S = os.path.join(S, "mapsrc") if os.path.isdir(os.path.join(S, "mapsrc")) else S
    # Only level/ of the bundle is read here.  The scratch dir goes next to the bundle (the data volume) unless
    # MAPPORT_TMP names another place, and is always removed: the old fixed /tmp/_mapsrc_verify_<pid> was never
    # deleted, and on a host whose /tmp is a quota'd tmpfs 3,500 of them (12 GB of RAM) made every later verify die
    # with "Disk quota exceeded", which the batch then reported as MISMATCH.
    tmp = None
    if os.path.isdir(a.bundle):
        B = a.bundle
    else:
        import tempfile
        tmp = B = tempfile.mkdtemp(prefix="_mapsrc_verify_", dir=os.environ.get("MAPPORT_TMP") or os.path.dirname(os.path.abspath(a.bundle)))
    try:
        if tmp:
            with tarfile.open(a.bundle) as tf:
                for ti in tf:
                    if ti.isfile() and ti.name.lstrip("./").startswith("level/") and ".." not in ti.name:
                        dst = os.path.join(tmp, ti.name.lstrip("./")); os.makedirs(os.path.dirname(dst), exist_ok=True)
                        with tf.extractfile(ti) as src, open(dst, "wb") as out:
                            shutil.copyfileobj(src, out)
        m, bk = load_buckets(S, B)
    finally:
        if tmp:
            shutil.rmtree(tmp, ignore_errors=True)
    orig = json.load(open(a.actors, encoding="utf-8"))
    p1, c1 = canon(orig)
    rb = rebuild_exports(bk, m["package"], m.get("$order"))
    p2, c2 = canon(rb)
    same_order = [(e.get("Type"), e.get("Name")) for e in orig] == [(e.get("Type"), e.get("Name")) for e in rb]
    bad = [k for k in c1 if c1[k] != c2.get(k)]
    extra = [k for k in c2 if k not in c1]
    ok = not bad and not extra and p1 == p2
    print("verify %s: original objects=%d rebuilt=%d differing=%d extra=%d same_order=%s -> %s" % (
        m["name"], len(c1), len(c2), len(bad), len(extra), same_order, "LOSSLESS" if ok else "MISMATCH"))
    for k in bad[:5]:
        print("  diff", k, json.dumps(c1[k], sort_keys=True)[:200], "| vs |", json.dumps(c2.get(k), sort_keys=True)[:200])
    if a.record:
        pp = os.path.join(S, "provenance.json")
        pr = load_src(pp); pr["audit"]["roundtrip_lossless"] = ok; dump_json(pr, pp)
    sys.exit(0 if ok else 1)

def cmd_record(a):
    """published.tsv (map, ref, oci_digest, bundle_sha256) -> each map's bundle.json;
    refuses a row whose bundle sha256 differs from the one recorded at export."""
    ok = bad = miss = 0
    idx = {}
    for root, dirs, files in os.walk(a.root):
        if os.path.basename(root) == "mapsrc" and "bundle.json" in files:
            idx[os.path.basename(os.path.dirname(root))] = os.path.join(root, "bundle.json")
            dirs[:] = []
    for line in open(a.tsv):
        c = line.rstrip("\n").split("\t")
        if len(c) < 4 or c[0] == "map":
            continue
        name, ref, digest, sha = c[:4]
        bj = idx.get(name)
        if not bj:
            miss += 1; print("no mapsrc for", name); continue
        b = json.load(open(bj))
        if b["sha256"] != sha:
            bad += 1; print("SHA MISMATCH %s: published %s, exported %s" % (name, sha[:16], b["sha256"][:16])); continue
        if ref != "%s:%s" % (OCI_REPO, oci_tag(name)):
            print("note: %s published as %s" % (name, ref))
        b["oci"] = {"ref": ref, "digest": digest, "published": True}
        dump_json(b, bj); ok += 1
    print("recorded=%d sha_mismatch=%d no_mapsrc=%d" % (ok, bad, miss))
    sys.exit(1 if bad else 0)

def cmd_tag(a):
    """which tag a bundle goes to: the published one when the content is the same, else the next free -vN; never an existing tag with other content"""
    ref, st = next_ref(a.map, a.bundle_sha256, read_published(a.published_tsv)); print(ref, st)

def cmd_pack(a):
    out = a.out.rstrip("/")
    name = os.path.basename(out)
    d, s, n = pack_bundle(os.path.join(out, "bundle"), os.path.join(out, "%s.mapsrc-bundle.tar.gz" % name))
    print(d, s, n)

def cmd_gz(a):
    """mapsrc text as it is stored in a git repo: files over --over-mb become <file>.gz (deterministic)"""
    S = a.mapsrc.rstrip("/")
    S = os.path.join(S, "mapsrc") if os.path.isdir(os.path.join(S, "mapsrc")) else S
    for rel, n, h, gn in gz_large(S, int(a.over_mb * 1000 * 1000)):
        print("gz %s %d -> %d bytes sha256(plain)=%s" % (rel, n, gn, h))

def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sp = ap.add_subparsers(dest="cmd", required=True)
    p = sp.add_parser("export"); p.add_argument("extract"); p.add_argument("out")
    p.add_argument("--name"); p.add_argument("--gametype", default="FlagRun"); p.add_argument("--author")
    p.add_argument("--utcc"); p.add_argument("--origin", default="cooked-pak"); p.add_argument("--converter-commit")
    p.set_defaults(fn=cmd_export)
    p = sp.add_parser("restore"); p.add_argument("mapsrc"); p.add_argument("bundle"); p.add_argument("work"); p.set_defaults(fn=cmd_restore)
    p = sp.add_parser("verify"); p.add_argument("actors"); p.add_argument("mapsrc"); p.add_argument("bundle")
    p.add_argument("--record", action="store_true"); p.set_defaults(fn=cmd_verify)
    p = sp.add_parser("tag"); p.add_argument("map"); p.add_argument("bundle_sha256"); p.add_argument("published_tsv"); p.set_defaults(fn=cmd_tag)
    p = sp.add_parser("pack"); p.add_argument("out"); p.set_defaults(fn=cmd_pack)
    p = sp.add_parser("gz"); p.add_argument("mapsrc"); p.add_argument("--over-mb", type=float, default=GZ_OVER_BYTES / 1e6); p.set_defaults(fn=cmd_gz)
    p = sp.add_parser("record"); p.add_argument("tsv"); p.add_argument("root"); p.set_defaults(fn=cmd_record)
    a = ap.parse_args(); a.fn(a)

if __name__ == "__main__":
    main()
