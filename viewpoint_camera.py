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
