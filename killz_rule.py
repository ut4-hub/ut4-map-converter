"""killz_rule.py -- the world-KillZ decision of auto_killz.py, pure Python (no `unreal`): testable and usable offline.

CURRENT RULE (2026-12-26): author_killz() + decide_author() below.  The author's KillZ (actors dump, else mapsrc/map.json) is set exactly;
none of the two readable = KillZUnreadable (the step fails); readable and the author has none = ENGINE_DEFAULT_KILLZ.  "Lowest floor - 120" was added in
5c1326f so a pawn falling through a BSP seam would not snag on a BSP underside above a far-away default kill plane; it is gone (it replaced author values
and cut off floors and water).  decide() / decide_old() / the numbered rules below are the superseded rule, kept for the recorded tests.

Rule (2026-12-25, coordinator's decision after FR-CastleRush / FR-Ceres killed swimmers):
  1. The source map's own KillZ wins when the source has one.  "Has one" = the WorldSettings export of the actor dump
     (<Map>-actors.json) carries a `KillZ` property.  The dump holds only properties that differ from the class default,
     so a map whose KillZ is the engine default (far below: no usable kill plane) has no such property.
  2. Otherwise (the case the leg was written for: no usable kill plane, a pawn that drops through a collision seam must
     respawn instead of wedging under the map): KillZ = lowest walkable reference - margin, AND never above
     (bottom of the lowest liquid / pain / physics volume) - liquid margin.  Those volumes are playable space down to
     their floor; the old rule ignored them and killed swimmers.
  3. (2026-12-25, FR-Ashes01 / FR-MiddlePoint / FR-CastleRush) pickups and starts are not the lowest places a player
     walks: the walkable reference is the lowest of them, of the author's own path node positions (JumpStart / JumpEnd in
     the dump, about 10 uu above their floor) and of the walkable BSP floors at most BSP_REACH below those two.
check() is the build guard: KILLZ-CHECK FAIL when a computed KillZ lies above a floor a player stands on, also crouched.
KillZVolumes and UTGameVolumes are not playable-space evidence and do not move KillZ.

Offline: python3 killz_rule.py <Map-actors.json> [lowest_floor_z [margin]]
"""
import json, math, sys

# PhysicsVolume classes a pawn can be inside and alive (swim, wade, take damage over time, low gravity ...)
LIQUID_TYPES = {"UTWaterVolume", "UTPainVolume", "PainCausingVolume", "PhysicsVolume", "WaterVolume",
                "UTBoxWaterVolume", "UTLavaVolume", "LavaVolume"}
NOT_PLAYABLE = ("KillZ", "UTGameVolume", "DefaultPhysicsVolume")
LIQUID_WORDS = ("water", "pain", "lava", "liquid", "slime", "physicsvolume")


def is_liquid_type(t):
    """Volume class name -> True when it is playable liquid/pain/physics space."""
    t = t or ""
    if any(k in t for k in NOT_PLAYABLE):
        return False
    if t in LIQUID_TYPES:
        return True
    tl = t.lower()
    return "volume" in tl and any(k in tl for k in LIQUID_WORDS)


def _ref(exports, r):
    if not isinstance(r, dict):
        return None
    try:
        i = int((r.get("ObjectPath") or "").rsplit(".", 1)[1])
    except Exception:
        return None
    return exports[i] if 0 <= i < len(exports) else None


def _rot(pitch, yaw, roll, v):
    """FRotator(pitch, yaw, roll) applied to v (FRotationMatrix axes; the idea of verify59 vols2.py)."""
    if not (pitch or yaw or roll):
        return list(v)
    p, y, r = math.radians(pitch), math.radians(yaw), math.radians(roll)
    cp, sp, cy, sy, cr, sr = math.cos(p), math.sin(p), math.cos(y), math.sin(y), math.cos(r), math.sin(r)
    ax = (cp * cy, cp * sy, sp)
    ay = (sr * sp * cy - cr * sy, sr * sp * sy + cr * cy, -sr * cp)
    az = (-(cr * sp * cy + sr * sy), cy * sr - cr * sp * sy, cr * cp)
    return [v[0] * ax[i] + v[1] * ay[i] + v[2] * az[i] for i in range(3)]


