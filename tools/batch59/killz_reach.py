#!/usr/bin/env python3
"""killz_reach.py -- is anything a player can stand or swim on between the author's kill height and ours?

Source-data check, no editor.  Reads the mapsrc of a map (map.json, landscape.json, bundle/level/bsp.json.gz,
bundle/level/nav.json.gz, bundle/heightmaps/*.png) and the two kill heights:

  author  = KillZ of the UTWorldSettings actor in map.json; none = the engine default (-1048575) = no kill plane
  ours    = the kill height the finished pak reports (headless.tsv column killz of the row of that pak's sha256)

A pawn whose centre is below KillZ dies.  The band is  author <= centre < ours.  Everything whose standing / swimming
centre falls into that band is a hit: our kill height kills where the author's map lets the player live.
(Ours at or below the author's: the band is empty, nothing to check.)

Sources of standing / swimming places (centre = floor + CROUCH_HALF, as the KILLZ-CHECK guard does):
  bsp        up-facing BSP faces of the level model (normal z > 0.7, area >= BSP_MIN_AREA, solid), and solid down-facing nearly horizontal ones that can carry a pawn (a slab wound downward)
  landscape  every height sample of the landscape components (16-bit heightmaps)
  mesh       static meshes with a known shape (engine basic shapes): top face;  other meshes have no geometry in the source:
             counted as mesh_unmeasured (pivot inside the band), listed, NOT a hit (needs a reviewer's look)
  volume     liquid / pain / physics volumes: lower edge (a swimmer reaches bottom + SWIM_R)
  start      player starts (centre = actor z)
  object     flag bases / spawners / delivery / rally points, lifts, jump pads, teleporters, pickups, weapon bases
             (actor z + CROUCH_HALF).  A pickup or other actor in the band is a hit even when it is a stray cluster
             (RuinCombat: unused pickups at the origin / low z); strays are flagged "stray" (no start, objective or
             path node within STRAY_RADIUS) and need a reviewer's line in killz_ok.tsv
  node       the author's path nodes: JumpStart / JumpEnd of the reach specs (about NODE_LIFT above their floor)
Points inside the author's own KillZVolumes do not count (a player dies there in the author's map too).
BSP / landscape / mesh floors more than BSP_REACH below the lowest start / objective / path node are sky shells and
backdrops: counted (ignored_far) but not hits.

Verdicts: OK (nothing in the band), FAIL (a hit, or unreadable data), UNSURE (no hard hit, but something that cannot be settled
from the source: a static mesh with collision and unknown geometry whose pivot is in the band and inside the play box; landscape
samples in the band that no terrain walk from a start / objective / path node reaches, or that lie outside the play box (landscape
holes are not in the source: a reachable landscape hit may be a hole)).  release_map.py accepts only OK.
Anything it cannot read = FAIL (no map.json, no bsp, no nav, a landscape without transform, a liquid volume without
box, an unreadable heightmap, no kill height measured for the pak ...).  Never OK on doubt.

Output, one line per map on stdout:
  OK    <Map> TAB <sha256> TAB KILLZ-REACH OK <details>      (same columns as a killz_ok.tsv line)
  FAIL  KILLZ-REACH FAIL TAB <Map> TAB <sha256> TAB <details>  (does NOT start with the map name: can never be taken for a killz_ok line)

python3 -I killz_reach.py --src <dir with <Map>/mapsrc and <Map>/bundle> --batch <dir with headless.tsv and auto/release/linux.tsv> Map ...
python3 -I killz_reach.py --src ... --batch ... --release            # every map of release/linux.tsv
python3 -I killz_reach.py --src ... --map-dir <Map-dir> --sha S --ours K Map   # explicit values
"""
import argparse
import gzip
import json
import math
import os
import struct
import sys
import zlib

DEFAULT_KILLZ = -1048575.0
CROUCH_HALF = 69.0
NODE_LIFT = 10.0
SWIM_R = 34.0
BSP_MIN_AREA = 1.0e4
BSP_REACH = 3000.0
STRAY_RADIUS = 3000.0
COVER_R = 300.0
PF_NOTSOLID = 0x8

LIQUID_TYPES = {"UTWaterVolume", "UTPainVolume", "PainCausingVolume", "PhysicsVolume", "WaterVolume",
                "UTBoxWaterVolume", "UTLavaVolume", "LavaVolume"}
NOT_PLAYABLE = ("KillZ", "UTGameVolume", "DefaultPhysicsVolume")
LIQUID_WORDS = ("water", "pain", "lava", "liquid", "slime", "physicsvolume")
START_WORDS = ("PlayerStart",)
OBJECT_WORDS = ("FlagBase", "FlagSpawner", "DeliveryPoint", "RallyPoint", "Objective", "Lift", "JumpPad", "Teleport")
PICKUP_WORDS = ("Pickup", "WeaponBase", "Health", "Armor", "PowerupBase", "SupplyChest", "WeaponLocker", "Ammo")
# engine basic shapes: (half extent x, y, z) at scale 1
SHAPES = {"Cube": (50, 50, 50), "Plane": (50, 50, 0), "Cylinder": (50, 50, 50), "Sphere": (50, 50, 50), "Cone": (50, 50, 50)}


class Unreadable(Exception):
    pass


