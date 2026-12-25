"""Offline test of uv_match.py (no editor):  python3 test_uv_match.py [mesh.json ...]

Synthetic cases always.  With mesh JSONs of a mapsrc bundle (meshes/*.json): the asset is simulated as the converter
builds it (float32 positions + UV0, triangles in source order), matched, and the lightmap channel that would be
written is compared with the author's; the old corner-by-corner rule is run beside it for the record.
"""
import sys, json
import uv_match as um

def tri_corners(src, order=None):
    out = []
    for n in range(0, len(src.idx) - 2, 3):
        ii = src.idx[n:n + 3]
        if order: ii = [ii[k] for k in order]
        out.append([([um.f32(x) for x in src.pos[i]], [um.f32(x) for x in src.ch[0][i]]) for i in ii])
    return out

# 1. a lightmap seam: vertices 1 and 4 (and 2 and 5) share position + UV0, differ in channel 1
J = {"positions": [[0, 0, 0], [1, 0, 0], [1, 1, 0], [2, 0, 0], [1, 0, 0], [1, 1, 0]],
     "uvChannels": [[[0, 0], [.5, 0], [.5, .5], [1, 0], [.5, 0], [.5, .5]],
                    [[0, 0], [.2, 0], [.2, .2], [.9, 0], [.6, 0], [.6, .2]]],
     "indices": [0, 1, 2, 4, 3, 5]}
s = um.Source(J)
a, st = s.match(tri_corners(s))
assert st["unmatched"] == 0 and a == [(0, 1, 2), (4, 3, 5)], (a, st)          # the old rule gave (1, 3, 2) for the 2nd
a, st = s.match(tri_corners(s, order=(2, 0, 1)))                             # corner order inside a triangle is free
assert a == [(2, 0, 1), (5, 4, 3)], a
# 2. float32 against the JSON's decimals at a rounding boundary: 0.125 is exact, 20.879095 / 0.35009766 are not
J2 = {"positions": [[153.2916, 20.879095, -646.5611], [0.005, 0.015, 0.025], [10.005, 3.335, 7.445]],
      "uvChannels": [[[0.026947021, 0.35009766], [0.00005, 0.00015], [0.12345, 0.99995]], [[.1, .1], [.2, .2], [.3, .3]]], "indices": [0, 1, 2]}
s2 = um.Source(J2); a, st = s2.match(tri_corners(s2)); assert st["unmatched"] == 0 and a == [(0, 1, 2)], (a, st)
# 3. a triangle that is not in the source: unmatched, with the reason per corner
c = tri_corners(s); c.append([([0, 0, 0], [0.0, 0.0]), ([1, 0, 0], [.7, .7]), ([9, 9, 9], [0.0, 0.0])])
a, st = s.match(c); assert a[2] is None and st["unmatched"] == 1 and st["by_pos_only"] == 1 and st["no_source"] == 1, st
# 4. stacked duplicates (same three corners, other lightmap UVs) are handed out in source order
J4 = {"positions": [[0, 0, 0], [1, 0, 0], [0, 1, 0]] * 2, "uvChannels": [[[0, 0], [1, 0], [0, 1]] * 2, [[0, 0], [.4, 0], [0, .4], [.5, .5], [.9, .5], [.5, .9]]], "indices": [0, 1, 2, 3, 4, 5]}
s4 = um.Source(J4); a, st = s4.match(tri_corners(s4)); assert a == [(0, 1, 2), (3, 4, 5)] and st["duplicates"] == 1, (a, st)
# 5. differing(): a channel that is not the author's is seen
uvs = [[{1: s.ch[1][i]} for i in t] for t in a] if False else [[{1: J["uvChannels"][1][i]} for i in t] for t in [(0, 1, 2), (4, 3, 5)]]
a, st = s.match(tri_corners(s)); assert s.differing(a, uvs, [1]) == 0
uvs[1][0][1] = [.2, 0]; assert s.differing(a, uvs, [1]) == 1
# 6. overlap measure
assert um.overlap_share([((0, 0), (.5, 0), (0, .5)), ((.5, .5), (1, .5), (.5, 1))]) == 0.0
assert um.overlap_share([((0, 0), (.5, 0), (0, .5)), ((0, 0), (.5, 0), (0, .5))]) == 1.0
print("synthetic cases OK")

def old_key(p, uv): return (round(p[0], 2), round(p[1], 2), round(p[2], 2), round(uv[0], 4), round(uv[1], 4))
fail = 0
for f in sys.argv[1:]:
    j = json.load(open(f)); s = um.Source(j); L = int(j.get("lightMapCoordinateIndex") or 0)
    if len(s.ch) < 2 or not (1 <= L < len(s.ch)): print("%s: no authored lightmap channel, skipped" % f.rsplit("/", 1)[-1]); continue
    c = tri_corners(s); a, st = s.match(c)
    auth = [tuple(tuple(s.ch[L][i]) for i in s.idx[n:n + 3]) for n in range(0, len(s.idx) - 2, 3)]
    new = [tuple(tuple(s.ch[L][i]) for i in t) for t in a if t is not None]
    wrong = sum(1 for t, w in zip(a, auth) if t is None or tuple(tuple(s.ch[L][i]) for i in t) != w)
    # the old rule: first source vertex with the corner's key (JSON doubles), asset side float32; a miss keeps (0, 0)
    first = {}
    for i, p in enumerate(s.pos): first.setdefault(old_key(p, s.ch[0][i]), i)
    old = []; miss = 0
    for tri in c:
        o = []
        for p, uv in tri:
            i = first.get(old_key(p, uv))
            if i is None: miss += 1; o.append((0.0, 0.0))
            else: o.append(tuple(s.ch[L][i]))
        old.append(tuple(o))
    oa, on, oo = um.overlap_share(auth), um.overlap_share(new), um.overlap_share(old)
    print("%s: triangles=%d unmatched=%d duplicates=%d wrong_lightmap_triangles=%d | overlap author %.1f%% new %.1f%% | old rule: unmatched_corners=%d overlap %.1f%%" % (
        f.rsplit("/", 1)[-1], st["triangles"], st["unmatched"], st["duplicates"], wrong, 100 * oa, 100 * on, miss, 100 * oo))
    if st["unmatched"] or wrong or abs(on - oa) > 1e-9: fail += 1
if fail: print("FAILED on %d meshes" % fail); sys.exit(1)
if sys.argv[1:]: print("corpus OK")
