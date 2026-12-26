"""hull_env.py - the height of the author's convex hull(s) above a point, from his own hull file (no engine import).

The stairs check flags a pawn that hovers more than 35 uu above the visible tread.  When the author's own hull is on
the mesh, a smooth ramp envelope is what the original player stood on: the hover is authentic IF the pawn stands on
that envelope.  This module computes the envelope height independently from the author's vertex data, so the check
compares the engine's sweep with the file, not with itself: a hull put at the wrong place or scale gives another
height and the check still fails."""
import hull_geom

TOL = 8.0          # uu: the r=8 probe sphere rides the surface; "within a few units"


def _inside(tri, x, y, eps=1e-6):
    (ax, ay), (bx, by), (cx, cy) = tri
    d = (by - cy) * (ax - cx) + (cx - bx) * (ay - cy)
    if abs(d) < 1e-12:
        return False
    u = ((by - cy) * (x - cx) + (cx - bx) * (y - cy)) / d
    v = ((cy - ay) * (x - cx) + (ax - cx) * (y - cy)) / d
    return u >= -eps and v >= -eps and u + v <= 1 + eps


def top_z(hulls, x, y):
    """Highest surface z of any hull above (x, y) in the hull's own space, or None when no hull covers the point."""
    best = None
    for pts in hulls:
        tris = hull_geom.hull_tris(pts)
        if not tris:
            continue
        for (i, j, k), (nx, ny, nz, w), _ in tris:
            if nz <= 1e-6:
                continue
            if _inside(((pts[i][0], pts[i][1]), (pts[j][0], pts[j][1]), (pts[k][0], pts[k][1])), x, y):
                z = (w - nx * x - ny * y) / nz
                if best is None or z > best:
                    best = z
    return best


def authentic(hulls_local, local_xy, to_world_z, observed_world_z, tol=TOL):
    """True when the pawn's observed surface height equals the author's envelope within tol.  to_world_z maps the
    local envelope height to world z (the caller owns the transform)."""
    z = top_z(hulls_local, local_xy[0], local_xy[1])
    if z is None or observed_world_z is None:
        return False
    return abs(to_world_z(z) - observed_world_z) <= tol
