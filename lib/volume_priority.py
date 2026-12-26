"""volume_priority.py -- a UTGameVolume that overlaps an author KillZVolume at the same priority around a player start.

Engine rule (USceneComponent::UpdatePhysicsVolume, 4.15 and later): a pawn is in exactly ONE physics volume.  Every overlapped
APhysicsVolume is looked at in the (undefined) order of the overlap result and one replaces the current choice only when its
Priority is STRICTLY higher.  The default volume has a very low priority, so of two overlapping volumes of equal priority the
first one in the result wins.  AKillZVolume kills in ActorEnteredVolume, i.e. only for the volume that was chosen.  A pawn that
spawns inside both (FR-BrokenStreet: the red spawn room lies inside the author's kill slab and inside the team volume "Attacker
Base") therefore lives or dies by the order of an overlap result.

Rule (narrow): where an author KillZVolume and a UTGameVolume have EQUAL priority AND a player start lies inside both, the game
volume gets kill priority + 1.  Nothing else changes: no other volume class, and outside the game volume the slab still kills.

Pure Python (no `unreal`): plan(exports) -> [{volume, kill, old, new, starts}], used by rebuild_volumes.py and the regression case.
"""
import math
import killz_rule as kr


def _axes(R):
    p, y, r = [math.radians(R.get(k, 0.0)) for k in ("Pitch", "Yaw", "Roll")]
    cp, sp, cy, sy, cr, sr = math.cos(p), math.sin(p), math.cos(y), math.sin(y), math.cos(r), math.sin(r)
    return ((cp * cy, cp * sy, sp), (sr * sp * cy - cr * sy, sr * sp * sy + cr * cy, -sr * cp), (-(cr * sp * cy + sr * sy), cy * sr - cr * sp * sy, cr * cp))


def _hull(exports, e):
    """(location, scale, axes, lo, hi): the local box of the authored convex hulls and the brush component's transform; None without a hull."""
    bp = (kr._ref(exports, (e.get("Properties") or {}).get("BrushComponent")) or {}).get("Properties") or {}
    L, S, R = bp.get("RelativeLocation") or {}, bp.get("RelativeScale3D") or {}, bp.get("RelativeRotation") or {}
    bs = kr._ref(exports, bp.get("BrushBodySetup")) or {}
    pts = [(v.get("X", 0.0), v.get("Y", 0.0), v.get("Z", 0.0)) for ce in (((bs.get("Properties") or {}).get("AggGeom") or {}).get("ConvexElems") or [])
           for v in (ce.get("VertexData") or [])]
    if len(pts) < 4:
        return None
    return ([L.get(k, 0.0) for k in "XYZ"], [S.get(k, 1.0) for k in "XYZ"], _axes(R),
            [min(p[i] for p in pts) for i in range(3)], [max(p[i] for p in pts) for i in range(3)])


def contains(h, q):
    """q (world) inside the hull's local box (exact for box brushes, an upper bound for other convex ones)."""
    l, s, ax, lo, hi = h
    d = [q[i] - l[i] for i in range(3)]
    loc = [sum(d[k] * ax[i][k] for k in range(3)) for i in range(3)]
    return all(lo[i] * s[i] <= loc[i] <= hi[i] * s[i] for i in range(3))


def starts(exports):
    """{name: (x, y, z)} of every player start (the location of its capsule component)."""
    names = {e.get("Name") for e in exports if "PlayerStart" in (e.get("Type") or "") and e.get("Outer") == "PersistentLevel"}
    out = {}
    for e in exports:
        if e.get("Outer") in names and (e.get("Type") or "").endswith("CapsuleComponent"):
            L = (e.get("Properties") or {}).get("RelativeLocation") or {}
            if "X" in L:
                out[e["Outer"]] = (L["X"], L["Y"], L.get("Z", 0.0))
    return out


def _prio(e):
    v = (e.get("Properties") or {}).get("Priority")
    return int(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else 0


def plan(exports):
    """-> [{volume, kill, old, new, starts}]: the game volumes that need priority kill + 1."""
    kills = [(e, _hull(exports, e)) for e in exports if e.get("Outer") == "PersistentLevel" and "KillZVolume" in (e.get("Type") or "")]
    games = [(e, _hull(exports, e)) for e in exports if e.get("Outer") == "PersistentLevel" and e.get("Type") == "UTGameVolume"]
    st = starts(exports)
    out = {}
    for ge, gh in games:
        if not gh:
            continue
        for ke, kh in kills:
            if not kh or _prio(ge) != _prio(ke):
                continue
            both = sorted(n for n, q in st.items() if contains(gh, q) and contains(kh, q))
            if both:
                new = _prio(ke) + 1
                cur = out.get(ge["Name"])
                if cur is None or new > cur["new"]:
                    out[ge["Name"]] = {"volume": ge["Name"], "kill": ke["Name"], "old": _prio(ge), "new": new, "starts": both}
    return [out[k] for k in sorted(out)]


def line(c):
    return "VOLUME-PRIORITY %s: priority %d -> %d (author kill volume %s has the same priority and %d player starts lie inside both: %s)" % (
        c["volume"], c["old"], c["new"], c["kill"], len(c["starts"]), ", ".join(c["starts"][:6]))