def volume_box(exports, e):
    """World AABB (mn, mx) of a volume export from its cooked brush hull, with scale + rotation; None without a hull."""
    bp = (_ref(exports, (e.get("Properties") or {}).get("BrushComponent")) or {}).get("Properties") or {}
    L = bp.get("RelativeLocation") or {}
    S = bp.get("RelativeScale3D") or {}
    R = bp.get("RelativeRotation") or {}
    l = [L.get(k, 0.0) for k in "XYZ"]
    s = [S.get(k, 1.0) for k in "XYZ"]
    bs = _ref(exports, bp.get("BrushBodySetup")) or {}
    pts = []
    for ce in ((bs.get("Properties") or {}).get("AggGeom") or {}).get("ConvexElems") or []:
        for v in ce.get("VertexData") or []:
            q = _rot(R.get("Pitch", 0.0), R.get("Yaw", 0.0), R.get("Roll", 0.0),
                     [float(v.get(k, 0)) * s[i] for i, k in enumerate("XYZ")])
            q = [q[i] + l[i] for i in range(3)]
            if all(math.isfinite(c) for c in q):
                pts.append(q)
    if len(pts) < 4:
        return None
    return ([min(p[i] for p in pts) for i in range(3)], [max(p[i] for p in pts) for i in range(3)])


def dump_volumes(exports):
    """Every *Volume actor of the dump that is liquid/pain/physics or a KillZVolume:
    [{type, name, liquid, zmin, zmax}] (zmin/zmax None when the dump has no hull for it)."""
    out = []
    for e in exports:
        t = e.get("Type") or ""
        liquid = is_liquid_type(t)
        if not (liquid or "KillZVolume" in t):
            continue
        bb = volume_box(exports, e)
        out.append({"type": t, "name": e.get("Name"), "liquid": liquid,
                    "zmin": bb[0][2] if bb else None, "zmax": bb[1][2] if bb else None})
    return out


def source_killz(exports):
    """The source's own KillZ: (value, True) when the WorldSettings export carries the property, else (None, False)."""
    for e in exports:
        if (e.get("Type") or "").endswith("WorldSettings") and e.get("Outer") == "PersistentLevel":
            v = (e.get("Properties") or {}).get("KillZ")
            if isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v):
                return float(v), True
            return None, False
    return None, False


NODE_LIFT = 10.0       # a path node position lies this far above its floor
CROUCH_HALF = 69.0     # UTCharacterMovement CrouchedHalfHeight: the pawn centre is never lower than this above its floor
BSP_REACH = 3000.0     # BSP floors further below the lowest node / pickup are sky shells and backdrops
BSP_MIN_AREA = 1.0e4   # uu2


def path_node_floors(exports):
    """[(x, y, floor z)] of every distinct JumpStart / JumpEnd position in the dump."""
    out = set()
    stack = [e.get("Properties") for e in exports if "JumpStart" in json.dumps(e.get("Properties") or {})] if exports else []
    while stack:
        o = stack.pop()
        if isinstance(o, dict):
            for k in ("JumpStart", "JumpEnd"):
                v = o.get(k)
                if isinstance(v, dict) and all(isinstance(v.get(c), (int, float)) and math.isfinite(v[c]) for c in "XYZ") and any(v[c] for c in "XYZ"):
                    out.add((round(v["X"]), round(v["Y"]), round(v["Z"] - NODE_LIFT)))
            stack.extend(v for v in o.values() if isinstance(v, (dict, list)))
        elif isinstance(o, list):
            stack.extend(v for v in o if isinstance(v, (dict, list)))
    return sorted(out, key=lambda q: q[2])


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