def short(cls):
    s = (cls or "").rsplit(".", 1)[-1]
    return s[:-2] if s.endswith("_C") else s


def is_liquid_type(t):
    t = t or ""
    if any(k in t for k in NOT_PLAYABLE):
        return False
    if t in LIQUID_TYPES:
        return True
    tl = t.lower()
    return "volume" in tl and any(k in tl for k in LIQUID_WORDS)


def num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def vec(d, default):
    if d is None:
        return list(default)
    if not isinstance(d, dict):
        raise Unreadable("vector is not an object")
    out = []
    for k, dv in zip("XYZ", default):
        v = d.get(k, dv)
        if not num(v):
            raise Unreadable("non-finite vector")
        out.append(float(v))
    return out


def rot_vec(pitch, yaw, roll, v):
    """FRotator(pitch, yaw, roll) applied to v (same axes as killz_rule._rot)."""
    if not (pitch or yaw or roll):
        return list(v)
    p, y, r = math.radians(pitch), math.radians(yaw), math.radians(roll)
    cp, sp, cy, sy, cr, sr = math.cos(p), math.sin(p), math.cos(y), math.sin(y), math.cos(r), math.sin(r)
    ax = (cp * cy, cp * sy, sp)
    ay = (sr * sp * cy - cr * sy, sr * sp * sy + cr * cy, -sr * cp)
    az = (-(cr * sp * cy + sr * sy), cy * sr - cr * sp * sy, cr * cp)
    return [v[0] * ax[i] + v[1] * ay[i] + v[2] * az[i] for i in range(3)]


def rotator(d):
    d = d or {}
    return float(d.get("Pitch", 0.0)), float(d.get("Yaw", 0.0)), float(d.get("Roll", 0.0))


def walk_subs(o):
    for s in o.get("sub") or []:
        yield s
        yield from walk_subs(s)


def comp_by_id(actor):
    return {s.get("id"): s for s in walk_subs(actor)}


def root_component(actor):
    ref = ((actor.get("props") or {}).get("RootComponent") or {}).get("$ref")
    c = comp_by_id(actor)
    if ref in c:
        return c[ref]
    for s in walk_subs(actor):                      # first scene component carrying a transform
        p = s.get("props") or {}
        if "RelativeLocation" in p:
            return s
    return None


def actor_location(actor):
    """World location of the actor: RelativeLocation of its root component (the dump holds only non-default
    properties: no RelativeLocation = the origin, flagged by the caller via at_origin)."""
    rc = root_component(actor)
    if rc is None:
        raise Unreadable("no root component")
    return vec((rc.get("props") or {}).get("RelativeLocation"), (0, 0, 0))


def volume_box(actor):
    """World AABB (mn, mx) of a volume actor from its cooked convex hull (scale + rotation + location);
    fallback: the brush Model bounds.  None without either."""
    comps = list(walk_subs(actor))
    bc = None
    ref = ((actor.get("props") or {}).get("BrushComponent") or {}).get("$ref")
    for c in comps:
        if c.get("id") == ref:
            bc = c
    if bc is None:
        return None
    bp = bc.get("props") or {}
    loc = vec(bp.get("RelativeLocation"), (0, 0, 0))
    sc = vec(bp.get("RelativeScale3D"), (1, 1, 1))
    pr, yw, rl = rotator(bp.get("RelativeRotation"))
    pts = []
    for c in walk_subs(bc):
        for ce in (((c.get("props") or {}).get("AggGeom") or {}).get("ConvexElems") or []):
            for v in ce.get("VertexData") or []:
                q = rot_vec(pr, yw, rl, [float(v.get(k, 0)) * sc[i] for i, k in enumerate("XYZ")])
                q = [q[i] + loc[i] for i in range(3)]
                if all(math.isfinite(t) for t in q):
                    pts.append(q)
    if len(pts) >= 4:
        return ([min(p[i] for p in pts) for i in range(3)], [max(p[i] for p in pts) for i in range(3)])
    for c in comps:
        b = ((c.get("data") or {}).get("Bounds") or {})
        if b.get("Origin") and b.get("BoxExtent") and not (pr or yw or rl):
            o, e = vec(b["Origin"], (0, 0, 0)), vec(b["BoxExtent"], (0, 0, 0))
            o = [o[i] * sc[i] + loc[i] for i in range(3)]
            e = [e[i] * sc[i] for i in range(3)]
            return ([o[i] - e[i] for i in range(3)], [o[i] + e[i] for i in range(3)])
    return None


def in_kill_box(x, y, floor, boxes):
    return any(b[0][0] - 40 <= x <= b[1][0] + 40 and b[0][1] - 40 <= y <= b[1][1] + 40
               and b[0][2] - 216 <= floor <= b[1][2] for b in boxes)


