#!/usr/bin/env python3
"""bv_tops.py <Map>-actors.json [n=4]  - points on flat top faces of the dump's BlockingVolumes (pure Python).

Used by the blocking-volume drop tests: the editor probe in rebuild_volumes.py and the client check
(tools/batch59/bv_dropcheck.sh): a pawn put ~250 uu above such a point must come to rest on the volume.

A sample is the centre of a hull's horizontal top face, taken only when
  - the volume's own collision blocks pawns (recorded responses; IgnoreOnlyPawn / NoCollision volumes are left out),
  - the top face is flat (>= 3 hull vertices within 2 uu of the hull's highest z) and at least MIN_SIDE uu wide
    both ways around the centre, so a pawn capsule does not slide off,
  - no other blocking hull's box holds the space the pawn is dropped through (it would start inside a volume).
Largest tops first, one sample per volume.  Prints JSON: {"volumes": N, "blocking": K, "samples": [{name,x,y,top}]}.
When the dump has UTGameVolumes the JSON also carries "gamevols": N and "gamevol": {name,x,y,z} = the centroid of
the largest hull of one of them (a point inside the volume: a pawn teleported there must register the volume).
"""
import json, math, sys

MIN_SIDE = 160.0

def pawn_passes(P):
    """True when the volume's own collision settings do not block a pawn.  The dumper leaves a default value out,
    and the default response is ECR_Ignore."""
    bi = P.get("BodyInstance") or {}
    if "NoCollision" in str(bi.get("CollisionEnabled") or ""):
        return True
    if str(bi.get("CollisionProfileName") or "") in ("NoCollision", "IgnoreOnlyPawn", "OverlapAll", "OverlapAllDynamic", "OverlapOnlyPawn"):
        return True
    for r in ((bi.get("CollisionResponses") or {}).get("ResponseArray") or []):
        if r.get("Channel") == "Pawn" and r.get("Response", "ECR_Ignore") in ("ECR_Ignore", "ECR_Overlap"):
            return True
    return False

def _axes(pitch, yaw, roll):
    sp, cp = math.sin(math.radians(pitch)), math.cos(math.radians(pitch))
    sy, cy = math.sin(math.radians(yaw)), math.cos(math.radians(yaw))
    sr, cr = math.sin(math.radians(roll)), math.cos(math.radians(roll))
    return ((cp * cy, cp * sy, sp),
            (sr * sp * cy - cr * sy, sr * sp * sy + cr * cy, -sr * cp),
            (-(cr * sp * cy + sr * sy), cy * sr - cr * sp * sy, cr * cp))

def hulls(exports, cls="BlockingVolume"):
    """[(volume name, pawn_blocks, [world points])] for every convex hull of every volume of class cls in the dump."""
    bv = set(e.get("Name") for e in exports if e.get("Type") == cls)
    out = []
    for e in exports:
        if e.get("Type") != "BrushComponent" or e.get("Outer") not in bv:
            continue
        P = e.get("Properties") or {}
        ref = P.get("BrushBodySetup") or {}
        try:
            bs = exports[int((ref.get("ObjectPath") or "").rsplit(".", 1)[1])]
        except Exception:
            continue
        if not isinstance(bs, dict) or bs.get("Type") != "BodySetup":
            continue
        L = P.get("RelativeLocation") or {}; S = P.get("RelativeScale3D") or {}; R = P.get("RelativeRotation") or {}
        X, Y, Z = _axes(R.get("Pitch", 0.0), R.get("Yaw", 0.0), R.get("Roll", 0.0))
        s = (S.get("X", 1.0), S.get("Y", 1.0), S.get("Z", 1.0)); l = (L.get("X", 0.0), L.get("Y", 0.0), L.get("Z", 0.0))
        blocks = not pawn_passes(P)
        for ce in (((bs.get("Properties") or {}).get("AggGeom") or {}).get("ConvexElems") or []):
            pts = []
            for v in (ce.get("VertexData") or []):
                a, b, c = float(v.get("X", 0)) * s[0], float(v.get("Y", 0)) * s[1], float(v.get("Z", 0)) * s[2]
                p = tuple(a * X[i] + b * Y[i] + c * Z[i] + l[i] for i in range(3))
                if all(math.isfinite(q) for q in p):
                    pts.append(p)
            if len(pts) >= 4:
                out.append((e.get("Outer"), blocks, pts))
    return out

