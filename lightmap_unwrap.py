#!/usr/bin/env python3
"""Lightmap UV unwrap for meshes the converter builds itself (pure python).

Why this exists: meshes made with build_from_static_mesh_descriptions have no
source model the engine's lightmap-UV generator can work on
(set_generate_lightmap_uv returns False, build settings change nothing), so
they keep ONE UV channel.  With the lightmap index pointing at a channel that
is not there, Lightmass bakes them black and the client samples one texel.

unwrap(tris, res, pad) -> (uvs, stats)
  tris : [((x,y,z),(x,y,z),(x,y,z)), ...]
  uvs  : [((u,v),(u,v),(u,v)), ...] in [0,1], same order; charts never overlap
Method: box unwrap with connectivity.  Triangles are grouped by the dominant
axis of their normal (6 groups) and by edge-connectivity inside the group; each
group is projected on the two other axes (injective for a connected,
same-facing patch), then all charts are shelf-packed at one common texel
density, the largest that fits res x res with `pad` texels around every chart.
"""
import math

def _norm(a, b, c):
    ux, uy, uz = b[0]-a[0], b[1]-a[1], b[2]-a[2]; vx, vy, vz = c[0]-a[0], c[1]-a[1], c[2]-a[2]
    return (uy*vz-uz*vy, uz*vx-ux*vz, ux*vy-uy*vx)

def _pack(sizes, res):
    """shelf-pack (w,h) texel rects (sorted by caller) into res x res; None if they do not fit"""
    x = y = shelf = 0; out = [None] * len(sizes)
    for i, (w, h) in sizes:
        if w > res or h > res: return None
        if x + w > res: x = 0; y += shelf; shelf = 0
        if y + h > res: return None
        out[i] = (x, y); x += w; shelf = max(shelf, h)
    return out

def unwrap(tris, res=256, pad=2):
    n = len(tris); axis = [0] * n; q = lambda p: (round(p[0], 2), round(p[1], 2), round(p[2], 2))
    parent = list(range(n))
    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]; i = parent[i]
        return i
    edges = {}; degen = 0
    for i, (a, b, c) in enumerate(tris):
        nx, ny, nz = _norm(a, b, c); m = max(abs(nx), abs(ny), abs(nz))
        if not (m > 1e-9) or m != m:
            axis[i] = -1; degen += 1; continue
        ax = 0 if abs(nx) == m else (1 if abs(ny) == m else 2)
        axis[i] = ax * 2 + (1 if (nx, ny, nz)[ax] < 0 else 0)
        k = (q(a), q(b), q(c))
        for e in ((k[0], k[1]), (k[1], k[2]), (k[2], k[0])):
            key = (axis[i], e if e[0] <= e[1] else (e[1], e[0]))
            j = edges.get(key)
            if j is None: edges[key] = i
            else:
                ri, rj = find(i), find(j)
                if ri != rj: parent[ri] = rj
    charts = {}
    for i in range(n):
        if axis[i] >= 0: charts.setdefault(find(i), []).append(i)
    info = []                                   # (root, uaxis, vaxis, umin, vmin, w, h)
    for root, members in charts.items():
        ax = axis[root] // 2; ua, va = [(1, 2), (0, 2), (0, 1)][ax]
        us = [p[ua] for i in members for p in tris[i]]; vs = [p[va] for i in members for p in tris[i]]
        info.append((root, ua, va, min(us), min(vs), max(us) - min(us), max(vs) - min(vs)))
    if not info:
        return [((0.0, 0.0),) * 3 for _ in tris], {"charts": 0, "degenerate": degen, "texels_per_unit": 0.0}
    def sizes(s):
        r = [(k, (max(1, int(math.ceil(c[5] * s))) + 2 * pad, max(1, int(math.ceil(c[6] * s))) + 2 * pad)) for k, c in enumerate(info)]
        r.sort(key=lambda t: (-t[1][1], -t[1][0])); return r
    lo, hi = 0.0, 64.0                           # texels per world unit
    placed = _pack(sizes(lo), res)
    if placed is None:
        raise ValueError("lightmap_unwrap: %d charts do not fit %dx%d even at 1 texel each" % (len(info), res, res))
    for _ in range(28):
        mid = (lo + hi) / 2.0; p = _pack(sizes(mid), res)
        if p is None: hi = mid
        else: lo, placed = mid, p
    s = lo; where = {c[0]: (k, placed[k]) for k, c in enumerate(info)}
    uvs = []
    for i, tri in enumerate(tris):
        if axis[i] < 0:
            uvs.append(((0.5 / res, 0.5 / res),) * 3); continue
        k, (x0, y0) = where[find(i)]; _, ua, va, umin, vmin, w, h = info[k]
        tw = max(1, int(math.ceil(w * s))); th = max(1, int(math.ceil(h * s)))
        fu = (tw / w) if w > 1e-9 else 0.0; fv = (th / h) if h > 1e-9 else 0.0
        uvs.append(tuple(((x0 + pad + (p[ua] - umin) * fu) / res, (y0 + pad + (p[va] - vmin) * fv) / res) for p in tri))
    return uvs, {"charts": len(info), "degenerate": degen, "texels_per_unit": round(s, 5)}

if __name__ == "__main__":                       # self-test: a box + a detached quad; charts must not overlap
    import random
    def quad(a, b, c, d): return [(a, b, c), (a, c, d)]
    T = []
    for z in (0.0, 300.0):
        T += quad((0, 0, z), (400, 0, z), (400, 200, z), (0, 200, z))
    for y in (0.0, 200.0):
        T += quad((0, y, 0), (400, y, 0), (400, y, 300), (0, y, 300))
    for x in (0.0, 400.0):
        T += quad((x, 0, 0), (x, 200, 0), (x, 200, 300), (x, 0, 300))
    T += quad((1000, 0, 0), (1100, 0, 0), (1100, 50, 0), (1000, 50, 0))
    random.seed(1)
    for _ in range(300):
        o = [random.uniform(-5000, 5000) for _ in range(3)]; w = random.uniform(20, 900); h = random.uniform(20, 900)
        T += quad((o[0], o[1], o[2]), (o[0]+w, o[1], o[2]), (o[0]+w, o[1]+h, o[2]), (o[0], o[1]+h, o[2]))
    uv, st = unwrap(T, 256, 2)
    assert all(0.0 <= c <= 1.0 for t in uv for p in t for c in p), "uv out of range"
    boxes = []
    for i in range(0, len(T), 2):
        pts = [p for t in uv[i:i+2] for p in t]
        boxes.append((min(p[0] for p in pts), min(p[1] for p in pts), max(p[0] for p in pts), max(p[1] for p in pts)))
    eps = 1e-9; ov = 0
    for i in range(len(boxes)):
        for j in range(i + 1, len(boxes)):
            a, b = boxes[i], boxes[j]
            if a[0] < b[2] - eps and b[0] < a[2] - eps and a[1] < b[3] - eps and b[1] < a[3] - eps: ov += 1
    assert st["charts"] == len(boxes), st
    assert ov == 0, "overlapping charts: %d" % ov
    print("lightmap_unwrap selftest OK", st, "quads", len(boxes))