# ---------------------------------------------------------------- PNG (16-bit grayscale, no PIL)
def read_png16(path):
    d = open(path, "rb").read()
    if d[:8] != b"\x89PNG\r\n\x1a\n":
        raise Unreadable("heightmap is not a PNG: %s" % os.path.basename(path))
    pos, idat, hdr = 8, [], None
    while pos + 8 <= len(d):
        n, t = struct.unpack(">I4s", d[pos:pos + 8])
        body = d[pos + 8:pos + 8 + n]
        if t == b"IHDR":
            hdr = struct.unpack(">IIBBBBB", body)
        elif t == b"IDAT":
            idat.append(body)
        pos += 12 + n
    if not hdr:
        raise Unreadable("heightmap has no IHDR: %s" % os.path.basename(path))
    w, h, depth, ctype, _, _, inter = hdr
    if depth != 16 or ctype != 0 or inter != 0:
        raise Unreadable("heightmap is not 16-bit grayscale: %s" % os.path.basename(path))
    raw = zlib.decompress(b"".join(idat))
    bpp, stride = 2, w * 2
    if len(raw) != h * (stride + 1):
        raise Unreadable("heightmap size mismatch: %s" % os.path.basename(path))
    rows, prev = [], bytearray(stride)
    for y in range(h):
        f = raw[y * (stride + 1)]
        line = bytearray(raw[y * (stride + 1) + 1:(y + 1) * (stride + 1)])
        for i in range(stride):
            a = line[i - bpp] if i >= bpp else 0
            b = prev[i]
            c = prev[i - bpp] if i >= bpp else 0
            if f == 0:
                x = 0
            elif f == 1:
                x = a
            elif f == 2:
                x = b
            elif f == 3:
                x = (a + b) >> 1
            elif f == 4:
                p = a + b - c
                pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
                x = a if (pa <= pb and pa <= pc) else (b if pb <= pc else c)
            else:
                raise Unreadable("bad PNG filter")
            line[i] = (line[i] + x) & 255
        rows.append(line)
        prev = line
    return w, h, [[(r[2 * i] << 8) | r[2 * i + 1] for i in range(w)] for r in rows]


# ---------------------------------------------------------------- loaders
def load_json(path, gz=False):
    try:
        with (gzip.open(path, "rt", encoding="utf-8") if gz else open(path, encoding="utf-8")) as f:
            return json.load(f)
    except (OSError, ValueError, EOFError, zlib.error) as e:
        raise Unreadable("%s: %s" % (os.path.basename(path), type(e).__name__))


def author_killz(actors):
    ws = [a for a in actors if short(a.get("class")).endswith("WorldSettings")]
    if not ws:
        raise Unreadable("no WorldSettings actor in map.json")
    v = (ws[0].get("props") or {}).get("KillZ")
    if v is None:
        return None
    if not num(v):
        raise Unreadable("KillZ is not a number")
    return float(v)


# ---- BSP faces that wind DOWN but carry a player (FR-Farage 2026-12-26: a slab at z -150 under the floor, its top face wound downward; a pawn of the old pak stood on it) ----------
PAWN_CROUCH_H = 2 * CROUCH_HALF      # the room a crouched pawn needs above a floor


def _poly_xy_contains(P, x, y):
    c = False
    n = len(P)
    for i in range(n):
        x1, y1, x2, y2 = P[i][0], P[i][1], P[(i + 1) % n][0], P[(i + 1) % n][1]
        if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / (y2 - y1) + x1:
            c = not c
    return c


