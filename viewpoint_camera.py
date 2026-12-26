"""viewpoint_camera.py - an objective's sheet camera must not lie inside a solid (pure Python).

viewpoints.py puts the camera of an objective (delivery point, flag base/spawner) 450 uu in front of it, 260 uu up.  On FR-Schwanstein that point is in the
author's BSP solid (the delivery point is on a ledge, 435 uu to the side is rock): every picture of that view was one flat face, black, at any exposure, while
players standing at the point saw a normal lit scene (29 to 58 luma at the delivery point and on the route).  `choose(loc, yaw, region)` keeps the usual camera when
region(x, y, z) says it is not solid and otherwise takes the nearest open one: distance 450, 300, 200, 120 uu, height 260, 160, 60, 0 above the objective,
eight directions around the forward one.  region is bsp_region.region bound to the author dump; 'unknown' is accepted for the usual camera only."""
import math

DIST = (450.0, 300.0, 200.0, 120.0)
HEIGHT = (260.0, 160.0, 60.0, 0.0)
TURNS = (0, 45, -45, 90, -90, 135, -135, 180)

def camera(loc, yaw, dist, height):
    a = math.radians(yaw)
    return (loc[0] + math.cos(a) * dist, loc[1] + math.sin(a) * dist, loc[2] + height)

def choose(loc, yaw, region):
    """-> (camera xyz, note).  note is '' for the usual camera, else why it moved (or that none was open)"""
    usual = camera(loc, yaw, DIST[0], HEIGHT[0])
    v, why = region(*usual)
    if v != "solid":
        return usual, ""
    for d in DIST:
        for h in HEIGHT:
            for t in TURNS:
                c = camera(loc, yaw + t, d, h)
                if region(*c)[0] == "open":
                    return c, "camera %d uu in front was in solid (%s): moved to %d uu at turn %d, height +%d" % (DIST[0], why, d, t, h)
    return usual, "camera in solid (%s) and no open place within 450 uu: kept" % why


# ---- a camera from a place a player reaches --------------------------------------------------------------------------------------------------------------
MIN_D, MAX_D, EYE = 300.0, 600.0, 30.0       # horizontal distance from the objective; the camera is the pawn centre + EYE (pawn centre is about 127 above the floor)

def _clear(a, b, region, step=60.0):
    """no sample on the segment a-b is solid (region -> 'solid'|'open'|'unknown'); without a tree every sample is 'unknown' and counts as clear"""
    n = max(2, int(math.dist(a, b) / step))
    return all(region(*[a[i] + (b[i] - a[i]) * k / n for i in range(3)])[0] != "solid" for k in range(1, n))

def reachable(loc, points, region=None, avoid=None):
    """-> (camera xyz, yaw angle of the camera seen from the objective in degrees) or None.  points = (x, y, z_pawn_centre) the pawn can stand on (floor check OK);
    candidates are 300 to 600 uu away horizontally and within 500 uu in height; with a region the camera and the line to the objective must not be solid;
    nearest to 450 uu wins; avoid = an angle (degrees): a candidate within 100 degrees of it is skipped (the second camera comes from the opposite side)"""
    best = None
    for (x, y, z) in points:
        d = math.hypot(x - loc[0], y - loc[1])
        if not (MIN_D <= d <= MAX_D) or abs(z - loc[2]) > 500.0: continue
        ang = math.degrees(math.atan2(y - loc[1], x - loc[0]))
        if avoid is not None and abs((ang - avoid + 180.0) % 360.0 - 180.0) < 100.0: continue
        cam = (x, y, z + EYE)
        if region is not None:
            if region(*cam)[0] == "solid" or not _clear(cam, (loc[0], loc[1], loc[2] + 60.0), region): continue
        score = abs(d - 450.0)
        if best is None or score < best[0]: best = (score, cam, ang)
    return None if best is None else (best[1], best[2])

def look_at(cam, to):
    dx, dy, dz = to[0] - cam[0], to[1] - cam[1], to[2] - cam[2]
    return (math.degrees(math.atan2(dz, math.hypot(dx, dy))), math.degrees(math.atan2(dy, dx)), 0.0)

def cameras(loc, yaw, points, region=None):
    """-> list of (camera xyz, note) for one objective: up to two reachable cameras (one from the opposite side); the old choose() as the fallback when there is
    none; a note starting 'WARN' when neither works"""
    out = []
    first = reachable(loc, points, region) if points else None
    if first:
        out.append((first[0], "reachable point"))
        second = reachable(loc, points, region, avoid=first[1])
        if second: out.append((second[0], "reachable point, opposite side"))
        return out
    if region is not None:
        cam, note = choose(loc, yaw, region)
        if note.startswith("camera in solid"):
            return [(cam, "WARN " + note)]
        return [(cam, ("fallback (no reachable point 300-600 uu away); " + note) if note else "fallback (no reachable point 300-600 uu away)")]
    return [(camera(loc, yaw, DIST[0], HEIGHT[0]), "WARN no reachable point and no solid test: the camera is unchecked")]
