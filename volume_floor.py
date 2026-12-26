"""The top face of a BlockingVolume is a floor a pawn stands on (FR-FFwip7 2026-12-26: four author nodes at z 4809 over the top, z 4795, of the
author's invisible BlockingVolume8_16; the floor oracle counted BSP faces, meshes and landscape only and called them 'no floor').

Pure functions, no engine: the editor leg hands in the volumes of OUR level.

  author_volumes(dump)        -> [{name, lo, hi, blocks}] boxes of the author's BlockingVolumes (BrushComponent location + the body setup's
                                 convex hull points; a rotated/scaled brush is skipped: unknown, not guessed)
  judge(nodes, author, ours)  -> {node name: ("OK"|"LOST"|"SHIFTED"|"NOBLOCK", detail)} for every node that lies over the top of an author
                                 volume that blocks pawns; nodes over no such volume are not in the answer
OK       our level has a volume of the same name (or any volume) with the same top (TOL units), covering the point, with pawn collision
LOST     no volume of ours covers the point at all (a real loss: stays a FAIL)
SHIFTED  ours covers the point but its top differs by more than TOL (stays a FAIL)
NOBLOCK  the author's volume does not block pawns: it is no floor, the node is not explained by it (not in the answer)
"""
TOL = 25.0
BAND_BELOW = 200.0      # the volume top may lie up to this far below the node (a node floats ~8..15 above its floor; jump ends higher)
BAND_ABOVE = 40.0       # or this far above it


def _loc(e):
    p = (e.get("Properties") or {}).get("RelativeLocation")
    return (p.get("X", 0.0), p.get("Y", 0.0), p.get("Z", 0.0)) if isinstance(p, dict) else None


def author_volumes(dump):
    """Boxes of the author's BlockingVolumes from the actors dump (index-free: matched by Outer names)."""
    by_name = {}
    for e in dump:
        by_name.setdefault(e.get("Name"), []).append(e)
    out = []
    for a in dump:
        if a.get("Type") != "BlockingVolume":
            continue
        comp = None
        for e in by_name.get("BrushComponent0", []):
            if e.get("Outer") == a.get("Name"):
                comp = e
        if comp is None:
            continue
        loc = _loc(comp)
        cp = comp.get("Properties") or {}
        if loc is None:
            continue
        rot = cp.get("RelativeRotation") or {}
        yaw = float(rot.get("Yaw", 0.0)) if isinstance(rot, dict) else 0.0
        if isinstance(rot, dict) and (abs(rot.get("Pitch", 0.0)) > 1e-3 or abs(rot.get("Roll", 0.0)) > 1e-3):
            continue                                              # tilted brush: the top is not flat, not judged
        q = round(yaw / 90.0)
        if abs(yaw - 90.0 * q) > 0.01:
            continue                                              # a yaw that is no multiple of 90: the box is no AABB, not guessed
        sc = cp.get("RelativeScale3D") if isinstance(cp.get("RelativeScale3D"), dict) else {}
        sx, sy, sz = (float(sc.get(k, 1.0)) for k in "XYZ")
        bs = None
        bsn = ((cp.get("BrushBodySetup") or {}).get("ObjectName") or "")
        bsname = bsn.split(".")[-1].rstrip("'") if bsn else ""
        for e in by_name.get(bsname, []):
            if e.get("Type") == "BodySetup":
                bs = e
        pts = []
        if bs is not None:
            for c in ((bs.get("Properties") or {}).get("AggGeom") or {}).get("ConvexElems") or []:
                for v in c.get("VertexData") or []:
                    pts.append((v["X"], v["Y"], v["Z"]))
        if not pts:
            continue
        pts = [(p[0] * sx, p[1] * sy, p[2] * sz) for p in pts]
        for _ in range(q % 4):                                    # yaw 90 degrees: (x, y) -> (-y, x)
            pts = [(-p[1], p[0], p[2]) for p in pts]
        lo = tuple(min(p[i] for p in pts) + loc[i] for i in range(3))
        hi = tuple(max(p[i] for p in pts) + loc[i] for i in range(3))
        ap = a.get("Properties") or {}
        blocks = not (str(cp.get("CollisionEnabled", "")).endswith("NoCollision") or str((cp.get("BodyInstance") or {}).get("CollisionEnabled", "")).endswith("NoCollision")
                      or str((cp.get("BodyInstance") or {}).get("CollisionProfileName", "")) in ("NoCollision", "OverlapAll"))
        out.append({"name": a.get("Name"), "lo": lo, "hi": hi, "blocks": blocks})
    return out


OURS_BELOW = 30.0      # our volume top this far under the node ...
OURS_ABOVE = 5.0       # ... or this far over it


def ours_floor(nodes, ours):
    """{node name: detail} for nodes whose floor in OUR level is the top of a pawn-blocking volume (top within OURS_BELOW under .. OURS_ABOVE over the node, covering
    the point).  Used for the nodes judge() could not explain: the author's volume of that name lies elsewhere (FR-Nova_WIP2: seven jump nodes, all stand in the
    public pak).  Reported as a WARN class of its own, never silently dropped."""
    res = {}
    for nm, x, y, z in nodes:
        c = [v for v in ours if v["blocks"] and _covers(v, x, y) and z - OURS_BELOW <= v["hi"][2] <= z + OURS_ABOVE]
        if c:
            v = max(c, key=lambda t: t["hi"][2]); res[nm] = "%s top %.0f" % (v["name"], v["hi"][2])
    return res


def _covers(v, x, y):
    return v["lo"][0] <= x <= v["hi"][0] and v["lo"][1] <= y <= v["hi"][1]


def judge(nodes, author, ours):
    """nodes [(name, x, y, z)]; author = author_volumes(); ours = [{name, lo, hi, blocks}] of the editor level."""
    res = {}
    for nm, x, y, z in nodes:
        cand = [v for v in author if _covers(v, x, y) and z - BAND_BELOW <= v["hi"][2] <= z + BAND_ABOVE]
        if not cand:
            continue
        a = max(cand, key=lambda v: v["hi"][2])                   # the highest top under the node
        if not a["blocks"]:
            continue                                              # does not block pawns: no floor
        mine = [v for v in ours if _covers(v, x, y) and v["blocks"]]
        same = [v for v in mine if abs(v["hi"][2] - a["hi"][2]) <= TOL]
        if same:
            res[nm] = ("OK", "%s top %.0f" % (a["name"], a["hi"][2]))
        elif mine:
            res[nm] = ("SHIFTED", "%s top %.0f, ours %s" % (a["name"], a["hi"][2], ",".join("%.0f" % v["hi"][2] for v in mine)))
        else:
            res[nm] = ("LOST", "%s top %.0f: no blocking volume of ours covers (%.0f,%.0f)" % (a["name"], a["hi"][2], x, y))
    return res