def down_floor_hits(faces):
    """faces: [(P, nz)] of the SOLID, nearly horizontal (abs(nz) > 0.7) faces of the level model, P = [(x, y, z)].  -> [(x, y, z)] of the down-facing ones (nz < -0.7, area >= BSP_MIN_AREA)
    that can carry a pawn: no other nearly horizontal solid face straight above the face's centre closer than a crouched pawn's height (PAWN_CROUCH_H: a ceiling underside has its roof
    right above it; a slab under a floor 200 uu up has room).  Nothing above at all counts (when in doubt, count it: without an author value a false hit changes nothing, the result
    is the engine default, which is what the author has)."""
    cell = 1024.0
    grid, big = {}, []
    info = []
    for k, (P, nz) in enumerate(faces):
        xs, ys = [p[0] for p in P], [p[1] for p in P]
        bb = (min(xs), min(ys), max(xs), max(ys)); z = sum(p[2] for p in P) / len(P)
        info.append((bb, z))
        nx, ny = int((bb[2] - bb[0]) // cell) + 1, int((bb[3] - bb[1]) // cell) + 1
        if nx * ny > 400:
            big.append(k); continue
        for i in range(int(bb[0] // cell), int(bb[2] // cell) + 1):
            for j in range(int(bb[1] // cell), int(bb[3] // cell) + 1):
                grid.setdefault((i, j), []).append(k)
    out = []
    for k, (P, nz) in enumerate(faces):
        if nz >= -0.7:
            continue
        a = abs(sum(P[i][0] * P[(i + 1) % len(P)][1] - P[(i + 1) % len(P)][0] * P[i][1] for i in range(len(P)))) / 2
        z = min(p[2] for p in P)
        if a < BSP_MIN_AREA or not math.isfinite(z):
            continue
        cx, cy = sum(p[0] for p in P) / len(P), sum(p[1] for p in P) / len(P)
        best = None
        for m in grid.get((int(cx // cell), int(cy // cell)), []) + big:
            if m == k:
                continue
            bb, zm = info[m]
            if zm <= z + 1.0 or not (bb[0] <= cx <= bb[2] and bb[1] <= cy <= bb[3]):
                continue
            if (best is None or zm < best[0]) and _poly_xy_contains(faces[m][0], cx, cy):
                best = (zm, faces[m][1])
        if best is not None and best[0] - z < PAWN_CROUCH_H:
            continue
        out.append((round(cx), round(cy), z))
    return out


def bsp_floors_split(bsp):
    """[(x, y, z_min)] of the up-facing solid faces of the level model (its biggest Model), plus the solid DOWN-facing, nearly horizontal ones that can carry a pawn
    (down_floor_hits: a slab whose top face winds downward, FR-Farage 2026-12-26)."""
    ms = [o for o in (bsp.get("objects") or []) if str(o.get("class", "")).endswith(".Model")
          and (o.get("data") or {}).get("VertexBuffer", {}).get("Vertices")]
    if not ms:
        if any(str(o.get("class", "")).endswith(".Model") for o in (bsp.get("objects") or [])):
            return [], []        # a level with Model objects but no built faces (FR-MoonPatrol): no BSP floors; its floors are meshes and landscape
        raise Unreadable("no level Model in bsp.json.gz")
    wm = max(ms, key=lambda o: len(o["data"]["Nodes"]))["data"]
    V, surfs = wm["VertexBuffer"]["Vertices"], wm.get("Surfs") or []
    out, off, faces = [], 0, []
    for nd in wm.get("Nodes") or []:
        n = nd["NumVertices"]
        at = nd.get("iVertexIndex", off)
        off += n
        nz = (nd.get("Plane") or {}).get("Z", 0.0)
        if n < 3 or abs(nz) <= 0.7:
            continue
        si = nd.get("iSurf", -1)
        if 0 <= si < len(surfs) and (surfs[si].get("PolyFlags", 0) & PF_NOTSOLID):
            continue
        if at < 0 or at + n > len(V):
            raise Unreadable("bsp vertex index out of range")
        P = [V[at + i]["Position"] for i in range(n)]
        if not all(math.isfinite(p["Z"]) for p in P):
            continue
        faces.append(([(p["X"], p["Y"], p["Z"]) for p in P], nz))
        if nz > 0.7:
            area = abs(sum(P[i]["X"] * P[(i + 1) % n]["Y"] - P[(i + 1) % n]["X"] * P[i]["Y"] for i in range(n))) / 2
            z = min(p["Z"] for p in P)
            if area >= BSP_MIN_AREA:
                out.append((sum(p["X"] for p in P) / n, sum(p["Y"] for p in P) / n, z))
    return out, down_floor_hits(faces)


def bsp_floors(bsp):
    """up-facing floors plus the down-facing candidates (what the build rule counts)."""
    up, down = bsp_floors_split(bsp)
    return up + down


def nav_nodes(nav):
    """Distinct JumpStart / JumpEnd positions of the reach specs -> [(x, y, floor z)]."""
    out = set()

    def visit(o):
        if isinstance(o, dict):
            for k in ("JumpStart", "JumpEnd"):
                v = o.get(k)
                if isinstance(v, dict) and all(num(v.get(c)) for c in "XYZ") and any(v[c] for c in "XYZ"):
                    out.add((round(v["X"]), round(v["Y"]), round(v["Z"] - NODE_LIFT)))
            for v in o.values():
                if isinstance(v, (dict, list)):
                    visit(v)
        elif isinstance(o, list):
            for v in o:
                if isinstance(v, (dict, list)):
                    visit(v)
    visit(nav)
    return sorted(out)


def landscape_samples(mapdir, actors):
    """-> (samples [(x, y, z)], n_comps, step).  World = loc + Rot(scale * (bx + i, by + j, (H - 32768) / 128)); a rotated landscape (FR-CanyonWIP4: roll -2.8)
    is rotated like any other component; without a Landscape actor the dump's rootLoc / rootScale are used (FR-Mars)."""
    ls = load_json(os.path.join(mapdir, "mapsrc", "landscape.json"))
    comps = ls.get("components") or []
    if not comps:
        return [], 0, 100.0
    la = [a for a in actors if str(a.get("class", "")).endswith(".Landscape")]
    rot = (0.0, 0.0, 0.0)
    if la:
        rc = root_component(la[0])
        p = (rc or {}).get("props") or {}
        if not p.get("RelativeScale3D"):
            raise Unreadable("landscape without transform")
        loc, sc = vec(p.get("RelativeLocation"), (0, 0, 0)), vec(p.get("RelativeScale3D"), (1, 1, 1))
        rot = rotator(p.get("RelativeRotation"))
    else:
        # no Landscape actor in map.json (FR-Mars): the transform the dump stored beside the components (landscape.json rootLoc / rootScale; no rotation is stored there)
        rl, rs = ls.get("rootLoc"), ls.get("rootScale")
        if not (isinstance(rl, list) and isinstance(rs, list) and len(rl) == 3 and len(rs) == 3 and all(num(v) for v in rl + rs)):
            raise Unreadable("landscape components but no Landscape actor and no rootLoc/rootScale")
        loc, sc = [float(v) for v in rl], [float(v) for v in rs]
    out = []
    for c in comps:
        w, h, g = read_png16(os.path.join(mapdir, "bundle", c["file"]))
        bx, by = c.get("bx"), c.get("by")
        if not (num(bx) and num(by)):
            raise Unreadable("landscape component without base")
        for j in range(h):
            for i in range(w):
                q = rot_vec(rot[0], rot[1], rot[2], [(bx + i) * sc[0], (by + j) * sc[1], (g[j][i] - 32768) / 128.0 * sc[2]])
                out.append((loc[0] + q[0], loc[1] + q[1], loc[2] + q[2]))
    return out, len(comps), min(sc[0], sc[1])


def norm_mesh_path(p):
    """Asset paths of the dump come as /Game/.../Name or UnrealTournament/Content/.../Name.2 (cooked reference): one form."""
    p = p or ""
    if p.startswith("UnrealTournament/Content/"):
        p = "/Game/" + p[len("UnrealTournament/Content/"):]
    i = p.rfind(".")
    if i > p.rfind("/") and p[i + 1:].isdigit():
        p = p[:i]
    return p


def mesh_bounds_index(mapdir):
    """{target asset path: (mn, mx)} of the meshes whose geometry is in the bundle (author-made meshes; stock game meshes are not)."""
    out = {}
    d = os.path.join(mapdir, "bundle", "meshes")
    try:
        names = sorted(os.listdir(d))
    except OSError:
        return out
    for fn in names:
        if not fn.endswith(".json"):
            continue
        try:
            with open(os.path.join(d, fn), encoding="utf-8") as f:
                j = json.load(f)
            P = j.get("positions") or []
            if j.get("target") and len(P) >= 3:
                out[norm_mesh_path(j["target"])] = ([min(q[i] for q in P) for i in range(3)], [max(q[i] for q in P) for i in range(3)])
        except (OSError, ValueError, TypeError, IndexError):
            continue
    return out


def box_top(bounds, scale, rot, loc):
    """Highest world z of a mesh whose local AABB is `bounds`, with scale, rotation, location."""
    mn, mx = bounds
    top = -1e30
    for cx in (mn[0], mx[0]):
        for cy in (mn[1], mx[1]):
            for cz in (mn[2], mx[2]):
                q = rot_vec(rot[0], rot[1], rot[2], [cx * scale[0], cy * scale[1], cz * scale[2]])
                top = max(top, q[2] + loc[2])
    return top


def terrain_reach(land, step, seeds):
    """Set of grid keys of the landscape a walker reaches from the seed points: climbs of at most 45 degrees, any drop (walking off an edge)."""
    G = {(round(x / step), round(y / step)): z for x, y, z in land}
    seen, todo = set(), []
    for x, y, f in seeds:
        c = (round(x / step), round(y / step))
        if c in G and abs(G[c] - f) < 150 and c not in seen:
            seen.add(c)
            todo.append(c)
    while todo:
        c = todo.pop()
        z = G[c]
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                n = (c[0] + dx, c[1] + dy)
                if n in G and n not in seen and G[n] - z <= math.hypot(dx, dy) * step:
                    seen.add(n)
                    todo.append(n)
    return G, seen


# ---------------------------------------------------------------- the check
def check(mapdir, ours, author_override="auto"):
    """-> dict(verdict OK/FAIL, details str, hits [(kind, x, y, centre z)], ...)"""
    res = {"hits": [], "notes": [], "reasons": []}
    try:
        mj = load_json(os.path.join(mapdir, "mapsrc", "map.json"))
        actors = mj.get("actors")
        if not isinstance(actors, list) or not actors:
            raise Unreadable("map.json has no actors")
        a_kz = author_killz(actors)
        res["author"] = a_kz
        A = DEFAULT_KILLZ if a_kz is None else a_kz
        if ours is None or not num(ours):
            raise Unreadable("no kill height measured for this pak")
        K = float(ours)
        res["ours"] = K
        if K <= A:
            res["verdict"], res["details"] = "OK", "author=%s ours=%.1f band=empty (ours is not above the author's)" % (
                "none" if a_kz is None else "%.1f" % a_kz, K)
            return res
        bsp = load_json(os.path.join(mapdir, "bundle", "level", "bsp.json.gz"), gz=True)
        nav = load_json(os.path.join(mapdir, "bundle", "level", "nav.json.gz"), gz=True)
        # author's kill volumes
        boxes = []
        for a in actors:
            if "KillZVolume" in short(a.get("class")):
                b = volume_box(a)
                if b:
                    boxes.append(b)
        res["kill_volumes"] = len(boxes)

        def in_band(c):
            return A <= c < K

        cand = []     # (kind, x, y, centre, stray-relevant)
        # actors: starts, objectives, pickups, teleporters, lifts ...
        play = []     # (x, y, floor) of starts + objectives + nodes
        unread_actors = 0
        actors_pts = []
        for a in actors:
            n = short(a.get("class"))
            kind = ("start" if any(k in n for k in START_WORDS) else
                    "object" if any(k in n for k in OBJECT_WORDS) else
                    "pickup" if any(k in n for k in PICKUP_WORDS) else None)
            if not kind or "Volume" in n:
                continue
            try:
                x, y, z = actor_location(a)
            except Unreadable:
                unread_actors += 1
                continue
            origin = (x == 0 and y == 0 and z == 0)
            c = z if kind == "start" else z + CROUCH_HALF
            actors_pts.append((kind, a.get("name") or n, x, y, z, c, origin))
            if kind in ("start", "object"):
                play.append((x, y, c - CROUCH_HALF if kind == "object" else z - 92.0))
        nodes = nav_nodes(nav)
        if not nodes:
            raise Unreadable("no path nodes (JumpStart/JumpEnd) in nav.json.gz")
        for x, y, f in nodes:
            play.append((x, y, f))
        if not any(k == "start" for k, *_ in actors_pts):
            raise Unreadable("no player start readable")
        ref_low = min(p[2] for p in play)
        res["ref_low"] = ref_low
        px, py = [q[0] for q in play], [q[1] for q in play]
        box = (min(px) - 500, max(px) + 500, min(py) - 500, max(py) + 500)

        def in_box(x, y):
            return box[0] <= x <= box[1] and box[2] <= y <= box[3]
        unsure_out = []   # bsp / mesh floors in the band outside the play box: no path node, start or objective near

        def stray(x, y):
            return not any((x - p[0]) ** 2 + (y - p[1]) ** 2 <= STRAY_RADIUS ** 2 for p in play)
        for kind, nm, x, y, z, c, origin in actors_pts:
            if in_band(c) and not in_kill_box(x, y, c - CROUCH_HALF, boxes):
                tag = kind + ("(stray)" if (kind == "pickup" and (stray(x, y) or origin)) else "") + ":" + nm
                res["hits"].append((tag, x, y, c))
        if unread_actors:
            res["notes"].append("actors_without_location=%d" % unread_actors)
        for x, y, f in nodes:
            c = f + CROUCH_HALF
            if in_band(c) and not in_kill_box(x, y, f, boxes):
                res["hits"].append(("node", x, y, c))
        ignored_far = 0
        bsp_up, bsp_down = bsp_floors_split(bsp)
        for src, tagname in ((bsp_up, "bsp"), (bsp_down, "bsp_down")):
            for x, y, z in src:
                c = z + CROUCH_HALF
                if not in_band(c) or in_kill_box(x, y, z, boxes):
                    continue
                if z < ref_low - BSP_REACH:
                    ignored_far += 1
                    continue
                if tagname == "bsp_down":     # winding says floor, solid/empty is not provable from the export: a reviewer decides (UNSURE, never FAIL)
                    unsure_out.append(("bsp_down(solid_empty_not_provable%s)" % ("" if in_box(x, y) else ",outside_play_box"), x, y, c))
                else:
                    (res["hits"] if in_box(x, y) else unsure_out).append(("bsp" if in_box(x, y) else "bsp(outside_play_box)", x, y, c))
        land, ncomp, lstep = landscape_samples(mapdir, actors)
        unsure_land = []
        if land:
            G, seen = terrain_reach(land, lstep, play)
            done = set()
            for x, y, z in land:
                c = z + CROUCH_HALF
                key = (round(x / lstep), round(y / lstep))
                if not in_band(c) or key in done or in_kill_box(x, y, z, boxes):
                    continue
                done.add(key)
                if z < ref_low - BSP_REACH:
                    ignored_far += 1
                elif key in seen and in_box(x, y):
                    res["hits"].append(("landscape", x, y, c))
                else:
                    unsure_land.append(("landscape(%s)" % ("outside_play_box" if not in_box(x, y) else "no_terrain_walk"), x, y, c))
        res["unsure_land"] = unsure_land
        # volumes
        for a in actors:
            n = short(a.get("class"))
            if not is_liquid_type(n):
                continue
            b = volume_box(a)
            if b is None:
                raise Unreadable("liquid volume %s has no box" % (a.get("name") or n))
            if b[1][2] > A and b[0][2] + SWIM_R < K:
                res["hits"].append(("volume:%s" % (a.get("name") or n), (b[0][0] + b[1][0]) / 2, (b[0][1] + b[1][1]) / 2, b[0][2] + SWIM_R))
        # static meshes
        unmeasured = []
        mb = mesh_bounds_index(mapdir)
        for a in actors:
            if not str(a.get("class", "")).endswith(".StaticMeshActor"):
                continue
            comps = [s for s in walk_subs(a) if str(s.get("class", "")).endswith("StaticMeshComponent")]
            if not comps:
                continue
            p = comps[0].get("props") or {}
            bi = p.get("BodyInstance") or {}
            if "NoCollision" in str(bi.get("CollisionEnabled", "")) or bi.get("CollisionProfileName") == "NoCollision":
                continue
            ms = (p.get("StaticMesh") or {}).get("$path") or ""
            try:
                x, y, z = vec(p.get("RelativeLocation"), (0, 0, 0))
                sc = vec(p.get("RelativeScale3D"), (1, 1, 1))
                rt = rotator(p.get("RelativeRotation"))
            except Unreadable:
                unmeasured.append((a.get("name"), 0, 0, 0))
                continue
            shape = SHAPES.get(ms.rsplit("/", 1)[-1]) if ms.startswith("/Engine/BasicShapes/") else None
            bnd = ([-shape[0], -shape[1], -shape[2]], [shape[0], shape[1], shape[2]]) if shape else mb.get(norm_mesh_path(ms))
            if bnd:
                top = box_top(bnd, sc, rt, (x, y, z))
                c = top + CROUCH_HALF
                if in_band(c) and not in_kill_box(x, y, top, boxes):
                    if top < ref_low - BSP_REACH:
                        ignored_far += 1
                    else:
                        (res["hits"] if in_box(x, y) else unsure_out).append(("mesh:%s" % a.get("name") + ("" if in_box(x, y) else "(outside_play_box)"), x, y, c))
            elif in_band(z + CROUCH_HALF) and z >= ref_low - BSP_REACH:
                unmeasured.append((a.get("name"), x, y, z))
        # an unmeasured mesh with solid ground above it (landscape sample or BSP floor above the kill height within COVER_R
        # horizontally) lies under the floor: a pawn cannot fall onto it
        cover = {}
        for x, y, z in land:
            if z + CROUCH_HALF >= K:
                cover.setdefault((round(x / 300), round(y / 300)), []).append((x, y))
        for x, y, z in bsp_up + bsp_down:
            if z + CROUCH_HALF >= K:
                cover.setdefault((round(x / 300), round(y / 300)), []).append((x, y))

        def covered(x, y):
            cx, cy = round(x / 300), round(y / 300)
            return any((x - q[0]) ** 2 + (y - q[1]) ** 2 <= COVER_R ** 2
                       for i in (-1, 0, 1) for j in (-1, 0, 1) for q in cover.get((cx + i, cy + j), ()))
        unsure_mesh = [u for u in unmeasured if in_box(u[1], u[2]) and not covered(u[1], u[2])]
        res["mesh_covered"] = sum(1 for u in unmeasured if in_box(u[1], u[2]) and covered(u[1], u[2]))
        res["mesh_unmeasured"] = unmeasured
        res["unsure_mesh"] = unsure_mesh
        res["ignored_far"] = ignored_far
        res["landscape_comps"] = ncomp
        res["unsure"] = unsure_mesh + unsure_land + unsure_out
    except Unreadable as e:
        res["verdict"], res["details"] = "FAIL", "UNREADABLE %s" % e
        return res
    except (KeyError, TypeError, ValueError, IndexError, AttributeError) as e:
        res["verdict"], res["details"] = "FAIL", "UNREADABLE %s: %s" % (type(e).__name__, e)
        return res
    hits = sorted(res["hits"], key=lambda h: h[3])
    res["hits"] = hits
    kinds = {}
    for h in hits:
        kinds[h[0].split(":")[0]] = kinds.get(h[0].split(":")[0], 0) + 1
    base = "author=%s ours=%.1f band=%.0f lowest_play=%.0f kill_volumes=%d ignored_far=%d mesh_unmeasured=%d mesh_covered=%d%s" % (
        "none" if a_kz is None else "%.1f" % a_kz, K, K - A if a_kz is not None else -1, ref_low, len(boxes),
        res.get("ignored_far", 0), len(unmeasured), res.get("mesh_covered", 0), (" " + " ".join(res["notes"])) if res["notes"] else "")
    if hits:
        first = "; ".join("%s@(%.0f,%.0f,%.0f)" % (h[0], h[1], h[2], h[3]) for h in hits[:4])
        res["verdict"] = "FAIL"
        hx, hy = [h[1] for h in hits], [h[2] for h in hits]
        px, py = [q[0] for q in play], [q[1] for q in play]
        res["details"] = "hits=%d (%s) first=%s hit_xy=%.0f..%.0f,%.0f..%.0f play_xy=%.0f..%.0f,%.0f..%.0f %s" % (
            len(hits), ",".join("%s=%d" % kv for kv in sorted(kinds.items())), first,
            min(hx), max(hx), min(hy), max(hy), min(px), max(px), min(py), max(py), base)
    elif res["unsure"]:
        res["verdict"] = "UNSURE"
        u = res["unsure"]
        res["details"] = "unsure=%d (mesh_with_collision_unknown_geometry_in_play_box=%d, landscape=%d, bsp_or_mesh_outside_play_box=%d, bsp_down_solid_empty_not_provable=%d) first=%s %s" % (
            len(u), len(unsure_mesh), len(unsure_land), sum(1 for q in unsure_out if not q[0].startswith("bsp_down")), sum(1 for q in unsure_out if q[0].startswith("bsp_down")), "; ".join(_unsure_text(q, nodes) for q in u[:4]), base)
    else:
        res["verdict"], res["details"] = "OK", base
    if unmeasured and res["verdict"] != "UNSURE":
        res["details"] += " first_unmeasured=" + "; ".join("%s@(%.0f,%.0f,%.0f)" % u for u in unmeasured[:3])
    return res


def _unsure_text(q, nodes):
    """one unsure entry; a down-facing BSP candidate also names the nearest path node (horizontal distance, height of the pawn centre above it); room above is at least a crouched pawn by construction"""
    t = "%s@(%.0f,%.0f,%.0f)" % (q[0], q[1], q[2], q[3])
    if q[0].startswith("bsp_down") and nodes:
        n = min(nodes, key=lambda p: (p[0] - q[1]) ** 2 + (p[1] - q[2]) ** 2)
        t += "[nearest_path_node %.0f away, dz %+.0f, room_above>=%d]" % (math.hypot(n[0] - q[1], n[1] - q[2]), n[2] + CROUCH_HALF - q[3], 2 * CROUCH_HALF)
    return t


# ---------------------------------------------------------------- inputs: pak sha, measured kill height
def pak_shas(batch):
    """{map: sha256} of auto/release/linux.tsv (the paks that are published)."""
    out = {}
    p = os.path.join(batch, "auto", "release", "linux.tsv")
    for l in open(p, encoding="utf-8", errors="replace"):
        g = l.rstrip("\n").split("\t")
        if len(g) >= 2 and g[0].endswith(".pak"):
            m = g[0][:-len(".pak")]
            for suf in ("-LinuxNoEditor", "-Recovered"):
                if m.endswith(suf):
                    m = m[:-len(suf)]
            if m.endswith("-Recovered"):
                m = m[:-len("-Recovered")]
            out[m] = g[1]
    return out


def last_pak_sha(batch, m):
    """Newest sha256 of the map's linux pak in auto/build.done.tsv (maps that are not in release/linux.tsv yet)."""
    sha = None
    try:
        for l in open(os.path.join(batch, "auto", "build.done.tsv"), encoding="utf-8", errors="replace"):
            g = l.rstrip("\n").split("\t")
            if len(g) >= 8 and g[1] == m and len(g[7]) == 64:
                sha = g[7]
    except OSError:
        pass
    if sha is None:                                   # the newest bot-test row of the map
        try:
            rows = [l.rstrip("\n").split("\t") for l in open(os.path.join(batch, "headless.tsv"), encoding="utf-8", errors="replace")]
            im, isha = rows[0].index("map"), rows[0].index("sha256")
            for g in rows[1:]:
                if len(g) > isha and g[im] == m and len(g[isha]) == 64:
                    sha = g[isha]
        except (OSError, ValueError, IndexError):
            pass
    return sha


def measured_killz(batch, m, sha):
    """killz column of the bot-test rows of exactly this pak (headless.tsv and the rows pulled from the other hosts)."""
    v = None
    for fn in ("headless.tsv", os.path.join("auto", "pull", "remote_headless.tsv")):
        try:
            rows = [l.rstrip("\n").split("\t") for l in open(os.path.join(batch, fn), encoding="utf-8", errors="replace")]
            h = rows[0]
            im, isha, ik = h.index("map"), h.index("sha256"), h.index("killz")
        except (OSError, ValueError, IndexError):
            continue
        for g in rows[1:]:
            if len(g) > ik and g[im] == m and g[isha] == sha:
                try:
                    v = float(g[ik])
                except ValueError:
                    pass
    return v


def run_map(src, batch, m, sha=None, ours=None):
    sha = sha or (pak_shas(batch).get(m) or last_pak_sha(batch, m) if batch else None)
    if not sha:
        return "FAIL", "KILLZ-REACH FAIL\t%s\t-\tUNREADABLE no pak sha256 for the map" % m
    if ours is None and batch:
        ours = measured_killz(batch, m, sha)
    r = check(os.path.join(src, m), ours)
    if r["verdict"] == "OK":
        return "OK", "%s\t%s\tKILLZ-REACH OK %s" % (m, sha, r["details"])
    if r["verdict"] == "UNSURE":
        return "UNSURE", "KILLZ-REACH UNSURE\t%s\t%s\t%s" % (m, sha, r["details"])
    return "FAIL", "KILLZ-REACH FAIL\t%s\t%s\t%s" % (m, sha, r["details"])


def gate(src, batch, m, sha, killz_ok_text="", ours=None):
    """The release gate for one pak: -> (accepted, note or reason, line).
    OK for exactly this sha256 = accepted (line = the killz_ok.tsv line: Map TAB sha256 TAB KILLZ-REACH OK ...).
    FAIL / UNSURE / unreadable = refused, unless killz_ok.tsv (text given) has a reviewed line for exactly this map and sha256 whose reason
    starts with "KILLZ-REACH ACCEPTED" (who checked, date, proof)."""
    try:
        verdict, line = run_map(src, batch, m, sha, ours)
    except Exception as e:                           # never an exception as a silent OK
        verdict, line = "FAIL", "KILLZ-REACH FAIL\t%s\t%s\tUNREADABLE %s: %s" % (m, sha, type(e).__name__, e)
    if verdict == "OK":
        return True, "killz-reach OK", line
    for l in killz_ok_text.splitlines():
        g = l.split("\t")
        if len(g) > 2 and g[0] == m and g[1] == sha and g[2].startswith("KILLZ-REACH ACCEPTED"):
            return True, "killz-reach %s accepted by a reviewed line (killz_ok.tsv)" % verdict, line
    return False, "killz-reach: " + line.replace("\t", " ")[:400], line


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("maps", nargs="*")
    ap.add_argument("--src", required=True, help="directory holding <Map>/mapsrc and <Map>/bundle")
    ap.add_argument("--batch", help="batch59 work dir: headless.tsv, auto/release/linux.tsv")
    ap.add_argument("--release", action="store_true", help="every map of auto/release/linux.tsv")
    ap.add_argument("--sha")
    ap.add_argument("--ours", type=float)
    a = ap.parse_args(argv)
    maps = list(a.maps)
    if a.release:
        maps += sorted(pak_shas(a.batch))
    if not maps:
        ap.error("no maps")
    rc = 0
    for m in maps:
        try:
            v, line = run_map(a.src, a.batch, m, a.sha, a.ours)
        except Exception as e:                       # never an exception as a silent OK
            v, line = "FAIL", "KILLZ-REACH FAIL\t%s\t-\tUNREADABLE %s: %s" % (m, type(e).__name__, e)
        print(line)
        sys.stdout.flush()
        rc |= (v != "OK")
    return rc


if __name__ == "__main__":
    sys.exit(main())
