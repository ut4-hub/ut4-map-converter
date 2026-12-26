"""killz_rule.py -- the world-KillZ decision of auto_killz.py, pure Python (no `unreal`): testable and usable offline.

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


def bsp_floors(exports):
    """[(x, y, z)] of the upward faces (normal z > 0.7, area >= BSP_MIN_AREA) of the level model (its biggest Model)."""
    ms = [e for e in exports if e.get("Type") == "Model" and (e.get("VertexBuffer") or {}).get("Vertices")]
    if not ms:
        return []
    wm = max(ms, key=lambda e: len(e["VertexBuffer"]["Vertices"]))
    V = wm["VertexBuffer"]["Vertices"]
    out, off = [], 0
    for nd in wm.get("Nodes") or []:
        n = nd["NumVertices"]
        if n >= 3 and (nd.get("Plane") or {}).get("Z", 0.0) > 0.7:
            P = [V[off + i]["Position"] for i in range(n)]
            a = abs(sum(P[i]["X"] * P[(i + 1) % n]["Y"] - P[(i + 1) % n]["X"] * P[i]["Y"] for i in range(n))) / 2
            z = min(p["Z"] for p in P)
            if a >= BSP_MIN_AREA and math.isfinite(z):
                out.append((round(sum(p["X"] for p in P) / n), round(sum(p["Y"] for p in P) / n), z))
        off += n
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