def samples(exports, n=4):
    hs = hulls(exports)
    boxes = [(nm, [min(p[i] for p in pts) for i in range(3)], [max(p[i] for p in pts) for i in range(3)]) for nm, _b, pts in hs]
    cand = []
    for nm, blocks, pts in hs:
        if not blocks:
            continue
        top = max(p[2] for p in pts)
        tv = [p for p in pts if p[2] >= top - 2.0]
        if len(tv) < 3:
            continue
        cx, cy = sum(p[0] for p in tv) / len(tv), sum(p[1] for p in tv) / len(tv)
        # the centre must have MIN_SIDE/2 of top face on every side: test 8 points around it against the top polygon
        ang = sorted(tv, key=lambda p: math.atan2(p[1] - cy, p[0] - cx))
        def inside(x, y):
            sign = 0
            for i in range(len(ang)):
                ax, ay = ang[i][0], ang[i][1]; bx, by = ang[(i + 1) % len(ang)][0], ang[(i + 1) % len(ang)][1]
                cr = (bx - ax) * (y - ay) - (by - ay) * (x - ax)
                if abs(cr) < 1e-6: continue
                if sign == 0: sign = 1 if cr > 0 else -1
                elif (cr > 0) != (sign > 0): return False
            return True
        h = MIN_SIDE / 2.0
        if not all(inside(cx + dx * h, cy + dy * h) for dx in (-1, 0, 1) for dy in (-1, 0, 1)):
            continue
        # nothing of another volume in the drop column (top .. top + 400)
        if any(o != nm and lo[0] - 60 < cx < hi[0] + 60 and lo[1] - 60 < cy < hi[1] + 60 and lo[2] < top + 400 and hi[2] > top + 1
               for o, lo, hi in boxes):
            continue
        area = (max(p[0] for p in tv) - min(p[0] for p in tv)) * (max(p[1] for p in tv) - min(p[1] for p in tv))
        cand.append((area, nm, round(cx, 1), round(cy, 1), round(top, 1)))
    cand.sort(reverse=True)
    out, seen = [], set()
    for _a, nm, x, y, top in cand:
        if nm in seen:
            continue
        seen.add(nm); out.append({"name": nm, "x": x, "y": y, "top": top})
        if len(out) >= n:
            break
    res = {"volumes": len(set(h[0] for h in hs)), "blocking": len(set(h[0] for h in hs if h[1])), "samples": out}
    gv = gamevol(exports)
    if gv:
        res["gamevols"], res["gamevol"] = gv
    return res

def gamevol(exports):
    """(number of UTGameVolumes with a hull, {name,x,y,z}) - the centroid of the largest hull, or None."""
    gs = hulls(exports, "UTGameVolume")
    if not gs:
        return None
    def size(pts):
        d = [max(p[i] for p in pts) - min(p[i] for p in pts) for i in range(3)]
        return d[0] * d[1] * d[2]
    nm, _b, pts = max(gs, key=lambda h: size(h[2]))
    c = [sum(p[i] for p in pts) / len(pts) for i in range(3)]
    return len(set(h[0] for h in gs)), {"name": nm, "x": round(c[0], 1), "y": round(c[1], 1), "z": round(c[2], 1)}

EXTENT_MARGIN_MIN = 32.0     # uu
EXTENT_MARGIN_REL = 0.05     # of the volume's largest side

def extent_probes(exports):
    """[{name, cls, lo, hi, points}] for every brush volume of the dump that has hulls: lo/hi = bounds of ALL its authored hulls, points = the
    14 probe points (6 face centres, 8 corners) just outside those bounds (margin = max(32 uu, 5 % of the largest side)).  A body that is
    right never reaches a point outside the union of its hulls' bounds, whatever the concave shape; a body that grew does (FR-SteakIsland
    BlockingVolume_6, whose body reached 20000 uu).  The editor check in rebuild_volumes.py overlaps a small sphere with each point."""
    classes = sorted(set(e.get("Type") for e in exports if str(e.get("Type") or "").endswith("Volume")))
    out = []
    for cls in classes:
        by = {}
        for nm, _blocks, pts in hulls(exports, cls):
            by.setdefault(nm, []).extend(pts)
        for nm, pts in by.items():
            lo = [min(p[i] for p in pts) for i in range(3)]; hi = [max(p[i] for p in pts) for i in range(3)]
            m = max(EXTENT_MARGIN_MIN, EXTENT_MARGIN_REL * max(hi[i] - lo[i] for i in range(3)))
            c = [(lo[i] + hi[i]) / 2.0 for i in range(3)]
            P = []
            for i in range(3):
                for side, v in ((0, lo[i] - m), (1, hi[i] + m)):
                    q = list(c); q[i] = v; P.append(tuple(q))
            for xi in (lo[0] - m, hi[0] + m):
                for yi in (lo[1] - m, hi[1] + m):
                    for zi in (lo[2] - m, hi[2] + m):
                        P.append((xi, yi, zi))
            out.append({"name": nm, "cls": cls, "lo": lo, "hi": hi, "points": P})
    return out


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit("usage: bv_tops.py <Map>-actors.json [n]")
    print(json.dumps(samples(json.load(open(sys.argv[1], encoding="utf-8")), int(sys.argv[2]) if len(sys.argv) > 2 else 4)))