def bsp_floors(exports):
    """[(x, y, z)] of the upward faces (normal z > 0.7, area >= BSP_MIN_AREA) of the level model (its biggest Model), plus the solid DOWN-facing, nearly horizontal ones that can carry a
    pawn (down_floor_hits: a slab whose top face winds downward, FR-Farage)."""
    ms = [e for e in exports if e.get("Type") == "Model" and (e.get("VertexBuffer") or {}).get("Vertices")]
    if not ms:
        return []
    wm = max(ms, key=lambda e: len(e["VertexBuffer"]["Vertices"]))
    V, surfs = wm["VertexBuffer"]["Vertices"], wm.get("Surfs") or []
    out, off, faces = [], 0, []
    for nd in wm.get("Nodes") or []:
        n = nd["NumVertices"]
        nz = (nd.get("Plane") or {}).get("Z", 0.0)
        if n >= 3 and abs(nz) > 0.7:
            P = [V[off + i]["Position"] for i in range(n)]
            if nz > 0.7:
                a = abs(sum(P[i]["X"] * P[(i + 1) % n]["Y"] - P[(i + 1) % n]["X"] * P[i]["Y"] for i in range(n))) / 2
                z = min(p["Z"] for p in P)
                if a >= BSP_MIN_AREA and math.isfinite(z):
                    out.append((round(sum(p["X"] for p in P) / n), round(sum(p["Y"] for p in P) / n), z))
            si = nd.get("iSurf", -1)
            if not (0 <= si < len(surfs) and int(surfs[si].get("PolyFlags", 0) or 0) & PF_NOTSOLID) and all(math.isfinite(p["Z"]) for p in P):
                faces.append(([(p["X"], p["Y"], p["Z"]) for p in P], nz))
        off += n
    out += down_floor_hits(faces)
    return sorted(out, key=lambda q: q[2])


def walkable_min(floor_min, nodes=(), floors=()):
    """-> (lowest walkable z or None, "actor" | "node" | "bsp")."""
    c = ([(floor_min, "actor")] if floor_min is not None else []) + ([(nodes[0][2], "node")] if nodes else [])
    if not c:
        return (floors[0][2], "bsp") if floors else (None, "")
    low = min(c)
    f = [q for q in floors if q[2] >= low[0] - BSP_REACH]
    return min(low, (f[0][2], "bsp")) if f else low


def kill_boxes(exports):
    """World boxes of the author's own KillZVolumes."""
    return [b for b in (volume_box(exports, e) for e in exports if "KillZVolume" in (e.get("Type") or "")) if b]


def in_kill_box(q, boxes):
    """A pawn standing at floor point q touches one of the author's kill volumes (capsule radius 40, height 216)."""
    return any(b[0][0] - 40 <= q[0] <= b[1][0] + 40 and b[0][1] - 40 <= q[1] <= b[1][1] + 40
               and b[0][2] - 216 <= q[2] <= b[1][2] for b in boxes)


def check(kill_z, authored, nodes=(), floor_min=None, boxes=()):
    """The guard line.  A player standing or crouched on an author path node (or at the lowest start / pickup / objective)
    must live; nodes inside the author's own KillZVolumes do not count.  It fails for an authored value too (then the map
    needs a reviewed line in batch59/killz_ok.tsv)."""
    bad = [q for q in nodes if q[2] + CROUCH_HALF < kill_z]
    free = [q for q in bad if not in_kill_box(q, boxes)]
    low = floor_min is not None and floor_min + CROUCH_HALF < kill_z
    d = "killz=%.1f source=%s nodes=%d below=%d in_author_kill_volume=%d" % (kill_z, "yes" if authored else "no", len(nodes), len(free), len(bad) - len(free))
    if not free and not low:
        return "KILLZ-CHECK OK " + d
    return "KILLZ-CHECK FAIL %s first=%s%s" % (d, free[0] if free else "-", " lowest start/pickup/objective dies" if low else "")


ENGINE_DEFAULT_KILLZ = -1048575.0   # AWorldSettings::KillZ default (-HALF_WORLD_MAX1): no kill plane, a falling pawn is not cut off


class KillZUnreadable(Exception):
    """Neither the actor dump nor map.json could tell the author's kill height: the step fails, nothing is guessed."""


