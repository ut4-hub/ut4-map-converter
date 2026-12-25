"""Offline test of hull_geom.py (no editor):  python3 test_hull_geom.py [hulls.json.gz]

Synthetic hulls always; with a corpus file ({map: [[type, [[x, y, z], ...]], ...]}, from the dumps'
BrushBodySetup ConvexElems) every hull of up to 24 vertices is compared with the brute-force oracle.
"""
import sys, math, random, time, json, gzip
import hull_geom as hg

def plane_w(n, poly):
    return max(n[0] * p[0] + n[1] * p[1] + n[2] * p[2] for p in poly)

def check(name, pts, want_faces=None):
    st = {}
    f = hg.hull_faces(pts, stats=st)
    assert "fast" in st, "%s: fast path not taken %s" % (name, st)
    for n, poly in f:                         # every face supports the hull
        w = plane_w(n, poly)
        assert max(n[0] * p[0] + n[1] * p[1] + n[2] * p[2] - w for p in pts) < 1e-6, name
        assert len(poly) >= 3
    if want_faces is not None:
        assert len(f) == want_faces, "%s: %d faces, want %d" % (name, len(f), want_faces)
    used = set(p for _n, poly in f for p in poly)
    return f, used

def subset_of_brute(name, pts):
    f = hg.hull_faces(pts); b = hg.hull_faces_brute(pts)
    for n, poly in f:
        w = plane_w(n, poly)
        assert any(n[0] * m[0] + n[1] * m[1] + n[2] * m[2] > 0.9999 and abs(plane_w(m, bp) - w) < 1.0 for m, bp in b), \
            "%s: a fast face is not a brute face" % name
    return len(f), len(b)

box = [(x, y, z) for x in (-100.0, 100.0) for y in (-50.0, 50.0) for z in (0.0, 300.0)]
check("box", box, 6)
check("box + welded doubles", box + [(100.0, 50.0, 300.02), (-100.0, -50.0, 0.01)], 6)
check("box + points on faces and edges", box + [(0.0, 0.0, 300.0), (100.0, 0.0, 150.0), (100.0, 50.0, 150.0)], 6)
cyl = [(200 * math.cos(2 * math.pi * i / 32), 200 * math.sin(2 * math.pi * i / 32), z) for i in range(32) for z in (0.0, 500.0)]
check("cylinder 32", cyl, 34)
random.seed(7)
sph = []
for _ in range(600):
    v = [random.gauss(0, 1) for _ in range(3)]; l = math.sqrt(sum(c * c for c in v))
    sph.append(tuple(400 * c / l for c in v))
t = time.time(); f, used = check("sphere 600", sph); dt = time.time() - t
assert len(used) == 600 and dt < 5.0, (len(used), dt)
for name, pts in (("box", box), ("cyl", cyl[:24])):
    subset_of_brute(name, pts)
print("synthetic OK (sphere 600 verts: %d faces in %.2fs)" % (len(f), dt))

if len(sys.argv) > 1:
    D = json.load(gzip.open(sys.argv[1], "rt"))
    n = nb = 0; st = {}
    for name, hs in D.items():
        for typ, pts in hs:
            pts = [tuple(p) for p in pts]
            if len(pts) < 4:
                continue
            hg.hull_faces(pts, stats=st)
            if len(pts) <= 24 and len(set(pts)) >= 4:
                a, b = subset_of_brute("%s %s" % (name, typ), pts); n += 1; nb += b >= a
    print("corpus OK: %d hulls compared with brute (fast faces all present; brute has >= as many in %d), paths %s" % (n, nb, st))
