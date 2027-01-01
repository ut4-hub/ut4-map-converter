"""author_hulls.py (pure) - where a recovered mesh's own render triangles are not the floor its author had.

A mesh brought over from the source pak collides with its render triangles (complex-as-simple).  The author's pawn walked on
the mesh's simple collision.  Where his hull stands well above the triangles (FR-RicSim_Bathroom-v01: a trash bag scaled 25x,
800 uu between hull and surface) the floor is gone and pawns fall.  spline_bodies.py adds the author's hulls as a hidden body."""
import hull_env

RISE_MIN = 60.0      # uu at the component's scale: less than a step and a half is a pawn standing a little low, not a hole
GRID = 12
HOLE_MIN = 8         # samples of GRID x GRID with hull and no triangle at all: the author's floor reaches past the surface

def hulls_of(collision):
    """convex and box elements of a mesh's collision (mesh-local), [] when the author's mesh collides with its triangles"""
    c = collision or {}
    flag = str(c.get("CollisionTraceFlag", ""))
    prof = str((c.get("DefaultInstance") or {}).get("CollisionProfileName", ""))
    if "ComplexAsSimple" in flag or any(w in prof for w in ("NoCollision", "Overlap", "Trigger")):
        return []
    ag = c.get("AggGeom") or {}
    def pts(e, vs):
        t = ((e.get("Transform") or {}).get("Translation")) or {}
        s = ((e.get("Transform") or {}).get("Scale3D")) or {}
        return [tuple(float(v[k]) * float(s.get(k, 1.0)) + float(t.get(k, 0.0)) for k in "XYZ") for v in vs]
    out = [pts(e, e.get("VertexData") or []) for e in ag.get("ConvexElems") or []]
    for b in ag.get("BoxElems") or []:
        cen = b.get("Center") or {}
        if any(abs(float(v)) > 0.01 for k, v in (b.get("Rotation") or {}).items() if k in ("Pitch", "Yaw", "Roll")):
            continue
        h = [float(b.get(k, 0.0)) / 2 for k in "XYZ"]
        out.append([tuple(float(cen.get(a, 0.0)) + s[i] * h[i] for i, a in enumerate("XYZ"))
                    for s in [(x, y, z) for x in (-1, 1) for y in (-1, 1) for z in (-1, 1)]])
    return [h for h in out if len(h) >= 4]

def render_top(positions, indices, x, y):
    best = None
    for k in range(0, len(indices) - 2, 3):
        a, b, c = positions[indices[k]], positions[indices[k + 1]], positions[indices[k + 2]]
        d = (b[1] - c[1]) * (a[0] - c[0]) + (c[0] - b[0]) * (a[1] - c[1])
        if abs(d) < 1e-9:
            continue
        u = ((b[1] - c[1]) * (x - c[0]) + (c[0] - b[0]) * (y - c[1])) / d
        v = ((c[1] - a[1]) * (x - c[0]) + (a[0] - c[0]) * (y - c[1])) / d
        if u >= -1e-6 and v >= -1e-6 and u + v <= 1 + 1e-6:
            z = u * a[2] + v * b[2] + (1 - u - v) * c[2]
            if best is None or z > best:
                best = z
    return best

def worst_rise(hulls, positions, indices, scale_z):
    """-> (rise in uu, (x, y, hull top z)) of the sample where the author's hull is highest over the triangles, else (0, None).
    A sample with no triangle under it counts from the mesh's lowest point (there is nothing to stand on at all)."""
    if not hulls or not positions:
        return 0.0, None
    pts = [p for h in hulls for p in h]
    x0, x1 = min(p[0] for p in pts), max(p[0] for p in pts)
    y0, y1 = min(p[1] for p in pts), max(p[1] for p in pts)
    floor = min(p[2] for p in positions)
    best, at, holes = 0.0, None, []
    for i in range(GRID):
        x = x0 + (x1 - x0) * (i + 0.5) / GRID
        for j in range(GRID):
            y = y0 + (y1 - y0) * (j + 0.5) / GRID
            top = hull_env.top_z(hulls, x, y)
            if top is None:
                continue
            r = render_top(positions, indices, x, y)
            if r is None:
                holes.append((x, y, top))
            rise = (top - (floor if r is None else r)) * abs(scale_z)
            if rise > best:
                best, at = rise, (x, y, top)
    if best < RISE_MIN and len(holes) >= HOLE_MIN:       # a thin surface: nothing under the author's feet there at all
        return RISE_MIN, holes[len(holes) // 2]
    return best, at
