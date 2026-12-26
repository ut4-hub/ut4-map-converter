"""hull_geom.py - faces of a convex hull from its vertex set, fast.

rebuild_bv_from_hulls.py and faithful_restore.py both turned a baked convex
element (KConvexElem.VertexData) into face polygons by testing EVERY point
triple as a supporting plane against EVERY point: O(n^4) in pure Python.
Fine for a box (n=8), 100 minutes for FR-Chill_V2's two 560-vertex round
hulls, and on such a hull it emitted tens of thousands of overlapping
near-duplicate faces (68,556 faces / 1.79 M triangles for 1,129 hulls).

hull_faces() here builds the hull incrementally (O(n * faces)), then merges
the triangles that share a plane into one polygon, with the same tolerance
and the same output convention as the old code: every face is the set of
input points within EPS of a supporting plane, wound around the face centre,
normal outward.  The result is checked (every face plane supporting, surface
closed); a hull that fails the check goes through the old brute-force path.

Pure Python, no unreal import: tests run offline (tests/test_hull_geom.py).
"""
import math

EPS = 0.5          # coplanarity tolerance of a face (uu), as the old code
BRUTE_MAX = 80     # the brute-force fallback is only affordable up to here


def _plane(a, b, c):
    ux, uy, uz = b[0] - a[0], b[1] - a[1], b[2] - a[2]
    vx, vy, vz = c[0] - a[0], c[1] - a[1], c[2] - a[2]
    nx, ny, nz = uy * vz - uz * vy, uz * vx - ux * vz, ux * vy - uy * vx
    ln = math.sqrt(nx * nx + ny * ny + nz * nz)
    if ln < 1e-9:
        return None
    nx, ny, nz = nx / ln, ny / ln, nz / ln
    return nx, ny, nz, nx * a[0] + ny * a[1] + nz * a[2], ln


GRID = 1024.0      # hull topology is computed on integers (1/1024 uu): exact predicates


def hull_tris(pts):
    """Triangles of the convex hull of pts as [((i, j, k) into pts, outward,
    (nx, ny, nz, w) unit plane, doubled area)], or None when the points are degenerate (coplanar / fewer than 4 distinct).
    Incremental hull with EXACT integer arithmetic and strict visibility: a
    point lying in a face's plane does not see that face, which is the rule
    that keeps the surface valid on boxes, prisms and cylinders (a tolerance
    there builds flipped triangles)."""
    ip, first = [], {}
    for idx, p in enumerate(pts):
        q = (int(round(p[0] * GRID)), int(round(p[1] * GRID)), int(round(p[2] * GRID)))
        if q not in first:
            first[q] = idx
            ip.append(q)
    back = [first[q] for q in ip]
    n = len(ip)
    if n < 4:
        return None
    def sub(a, b):
        return (a[0] - b[0], a[1] - b[1], a[2] - b[2])
    def cross(u, v):
        return (u[1] * v[2] - u[2] * v[1], u[2] * v[0] - u[0] * v[2], u[0] * v[1] - u[1] * v[0])
    def dot(u, v):
        return u[0] * v[0] + u[1] * v[1] + u[2] * v[2]
    i0 = min(range(n), key=lambda i: ip[i])
    i1 = max(range(n), key=lambda i: dot(sub(ip[i], ip[i0]), sub(ip[i], ip[i0])))
    if i1 == i0:
        return None
    d01 = sub(ip[i1], ip[i0])
    def line_d2(i):
        c = cross(sub(ip[i], ip[i0]), d01)
        return dot(c, c)
    i2 = max(range(n), key=line_d2)
    if line_d2(i2) == 0:
        return None
    nrm = cross(d01, sub(ip[i2], ip[i0]))
    i3 = max(range(n), key=lambda i: abs(dot(nrm, sub(ip[i], ip[i0]))))
    d3 = dot(nrm, sub(ip[i3], ip[i0]))
    if d3 == 0:
        return None
    faces = {}                      # (i, j, k) -> (integer normal, offset)
    edge2face = {}                  # directed edge -> its face
    def add(i, j, k):
        nn = cross(sub(ip[j], ip[i]), sub(ip[k], ip[i]))
        if nn == (0, 0, 0) or (i, j) in edge2face or (j, k) in edge2face or (k, i) in edge2face:
            return False
        faces[(i, j, k)] = (nn, dot(nn, ip[i]))
        edge2face[(i, j)] = edge2face[(j, k)] = edge2face[(k, i)] = (i, j, k)
        return True
    if d3 > 0:                      # i3 above (i0, i1, i2): flip the base
        base = [(i0, i2, i1), (i0, i1, i3), (i1, i2, i3), (i2, i0, i3)]
    else:
        base = [(i0, i1, i2), (i1, i0, i3), (i2, i1, i3), (i0, i2, i3)]
    for f in base:
        if not add(*f):
            return None
    used = {i0, i1, i2, i3}
    c4 = tuple(sum(ip[i][q] for i in used) for q in range(3))        # 4 * centroid
    def far(i):
        v = (4 * ip[i][0] - c4[0], 4 * ip[i][1] - c4[1], 4 * ip[i][2] - c4[2])
        return -dot(v, v)
    for i in sorted((i for i in range(n) if i not in used), key=far):   # farthest first: fat hulls early
        p = ip[i]
        vis = set(f for f, (nn, w) in faces.items() if nn[0] * p[0] + nn[1] * p[1] + nn[2] * p[2] > w)
        if not vis:
            continue                # inside the hull or on its surface
        horizon = []
        for (a, b, c) in vis:
            for e in ((a, b), (b, c), (c, a)):
                if edge2face.get((e[1], e[0])) not in vis:
                    horizon.append(e)
        for f in vis:
            del faces[f]
            a, b, c = f
            del edge2face[(a, b)], edge2face[(b, c)], edge2face[(c, a)]
        for (a, b) in horizon:
            if not add(a, b, i):
                return None
    out = []
    for (a, b, c), (nn, w) in faces.items():
        # plane from the exact integer normal: a float cross product of a sliver triangle can flip
        ln = math.sqrt(float(nn[0]) ** 2 + float(nn[1]) ** 2 + float(nn[2]) ** 2)
        out.append(((back[a], back[b], back[c]), (nn[0] / ln, nn[1] / ln, nn[2] / ln, w / ln / GRID), ln))
    return out


