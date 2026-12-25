"""uv_match.py -- match the triangles of a converter-built static mesh to the triangles of its source mesh JSON.

Pure Python (no editor); used by mesh_uv_restore.py.  Test: python3 test_uv_match.py [mesh.json ...]

The author-UV leg used to carry the author's UV channels over CORNER BY CORNER: asset corner -> the first source
vertex with the same position + UV0.  Two things made that write overlapping lightmaps (FR-CWLv9d, 2026-12-25:
Lightmass "overlapping UVs" 17 -> 142):
  * the key is ambiguous exactly where it matters.  At a seam of the LIGHTMAP unwrap the source has two vertices
    with the same position and the same texture UV0 but different lightmap UVs; every corner there got the first
    one's.  CWLwoodpillar: 128 such vertices, 408 of 41,376 corners (1.0 %) wrong, 49 % of the lightmap's texels
    covered twice (the author's channel: 0.1 %).  Such corners counted as matched.
  * the keys were rounded decimals of the JSON's doubles on one side and of the asset's float32 on the other, which
    round apart at a ...5 boundary: 129 corners "unmatched", left at their old value.  Those alone make 26 % of the
    texels overlap (Lightmass warns above 1 %).
Here a TRIANGLE is matched: its three corners (position + UV0, both sides as float32) must be the three corners of
a source triangle, and each corner then takes that triangle's own vertex.  Triangles that are equal in all three
corners (stacked duplicates) are handed out in source order, so the set of UV triangles written is the author's.
"""
import struct

_f = struct.Struct("f")
def f32(x):
    return _f.unpack(_f.pack(x))[0]

def ckey(p, uv):
    """corner key: position to 0.01 uu, UV0 to 0.0001, of the float32 values (what a mesh description stores)"""
    return (round(f32(p[0]), 2), round(f32(p[1]), 2), round(f32(p[2]), 2), round(f32(uv[0]), 4), round(f32(uv[1]), 4))

def uvkey(uv):
    return (round(f32(uv[0]), 4), round(f32(uv[1]), 4))

class Source(object):
    def __init__(self, j):
        self.pos = j.get("positions") or []
        self.ch = j.get("uvChannels") or []
        idx = j.get("indices") or []
        if idx and isinstance(idx[0], (list, tuple)): idx = [x for t in idx for x in t]
        self.idx = idx
        uv0 = self.ch[0] if self.ch else []
        self.vkey = [ckey(p, uv0[i] if i < len(uv0) and uv0[i] else (0.0, 0.0)) for i, p in enumerate(self.pos)]
        self.corner_keys = set(self.vkey)
        self.positions = set(k[:3] for k in self.vkey)
        self.tris = {}                                   # sorted corner keys -> [first index of the source triangle, ...]
        for n in range(0, len(idx) - 2, 3):
            self.tris.setdefault(tuple(sorted(self.vkey[i] for i in idx[n:n + 3])), []).append(n)

    def uv(self, k, i):
        """the author's UV of vertex i in channel k, or None when the JSON has none there"""
        c = self.ch[k] if k < len(self.ch) else None
        return c[i] if c and i < len(c) and c[i] else None

    def match(self, corners):
        """corners: per asset triangle three (position, uv0).  Returns (assign, stats): assign[t] = the three source
        vertex indices for the triangle's corners in the given order, or None when no source triangle has those
        three corners.  stats: triangles, unmatched (triangles), by_pos_only / no_source (corners of unmatched
        triangles whose position is / is not a source position), duplicates (asset triangles that shared their
        key with an earlier one)."""
        used = {}; assign = []
        st = {"triangles": len(corners), "unmatched": 0, "by_pos_only": 0, "no_source": 0, "duplicates": 0}
        for tri in corners:
            ks = [ckey(p, uv) for p, uv in tri]
            tk = tuple(sorted(ks)); cand = self.tris.get(tk)
            if not cand:
                st["unmatched"] += 1
                for k in ks:
                    if k in self.corner_keys: continue
                    st["by_pos_only" if k[:3] in self.positions else "no_source"] += 1
                assign.append(None); continue
            u = used.get(tk, 0); used[tk] = u + 1
            if u: st["duplicates"] += 1
            n = cand[u % len(cand)]
            left = list(self.idx[n:n + 3]); out = []
            for k in ks:
                for q, i in enumerate(left):
                    if self.vkey[i] == k:
                        out.append(left.pop(q)); break
            assign.append(tuple(out) if len(out) == 3 else None)
            if len(out) != 3: st["unmatched"] += 1
        return assign, st

    def differing(self, assign, uvs, channels):
        """how many matched triangles carry, in one of `channels`, another UV than the author's.  uvs[t][c][k] = the
        asset's UV of corner c of triangle t in channel k."""
        bad = 0
        for t, a in enumerate(assign):
            if a is None: continue
            done = False
            for c in range(3):
                for k in channels:
                    s = self.uv(k, a[c])
                    if s is not None and uvkey(s) != uvkey(uvs[t][c][k]):
                        bad += 1; done = True; break
                if done: break
        return bad

def overlap_share(tris, grid=128):
    """share of the covered texels (texel centres, grid x grid) that more than one UV triangle covers: the measure
    behind Lightmass' "overlapping UVs" warning (it warns above 1 %)."""
    cnt = {}; G = grid
    for a, b, c in tris:
        ax, ay, bx, by, cx, cy = a[0] * G, a[1] * G, b[0] * G, b[1] * G, c[0] * G, c[1] * G
        area = (bx - ax) * (cy - ay) - (by - ay) * (cx - ax)
        if abs(area) < 1e-9: continue
        for y in range(int(max(0, min(ay, by, cy))), int(min(G - 1, max(ay, by, cy))) + 1):
            py = y + .5
            for x in range(int(max(0, min(ax, bx, cx))), int(min(G - 1, max(ax, bx, cx))) + 1):
                px = x + .5
                # strictly inside: a texel centre ON an edge two triangles share is not an overlap
                if ((bx - ax) * (py - ay) - (by - ay) * (px - ax)) / area > 1e-7 and ((cx - bx) * (py - by) - (cy - by) * (px - bx)) / area > 1e-7 \
                        and ((ax - cx) * (py - cy) - (ay - cy) * (px - cx)) / area > 1e-7:
                    cnt[(x, y)] = cnt.get((x, y), 0) + 1
    return (sum(1 for v in cnt.values() if v > 1) / float(len(cnt))) if cnt else 0.0