def _is_num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def dump_killz(exports):
    """KillZ of the WorldSettings export of the actor dump (<Map>-actors.json): float, or None when the property is absent
    (the dump holds only properties that differ from the class default).  No WorldSettings export = unreadable."""
    if not isinstance(exports, list):
        raise KillZUnreadable("actor dump is not a list")
    for e in exports:
        if isinstance(e, dict) and (e.get("Type") or "").endswith("WorldSettings") and e.get("Outer") == "PersistentLevel":
            v = (e.get("Properties") or {}).get("KillZ")
            if v is None:
                return None
            if not _is_num(v):
                raise KillZUnreadable("actor dump: KillZ is not a number (%r)" % (v,))
            return float(v)
    raise KillZUnreadable("actor dump has no WorldSettings export")


def map_json_killz(mj):
    """KillZ of the WorldSettings actor of mapsrc/map.json: float, or None when absent.  No WorldSettings actor = unreadable."""
    actors = mj.get("actors") if isinstance(mj, dict) else None
    if not isinstance(actors, list):
        raise KillZUnreadable("map.json has no actors list")
    for a in actors:
        if isinstance(a, dict) and str(a.get("class", "")).rsplit(".", 1)[-1].endswith("WorldSettings"):
            v = (a.get("props") or {}).get("KillZ")
            if v is None:
                return None
            if not _is_num(v):
                raise KillZUnreadable("map.json: KillZ is not a number (%r)" % (v,))
            return float(v)
    raise KillZUnreadable("map.json has no WorldSettings actor")


def author_killz(exports=None, map_json=None):
    """The author's own kill height.  exports = the parsed actor dump (None = missing), map_json = the parsed mapsrc/map.json
    (None = missing).  -> (value or None, source text, [notes]).  The dump is read first; when it is missing or unreadable, map.json.
    A value found in either one is the answer.  Value None with a readable source = the author has none (engine default).
    Raises KillZUnreadable when neither source can be read."""
    errs, notes, vals, readable = [], [], [], []
    for name, fn, arg in (("actors.json", dump_killz, exports), ("map.json", map_json_killz, map_json)):
        if arg is None:
            errs.append("%s missing" % name)
            continue
        try:
            v = fn(arg)
        except KillZUnreadable as ex:
            errs.append("%s unreadable: %s" % (name, ex))
            continue
        readable.append(name)
        if v is not None:
            vals.append((v, name))
    if not readable:
        raise KillZUnreadable("kill height of the author unknown: " + "; ".join(errs))
    if vals:
        if len(vals) > 1 and abs(vals[0][0] - vals[1][0]) > 1e-3:
            notes.append("actors.json KillZ %.1f and map.json KillZ %.1f differ: actors.json is used" % (vals[0][0], vals[1][0]))
        return vals[0][0], vals[0][1], notes
    return None, "+".join(readable), notes


def decide_author(author):
    """Author's value = exactly that; none = the engine default (not 'lowest floor - margin': see decide_old).
    -> (kill_z, reason)"""
    if author is not None:
        return float(author), "author"
    return ENGINE_DEFAULT_KILLZ, "engine-default"


# ---- maps WITHOUT an author value: keep today's value only when nothing walkable lies at or below it -------------------------
PF_NOTSOLID = 0x8
SWIM_R = 34.0          # a swimmer's centre is at least this far above a liquid volume's bottom


def model_faces(model):
    """[(zmin, zmax, area, normal z, not_solid)] of the faces of one Model (actor dump export or bsp.json.gz object data)."""
    V = (model.get("VertexBuffer") or {}).get("Vertices") or []
    surfs = model.get("Surfs") or []
    out, off = [], 0
    for nd in model.get("Nodes") or []:
        n = nd["NumVertices"]
        at = nd.get("iVertexIndex", off)
        off += n
        if n < 3 or at < 0 or at + n > len(V):
            continue
        P = [V[at + i]["Position"] for i in range(n)]
        area = abs(sum(P[i]["X"] * P[(i + 1) % n]["Y"] - P[(i + 1) % n]["X"] * P[i]["Y"] for i in range(n))) / 2
        zs = [p["Z"] for p in P]
        si = nd.get("iSurf", -1)
        ns = 0 <= si < len(surfs) and bool(int(surfs[si].get("PolyFlags", 0) or 0) & PF_NOTSOLID)
        if all(math.isfinite(z) for z in zs):
            out.append((min(zs), max(zs), area, (nd.get("Plane") or {}).get("Z", 0.0), ns))
    return out


