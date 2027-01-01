"""test_cc_check.py - synthetic test of the cooked collision reader and the verdict rules (no game data needed).
Body layout as cooked by UE 5.9: N, N x 3 float32, flag (0/1 = 16/32 bit indices), T, T x 3 indices, bounds (6 float32).
Nav layout: N, N x 3 float64, M, M x int32 indices.  The numbers of the LavaGiant BSP_4 mesh (499 body triangles; nav empty stub of 124 bytes in the
bad cook against 499 nav triangles in the good one) are used as the shape of the cases."""
import struct, sys, os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import cooked_coll as cc, cc_check

def body(verts, tris, wide=False):
    b = bytearray(b"\0" * 113) + struct.pack("<i", len(verts)) + b"".join(struct.pack("<3f", *v) for v in verts)
    b += struct.pack("<ii", 1 if wide else 0, len(tris)) + b"".join(struct.pack("<3I" if wide else "<3H", *t) for t in tris)
    bb = (min(v[0] for v in verts), min(v[1] for v in verts), min(v[2] for v in verts), max(v[0] for v in verts), max(v[1] for v in verts), max(v[2] for v in verts))
    return bytes(b + struct.pack("<6f", *bb) + b"\0" * 64)

def nav(tris, verts):
    soup = [verts[i] for t in tris for i in t]
    return b"\0" * 40 + struct.pack("<i", len(soup)) + b"".join(struct.pack("<3d", *v) for v in soup) + struct.pack("<i", len(soup)) + b"".join(struct.pack("<i", i) for i in range(len(soup)))

V = [(0, 0, 0), (100, 0, 0), (100, 100, 0), (0, 100, 0), (0, 0, 50)]; T = [(0, 1, 2), (0, 2, 3), (0, 1, 4)]
for wide in (False, True):
    m = cc.find_trimesh(body(V, T, wide)); assert len(m) == 1 and m[0]["n"] == 5 and m[0]["t"] == 3, wide
bad = bytearray(body(V, T)); bad[-80] ^= 0xff          # bounds no longer match the vertices: not accepted, never 'same'
assert cc.find_trimesh(bytes(bad)) == []
n = cc.find_nav(nav(T, V)); assert len(n) == 1 and n[0]["t"] == 3
assert cc.find_nav(b"\0" * 124) == []

def summ(body_tris, render, nav_tris, status="ok"):
    s = dict(status=status, meshes=[dict(t=body_tris, n=1, bounds=(0,) * 6, v=(), ix=())] if body_tris else [], nav_len=500 if nav_tris else 124, nav_tris=nav_tris, render_tris=render, render=None)
    return s
# body == render: ok; nav 0 with body > 0: EMPTY; nav < body: REDUCED; no render count: not judged; empty body with render: NOCOLL
assert cc_check.judge(summ(499, 499, 499), "x")[:2] == ("ok", "ok")
assert cc_check.judge(summ(499, 499, 0), "x")[:2] == ("ok", "EMPTY")
assert cc_check.judge(summ(499, 499, 200), "x")[:2] == ("ok", "REDUCED")
assert cc_check.judge(summ(499, None, 499), "x")[0] == "notjudged"
assert cc_check.judge(dict(status="empty", meshes=[], nav_len=124, nav_tris=0, render_tris=282), "x")[0] == "NOCOLL"
assert cc_check.judge(dict(status="empty", meshes=[], nav_len=124, nav_tris=0, render_tris=0), "x")[0] == "ok"      # every section has collision switched off: a setting
assert cc_check.judge(dict(status="unreadable", meshes=[]), "x")[0] == "notjudged"
# build guard: LavaGiant good cook passes, the shared-cache cook (nav empty in 4 BSP meshes) fails, a missing player triangle fails, no verdict is trouble
good = [("a", "ok", "ok"), ("b", "ok", "ok")]
assert cc_check.guard_code(good) == 0
assert cc_check.guard_code(good + [("c", "ok", "EMPTY")]) == 1
assert cc_check.guard_code(good + [("c", "ok", "REDUCED")]) == 1
assert cc_check.guard_code(good + [("c", "MISSING", "ok")]) == 1
assert cc_check.guard_code(good + [("c", "notjudged", "ok")]) == 3
assert cc_check.guard_code(good + [("c", "notjudged", "ok"), ("d", "MISSING", "ok")]) == 1
assert cc_check.guard_code(good + [("c", "NOCOLL", "ok")]) == 0
# a collision-only mesh (convex hulls only): ok when every render triangle lies on a cooked hull that comes from an authored element
H = [(0, 0, 0), (100, 0, 0), (0, 100, 0), (0, 0, 100)]; F = (0, 1, 2, 0, 1, 3, 0, 2, 3, 1, 2, 3)
def hull_body(authored, cooked):
    b = b"\0" * 16
    for h in authored: b += struct.pack("<i", len(h)) + b"".join(struct.pack("<3d", *v) for v in h)
    b += b"\0" * 16
    for h in cooked: b += struct.pack("<i", len(h)) + b"".join(struct.pack("<3f", *v) for v in h)
    return b + b"\0" * 16
def rnd(verts, ix): return dict(pos=tuple(x for v in verts for x in v), ix=ix)
B = hull_body([H], [H])
assert len(cc.find_hulls(B, rnd(H, F))) == 1
assert cc.find_hulls(B, rnd(H + [(500, 500, 500)], F + (0, 1, 4))) is None      # a visible triangle off every hull
assert cc.find_hulls(hull_body([], [H]), rnd(H, F)) is None                     # no authored element: stray float data is not a hull
assert cc.find_hulls(hull_body([H], []), rnd(H, F)) is None                     # nothing cooked
assert cc.find_hulls(B, None) is None
def conv(nav_tris): return dict(status="convex", meshes=[], hulls=[], nav_len=500, nav_tris=nav_tris, render_tris=4, render=None)
assert cc_check.judge(conv(4), "x")[:4] == ("ok", "ok", 4, 4)
assert cc_check.judge(conv(0), "x")[1] == "EMPTY"
assert cc_check.judge(conv(2), "x")[1] == "REDUCED"
# collision_ok.tsv writer: one line per (map, sha256), newest wins, replaced lines to the history file
import tempfile
d = tempfile.mkdtemp(); p = os.path.join(d, "x.tsv")
cc_check.write_row(p, "A\ts1\tcomplete\t1"); cc_check.write_row(p, "B\ts2\tcomplete\t2"); cc_check.write_row(p, "A\ts1\tMISSING\t1"); cc_check.write_row(p, "A\ts9\tcomplete\t1")
rows = [l for l in open(p).read().splitlines() if not l.startswith("#")]
assert rows == ["B\ts2\tcomplete\t2", "A\ts1\tMISSING\t1", "A\ts9\tcomplete\t1"], rows
assert open(os.path.join(d, "x.history.tsv")).read() == "A\ts1\tcomplete\t1\n"
print("ok")

# a hairline is dropped by the cook however long it is (FR-RicSim_Bathroom); a narrow but real strip is not
assert cc_check.width(((0, 0, 0), (30760, 0, 0), (15000, 0.00007, 0))) < cc_check.WIDTH_MIN
assert cc_check.width(((0, 0, 0), (100, 0, 0), (50, 0.5, 0))) >= cc_check.WIDTH_MIN