def _closed(tris):
    edges = set()
    for (p, q, r), _pl, _ar in tris:
        for e in ((p, q), (q, r), (r, p)):
            if e in edges:
                return False
            edges.add(e)
    return all((e[1], e[0]) in edges for e in edges)


def _wind(onpl, nx, ny, nz):
    gx = sum(p[0] for p in onpl) / len(onpl)
    gy = sum(p[1] for p in onpl) / len(onpl)
    gz = sum(p[2] for p in onpl) / len(onpl)
    ux, uy, uz = onpl[0][0] - gx, onpl[0][1] - gy, onpl[0][2] - gz
    ul = math.sqrt(ux * ux + uy * uy + uz * uz) or 1.0
    ux, uy, uz = ux / ul, uy / ul, uz / ul
    vx, vy, vz = ny * uz - nz * uy, nz * ux - nx * uz, nx * uy - ny * ux
    def ang(p):
        dx, dy, dz = p[0] - gx, p[1] - gy, p[2] - gz
        return math.atan2(dx * vx + dy * vy + dz * vz, dx * ux + dy * uy + dz * uz)
    return sorted(onpl, key=ang)


def hull_faces_brute(pts, eps=EPS):
    """The original O(n^4) extraction (kept as fallback and as the test oracle)."""
    n = len(pts)
    faces, seen = [], set()
    for i in range(n):
        for j in range(i + 1, n):
            for k in range(j + 1, n):
                pl = _plane(pts[i], pts[j], pts[k])
                if pl is None or pl[4] < 1e-4:
                    continue
                nx, ny, nz, w, _ = pl
                ds = [nx * p[0] + ny * p[1] + nz * p[2] - w for p in pts]
                mx, mn = max(ds), min(ds)
                if mx > eps and mn < -eps:
                    continue
                if mx > eps:
                    nx, ny, nz, w = -nx, -ny, -nz, -w
                key = (round(nx, 3), round(ny, 3), round(nz, 3), round(w, 1))
                if key in seen:
                    continue
                seen.add(key)
                onpl = [p for p in pts if abs(nx * p[0] + ny * p[1] + nz * p[2] - w) <= eps]
                if len(onpl) < 3:
                    continue
                faces.append(((nx, ny, nz), _wind(onpl, nx, ny, nz)))
    return faces