def dump_bsp_faces(exports):
    """Faces of the level model (the Model export with the most vertices) of the actor dump; [] when the dump has none."""
    ms = [e for e in exports if isinstance(e, dict) and e.get("Type") == "Model" and (e.get("VertexBuffer") or {}).get("Vertices")]
    return model_faces(max(ms, key=lambda e: len(e["VertexBuffer"]["Vertices"]))) if ms else []


def bsp_json_faces(bsp):
    """Faces of the level model of bundle/level/bsp.json.gz (parsed); [] when it has none."""
    ms = [o["data"] for o in (bsp.get("objects") or []) if str(o.get("class", "")).endswith(".Model")
          and (o.get("data") or {}).get("VertexBuffer", {}).get("Vertices")]
    return model_faces(max(ms, key=lambda d: len(d["Nodes"]))) if ms else []


def known_floor_list(actor_zs=(), nodes=(), floors=()):
    """Every known walkable floor z: starts / pickups / bases, path nodes and BSP floors; BSP floors further than BSP_REACH below the lowest start / pickup / node
    are sky shells and backdrops (as in walkable_min) and do not count."""
    ref = [z for z in actor_zs if z is not None and math.isfinite(z)] + [q[2] for q in nodes]
    out = list(ref)
    if ref:
        lo = min(ref)
        out += [q[2] for q in floors if q[2] >= lo - BSP_REACH]
    else:
        out += [q[2] for q in floors]
    return out


def decide_final(author, stored=None, floor_ref=None, volumes=(), margin=120.0, liquid_margin=None, known_floors=(), reach=None):
    """THE rule (2026-12-26, main's decision, as the coordinator put it).  -> (kill_z, source, reason, notes); source is "author", "kept" or "engine-default".
    1. The author's KillZ (actors dump / map.json): exactly that.
    2. No author value: TODAY'S value is kept.  Today's value = `stored`, the KillZ in the level at the start of this step (a repair / rebuild of a level that
       already has one; read BEFORE any leg overwrites it); without it (a first build, stored=None) the value the old rule gives (decide(): lowest walkable
       floor - margin, below every liquid / pain volume bottom - margin).  It is kept only when no known walkable floor (known_floors: BSP floors, path nodes,
       starts, pickups ...), no water (a swimmer's centre is SWIM_R above a volume bottom) lies at or below it and reach(kz) (KILLZ-REACH: landscape, meshes,
       volumes ...; a list of what it finds below kz, None = cannot tell) finds nothing.
    3. Otherwise the engine default, never a recomputed other number.  A second run gives the same result: after an engine default the stored value IS the
       engine default (nothing lies below it) and stays; after a kept value the same test passes again."""
    notes = []
    if author is not None:
        return float(author), "author", "the author's own KillZ", notes
    if stored is not None:
        cand, what = float(stored), "the stored value %.1f" % stored
    else:
        cand = None
        if floor_ref is not None or any(v.get("liquid") for v in volumes):
            cand = decide(floor_ref, margin, None, volumes, liquid_margin)[0]
        what = "the old rule's value (first build, no stored value)"
        if cand is None:
            return ENGINE_DEFAULT_KILLZ, "engine-default", "first build: no walkable reference or liquid for the old rule", notes
        what = "the old rule's value %.1f (first build, no stored value)" % cand
    refused = None
    bad = sorted(z for z in known_floors if z <= cand)
    water = sorted(v["zmin"] + SWIM_R for v in volumes if v.get("liquid") and v.get("zmin") is not None and math.isfinite(v["zmin"]) and v["zmin"] + SWIM_R <= cand)
    if bad:
        refused = "%d known walkable floor(s) at or below it, lowest %.1f" % (len(bad), bad[0])
    elif water:
        refused = "water at or below it: swim level %.1f" % water[0]
    elif reach is not None:
        hits = reach(cand)
        if hits is None:
            refused = "KILLZ-REACH cannot tell"
        elif hits:
            refused = "KILLZ-REACH finds %d floor/place below it (first %s)" % (len(hits), hits[0])
    if refused is None:
        return cand, "kept", "%s: no known floor or water at or below it%s" % (what, "" if reach is None else ", KILLZ-REACH finds nothing below it"), notes
    return ENGINE_DEFAULT_KILLZ, "engine-default", "%s refused: %s" % (what, refused), notes


