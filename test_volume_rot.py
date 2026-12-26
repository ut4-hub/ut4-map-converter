#!/usr/bin/env python3
"""test_volume_rot.py -- a rotated volume brush keeps its oriented box (FR-Megapheus-v01: five KillZVolumes at yaw -45, 51600 x 3450 uu, were rebuilt as
their world AABB, a box over the whole arena that killed every pawn).  Runs reconstruct_volumes.py's own rot_pt / world_bbox with a stub of `unreal`."""
import ast, math, os, sys

SRC = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "reconstruct_volumes.py")).read()


class V:
    def __init__(s, x=0.0, y=0.0, z=0.0): s.x, s.y, s.z = x, y, z


class Q:
    def __init__(s, r, p, y): s.r, s.p, s.y = r, p, y
    def rotate_vector(s, v):                     # roll about X, pitch about Y, yaw about Z (UE order: roll, pitch, yaw applied in that sequence)
        cr, sr = math.cos(math.radians(s.r)), math.sin(math.radians(s.r)); cp, sp = math.cos(math.radians(s.p)), math.sin(math.radians(s.p))
        cy, sy = math.cos(math.radians(s.y)), math.sin(math.radians(s.y))
        y1, z1 = v.y * cr - v.z * sr, v.y * sr + v.z * cr; x1 = v.x
        x2, z2 = x1 * cp + z1 * sp, -x1 * sp + z1 * cp
        return V(x2 * cy - y1 * sy, x2 * sy + y1 * cy, z2)


class R:
    def __init__(s, roll=0.0, pitch=0.0, yaw=0.0): s.a = (roll, pitch, yaw)
    def quaternion(s): return Q(*s.a)


class unreal_stub:
    Vector, Rotator = V, R


def load():
    tree = ast.parse(SRC); keep = {"rot_pt", "world_bbox", "rotated"}
    ns = {"unreal": unreal_stub, "math": math, "resolve_ref": lambda ref, want_type=None: ref}
    for n in tree.body:
        if isinstance(n, ast.FunctionDef) and n.name in keep:
            exec(compile(ast.Module([n], []), "reconstruct_volumes.py", "exec"), ns)
    return ns


def vol(loc, rot, hull):
    """a dump export: the brush component with a baked convex hull (8 corners of the local box)"""
    (x0, x1), (y0, y1), (z0, z1) = hull
    corners = [{"X": x, "Y": y, "Z": z} for x in (x0, x1) for y in (y0, y1) for z in (z0, z1)]
    bc = {"Properties": {"RelativeLocation": dict(zip("XYZ", loc)), "RelativeRotation": dict(Pitch=rot[0], Yaw=rot[1], Roll=rot[2]),
                         "BrushBodySetup": {"Properties": {"AggGeom": {"ConvexElems": [{"VertexData": corners}]}}}}}
    return {"Properties": {"BrushComponent": bc}}


def main():
    ns = load(); wb = ns["world_bbox"]; ok = 0
    # 1. no rotation: centre and size as the old AABB gave
    c, size, rot = wb(vol((100, 200, 300), (0, 0, 0), ((-50, 50), (-20, 20), (0, 100))))
    assert (round(c.x), round(c.y), round(c.z)) == (100, 200, 350) and tuple(round(s) for s in size) == (100, 40, 100) and not ns["rotated"](rot); ok += 1
    # 2. FR-Megapheus-v01 KillZVolume2: yaw -45, local x -100..51500, y -3350..100, z -37400..17100 at (-18850, 16950, 6350)
    c, size, rot = wb(vol((-18850, 16950, 6350), (0, -45.00009, 0), ((-100, 51500), (-3350, 100), (-37400, 17100))))
    assert abs(c.x - -1826) < 3 and abs(c.y - -2372) < 3 and abs(c.z - -3800) < 1, (c.x, c.y, c.z); ok += 1          # the centre the build log printed
    assert tuple(round(s) for s in size) == (51600, 3450, 54500) and ns["rotated"](rot), size; ok += 1                # the size is the thin slab, not a 38000 x 38000 square
    aabb = (51600 + 3450) * math.sqrt(0.5)
    assert aabb > 38000 and size[1] < 4000; ok += 1                                                                    # the old AABB was over 38000 uu wide
    # 3. no hull: nothing to rebuild
    assert wb({"Properties": {"BrushComponent": {"Properties": {}}}}) is None; ok += 1
    print("%d of 5 checks passed" % ok)


if __name__ == "__main__":
    main()
