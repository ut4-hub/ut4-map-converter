#!/usr/bin/env python3
"""test_author_hulls.py - a hull standing over the render surface is found; one lying on it, or a complex mesh, is not."""
import os, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, "..", "lib")]
import author_hulls as ah

def box(z0, z1):
    return [{"X": x, "Y": y, "Z": z} for x in (-50, 50) for y in (-50, 50) for z in (z0, z1)]
floor = [[-50, -50, 0], [50, -50, 0], [50, 50, 0], [-50, 50, 0]]
tris = [0, 1, 2, 0, 2, 3]
col = {"AggGeom": {"ConvexElems": [{"VertexData": box(-10, 32)}]}}
h = ah.hulls_of(col)
rise, at = ah.worst_rise(h, floor, tris, 25.0)
assert abs(rise - 800.0) < 1.0 and abs(at[2] - 32) < 0.01, (rise, at)
assert ah.worst_rise(h, floor, tris, 1.0)[0] < ah.RISE_MIN, "the same mesh at scale 1 is only a little low"
assert ah.worst_rise(ah.hulls_of({"AggGeom": {"ConvexElems": [{"VertexData": box(-10, 0)}]}}), floor, tris, 25.0)[0] < ah.RISE_MIN
half = [[-50, -50, 0], [0, -50, 0], [0, 50, 0], [-50, 50, 0]]
assert ah.worst_rise(ah.hulls_of({"AggGeom": {"ConvexElems": [{"VertexData": box(-10, 0)}]}}), half, tris, 1.0)[0] >= ah.RISE_MIN, "hull past a thin surface"
assert ah.hulls_of(dict(col, CollisionTraceFlag="ECollisionTraceFlag::CTF_UseComplexAsSimple")) == []
assert ah.hulls_of(dict(col, DefaultInstance={"CollisionProfileName": "NoCollision"})) == []
assert len(ah.hulls_of({"AggGeom": {"BoxElems": [{"X": 10, "Y": 10, "Z": 10, "Center": {"Z": 5}}]}})[0]) == 8
code = open(next(p for p in (os.path.join(HERE, "spline_bodies.py"), os.path.join(HERE, "..", "collision", "spline_bodies.py")) if os.path.exists(p))).read()
assert "author_hulls.worst_rise" in code and "AUTHOR-HULL" in code
body = code[code.index("def hull_mesh"):code.index("def author_hull_bodies")]
assert '"convex_elems"' in body and "CTF_USE_SIMPLE_AS_COMPLEX" in body, "the body blocks with convex elements"
assert "ComponentMobility.MOVABLE" in code, "movers get no standing body"
print("test_author_hulls OK")