def decide_old(floor_min, margin):
    """The rule before 2026-12-25: lowest walkable reference - margin, nothing else."""
    return floor_min - margin


def decide(floor_min, margin, src_killz=None, volumes=(), liquid_margin=None):
    """-> (kill_z, reason, notes).
    floor_min: lowest walkable reference z (player starts / pickups / bases), or None when there is none.
    src_killz: the source's own KillZ or None.  volumes: dicts with type, name, zmin (liquid flag optional)."""
    liquid_margin = margin if liquid_margin is None else liquid_margin
    notes = []
    liq = [v for v in volumes
           if v.get("liquid", is_liquid_type(v.get("type"))) and v.get("zmin") is not None and math.isfinite(v["zmin"])]
    low = min(liq, key=lambda v: v["zmin"]) if liq else None
    if src_killz is not None:
        if floor_min is not None and src_killz > floor_min:
            notes.append("source KillZ %.1f is above the lowest walkable reference %.1f (as in the source)" % (src_killz, floor_min))
        if low is not None and src_killz > low["zmin"]:
            notes.append("source KillZ %.1f is above the bottom %.1f of %s %s (as in the source)"
                         % (src_killz, low["zmin"], low["type"], low["name"]))
        return float(src_killz), "source", notes
    if floor_min is None and low is None:
        return None, "no-evidence", notes
    kz, reason = (floor_min - margin, "floor") if floor_min is not None else (None, "")
    if low is not None and (kz is None or low["zmin"] - liquid_margin < kz):
        kz, reason = low["zmin"] - liquid_margin, "liquid:%s:%s" % (low["type"], low["name"])
    return kz, reason, notes


if __name__ == "__main__":
    ex = json.load(open(sys.argv[1], encoding="utf-8"))
    src, authored = source_killz(ex)
    vols = dump_volumes(ex)
    print("source KillZ: %s" % ("%.1f (in the dump)" % src if authored else "not in the dump (engine default)"))
    for v in vols:
        print("  %-18s %-28s zmin=%s zmax=%s%s" % (v["type"], v["name"], v["zmin"], v["zmax"], "" if v["liquid"] else "  (not playable space)"))
    if len(sys.argv) > 2:
        fl = float(sys.argv[2]); mg = float(sys.argv[3]) if len(sys.argv) > 3 else 120.0
        print("old rule: %.1f   new rule: %s" % (decide_old(fl, mg), decide(fl, mg, src, vols)))


def pak_gate(authored, author_killz, measured, tol=1.0):
    """The finished pak's kill height against the author's: -> None when it is fine, else the reason.  `measured` is what the server (or a client)
    read from the WorldSettings of exactly that pak (`getall UTWorldSettings KillZ`: headless.tsv killz column); None = not measured (nothing to say here).
    Only a map whose source HAS a KillZ is compared (without one the author's is the engine default and the walkable-floor check KILLZ-CHECK decides).
    A pak with its own value, from an older convert rule or a leg that did not run, is not the author's map: FR-Emberstorm (-711 for -1000), FR-CWLv9d
    (-552 for -8050), FR-Megapheus-v01 (2230 for 0) were published like that."""
    if measured is None or not authored or author_killz is None:
        return None
    if abs(measured - author_killz) <= tol:
        return None
    return "kill height of the pak is %.1f, the author's is %.1f (%s)" % (measured, author_killz, "higher: it kills where the author's map does not" if measured > author_killz else "lower")
