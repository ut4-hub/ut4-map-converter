"""killz_rule.py -- the world-KillZ decision of auto_killz.py, pure Python (no `unreal`): testable and usable offline.

Rule (2026-12-25, coordinator's decision after FR-CastleRush / FR-Ceres killed swimmers):
  1. The source map's own KillZ wins when the source has one.  "Has one" = the WorldSettings export of the actor dump
     (<Map>-actors.json) carries a `KillZ` property.  The dump holds only properties that differ from the class default,
     so a map whose KillZ is the engine default (far below: no usable kill plane) has no such property.
  2. Otherwise (the case the leg was written for: no usable kill plane, a pawn that drops through a collision seam must
     respawn instead of wedging under the map): KillZ = lowest walkable reference - margin, AND never above
     (bottom of the lowest liquid / pain / physics volume) - liquid margin.  Those volumes are playable space down to
     their floor; the old rule ignored them and killed swimmers.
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