def hull_faces(pts, eps=EPS, stats=None):
    """[(outward normal, [points wound around the face])] for the convex hull
    whose vertices are pts.  stats (dict) counts which path produced it."""
    def count(k):
        if stats is not None:
            stats[k] = stats.get(k, 0) + 1
    pts = [tuple(float(c) for c in p) for p in pts]
    uniq = list(dict.fromkeys(pts))
    tris = hull_tris(uniq) if len(uniq) >= 4 else None
    faces = None
    if tris and _closed(tris):
        planes = sorted(tris, key=lambda t: -t[2])  # largest triangle seeds its face
        done = set()
        faces = []
        ok = True
        for tri, (nx, ny, nz, w), _ar in planes:
            if tri in done:
                continue
            ds = [nx * p[0] + ny * p[1] + nz * p[2] - w for p in uniq]
            if max(ds) > eps:                       # not a supporting plane: hull is wrong
                ok = False
                break
            on = set(i for i, d in enumerate(ds) if d >= -eps)
            for t2, (mx, my, mz, _w), _a2 in planes:
                if t2 not in done and t2[0] in on and t2[1] in on and t2[2] in on \
                        and mx * nx + my * ny + mz * nz > 0.0:
                    done.add(t2)
            done.add(tri)
            onpl = [uniq[i] for i in sorted(on)]
            if len(onpl) >= 3:
                faces.append(((nx, ny, nz), _wind(onpl, nx, ny, nz)))
        if not ok or len(faces) < 4:
            faces = None
    if faces is not None:
        count("fast")
        return faces
    if len(pts) <= BRUTE_MAX:
        count("brute")
        return hull_faces_brute(pts, eps)
    count("failed")
    return []


REDUNDANT_TOL = 32.0   # uu
WALKABLE_NZ = 0.7      # a face with this much upward normal can be stood on
WALK_PROUD = 8.0       # uu: an upward face higher than this above the larger hull is a ledge, it stays


def _bbox_volume(pts):
    lo = [min(p[k] for p in pts) for k in range(3)]; hi = [max(p[k] for p in pts) for k in range(3)]
    return (hi[0] - lo[0]) * (hi[1] - lo[1]) * (hi[2] - lo[2])


def redundant_hulls(hulls, tol=None, stats=None):
    """Indexes of the hulls of ONE volume that add nothing: every point lies within tol uu of a larger (kept) hull of the same volume.
    hulls = list of point lists.  FR-SteakIsland BlockingVolume_6: a 480-point dome plus a 9-point sliver whose points lie on the dome's
    surface (14 uu proud).  As one brush the pair gave the BSP overlapping polygons and the volume's body grew over the whole level
    (a flat top at z 3758 twenty thousand uu away, bots stood inside it); each hull alone is bounded, and so is a brush of the dome only."""
    tol = REDUNDANT_TOL if tol is None else tol
    pts_of = [[tuple(float(c) for c in p) for p in h] for h in hulls]
    order = sorted((i for i in range(len(hulls)) if len(set(pts_of[i])) >= 4), key=lambda i: -_bbox_volume(pts_of[i]))
    kept, planes, drop = [], {}, []
    for i in order:
        pts = pts_of[i]
        out = lambda j, p: max(n[0] * p[0] + n[1] * p[1] + n[2] * p[2] - w for n, w in planes[j])
        host = [j for j in kept if all(out(j, p) <= tol for p in pts)]
        if host:
            # a ledge or step must stay: a walkable (upward) face of the candidate may not stand more than WALK_PROUD above the host hull
            up = [p for n, poly in hull_faces(pts, stats=stats) if n[2] >= WALKABLE_NZ for p in poly]
            if any(all(out(j, p) <= WALK_PROUD for p in up) for j in host):
                drop.append(i)
                continue
        fs = hull_faces(pts, stats=stats)
        if not fs:
            kept.append(i); planes[i] = [((0.0, 0.0, 1.0), 1e30)]      # no faces: cannot absorb anything
            continue
        planes[i] = [(n, max(n[0] * p[0] + n[1] * p[1] + n[2] * p[2] for p in poly)) for n, poly in fs]
        kept.append(i)
    return sorted(drop)
