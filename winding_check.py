"""Floors wound as ceilings (FR-CWLv9d / FR-CanyonWIP4, 2026-12-26).

A placed complex-as-simple mesh is a ONE-SIDED triangle mesh in the game: a pawn passes through a face from its back side.  UE winds front faces
clockwise, so the plain cross product (b-a)x(c-a) computed in UE coordinates points to the BACK: a triangle with cross.z > 0 faces DOWN, with
cross.z < 0 faces UP.  The ring floor of SM_Tuba_Tower_TopBit (cross.z > 0) is a ceiling for the physics: the author's nodes stand on it, a pawn
falls through it (the original engine's scene queries were two-sided).  Pure functions here; winding_qa.py feeds them from the editor.

facing(a, b, c)            -> "UP" | "DOWN" | None (vertical or degenerate)
floor_under(px, py, pz, tris, below=45.0, above=15.0)  -> (z, facing) of the highest horizontal-ish triangle over (px, py) within [pz-below, pz+above]
judge(points, tris)        -> list of the points whose floor is wound DOWN with no UP face of the same mesh within 25 uu of it
"""
import math

def facing(a, b, c, min_nz=0.5):
    ux, uy, uz = b[0] - a[0], b[1] - a[1], b[2] - a[2]; vx, vy, vz = c[0] - a[0], c[1] - a[1], c[2] - a[2]
    nx, ny, nz = uy * vz - uz * vy, uz * vx - ux * vz, ux * vy - uy * vx
    ln = math.sqrt(nx * nx + ny * ny + nz * nz)
    if ln < 1e-9 or abs(nz / ln) < min_nz: return None
    return "DOWN" if nz > 0 else "UP"

def _z_at(px, py, a, b, c):
    den = (b[1] - c[1]) * (a[0] - c[0]) + (c[0] - b[0]) * (a[1] - c[1])
    if abs(den) < 1e-9: return None
    l1 = ((b[1] - c[1]) * (px - c[0]) + (c[0] - b[0]) * (py - c[1])) / den
    l2 = ((c[1] - a[1]) * (px - c[0]) + (a[0] - c[0]) * (py - c[1])) / den; l3 = 1 - l1 - l2
    if min(l1, l2, l3) < -1e-6: return None
    return l1 * a[2] + l2 * b[2] + l3 * c[2]

def floors_under(px, py, pz, tris, below=45.0, above=15.0):
    """All (z, facing) of horizontal-ish triangles over (px, py) with z in [pz-below, pz+above], highest first."""
    out = []
    for a, b, c in tris:
        f = facing(a, b, c)
        if f is None: continue
        z = _z_at(px, py, a, b, c)
        if z is not None and pz - below <= z <= pz + above: out.append((z, f))
    return sorted(out, key=lambda t: -t[0])

def judge(points, tris):
    """points: [(x, y, z, kind)], tris: [((x,y,z),(x,y,z),(x,y,z))] of ONE mesh in world space."""
    bad = []
    for (x, y, z, kind) in points:
        fl = floors_under(x, y, z, tris)
        if not fl: continue
        top = fl[0]
        if top[1] == "DOWN" and not any(f == "UP" and abs(zz - top[0]) < 25.0 for zz, f in fl):
            bad.append((x, y, z, kind, round(top[0])))
    return bad

def points_from_dump(actors):
    """The author's reach points (UTReachSpec JumpStart/JumpEnd) of an actor dump (a list of dicts) as [[x, y, z, 'reach'], ...]."""
    pts = {}
    for a in actors:
        if str(a.get("Type", "")).startswith("UTReachSpec"):
            pr = a.get("Properties") or {}
            for k in ("JumpStart", "JumpEnd"):
                v = pr.get(k)
                if v and "X" in v: pts[(round(v["X"]), round(v["Y"]), round(v["Z"]))] = 1
    return [[x, y, z, "reach"] for (x, y, z) in sorted(pts)]

if __name__ == "__main__":      # winding_check.py <actors.json> <out points.json>
    import json, sys
    out = points_from_dump(json.load(open(sys.argv[1]))); json.dump(out, open(sys.argv[2], "w")); print(len(out))


# ---- the repair (winding_fix.py): turn a floor that is wound as a ceiling, only where the collision needs it ---------------------------------
def tri_facing_z(a, b, c):
    """Signed unit normal z of the triangle (UE winding: > 0 faces DOWN).  0.0 for a degenerate triangle."""
    ux, uy, uz = b[0] - a[0], b[1] - a[1], b[2] - a[2]; vx, vy, vz = c[0] - a[0], c[1] - a[1], c[2] - a[2]
    nx, ny, nz = uy * vz - uz * vy, uz * vx - ux * vz, ux * vy - uy * vx
    ln = math.sqrt(nx * nx + ny * ny + nz * nz)
    return 0.0 if ln < 1e-9 else nz / ln

def seed_triangles(points, tris):
    """Indices of the triangles a bad point stands on: the top face under each point whose facing is DOWN with no UP face of the mesh within 25 uu of it (judge()'s rule)."""
    seeds = set()
    for (x, y, z, kind) in points:
        best = None
        for i, (a, b, c) in enumerate(tris):
            f = facing(a, b, c)
            if f is None: continue
            zz = _z_at(x, y, a, b, c)
            if zz is None or not (z - 45.0 <= zz <= z + 15.0): continue
            if best is None or zz > best[0]: best = (zz, f, i)
        if best is None or best[1] != "DOWN": continue
        if any(f == "UP" and abs(zz - best[0]) < 25.0 for zz, f in floors_under(x, y, z, tris)): continue
        seeds.add(best[2])
    return seeds

def region_to_mirror(tris, seeds, min_nz=0.5):
    """The triangles to add a reversed copy of: the seeds and every DOWN-facing, walkable-steep (|nz| >= min_nz) triangle connected to them across a shared edge.
    A wall (|nz| < min_nz) or an UP-wound face ends the region, so a ceiling of another room, a thin plate's underside and the normal floors are never touched."""
    def key(p): return (round(p[0], 1), round(p[1], 1), round(p[2], 1))
    edges = {}
    for i, (a, b, c) in enumerate(tris):
        k = [key(a), key(b), key(c)]
        for e in ((k[0], k[1]), (k[1], k[2]), (k[2], k[0])):
            edges.setdefault(frozenset(e), []).append(i)
    ok = lambda i: tri_facing_z(*tris[i]) >= min_nz
    out, todo = set(), [i for i in seeds if ok(i)]
    while todo:
        i = todo.pop()
        if i in out: continue
        out.add(i)
        a, b, c = tris[i]; k = [key(a), key(b), key(c)]
        for e in ((k[0], k[1]), (k[1], k[2]), (k[2], k[0])):
            for j in edges.get(frozenset(e), []):
                if j not in out and ok(j): todo.append(j)
    return out
