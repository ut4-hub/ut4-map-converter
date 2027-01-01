#!/usr/bin/env python3
"""cooked_coll.py <cooked .uasset> ...  - read-only: the cooked collision of a static mesh package (BodySetup export) in plain Python.
Cooked UE 5.9 BodySetup holds the Chaos triangle mesh as: int32 N, N x 3 float32 (vertices), int32 0, int32 T, T x 3 index (uint16 when N < 65536 else uint32),
then the exact float32 bounds (min xyz, max xyz) of the vertices.  A candidate is accepted ONLY when all of this holds (indices < N, bounds equal the vertex bounds
bit for bit); anything else with a body bigger than the empty stub is unreadable, never same.   ASSUMED (not proven for all meshes): one triangle mesh per body.
A collision-only mesh built from simple hulls (spline ramp bodies) has no triangle mesh at all: status "convex" (see find_hulls)."""
import os, struct, math, hashlib, sys
import cooked_pkg

def exports(uasset, uexp=None):
    d = cooked_pkg.read(uasset); hs = os.path.getsize(uasset)
    u = open(uexp or uasset[:-7] + ".uexp", "rb").read(); out = {}
    for e in d["exports"]:
        a = e["offset"] - hs
        if a < 0 or a + e["size"] > len(u): raise ValueError("export outside the uexp")
        out.setdefault(e["class"], []).append(u[a:a + e["size"]])
    return out

def find_trimesh(b, window=1024):
    """-> list of dict(n, t, verts(bytes), idx(bytes), bounds) for every consistent triangle mesh in the body bytes"""
    r = _find_trimesh(b, min(window, len(b) - 16))
    return r or _find_trimesh(b, len(b) - 16)

def _find_trimesh(b, upto):
    found = []; L = len(b)
    for o in range(0, upto):
        n, = struct.unpack_from("<i", b, o)
        if not 3 <= n < 4000000: continue
        vend = o + 4 + 12 * n
        if vend + 8 > L: continue
        z, t = struct.unpack_from("<ii", b, vend)
        if z not in (0, 1) or not 1 <= t < 8000000: continue
        w = 4 if z == 1 else 2          # the flag is 1 = 32 bit indices (needed when N >= 65536), 0 = 16 bit
        if w == 2 and n >= 65536: continue
        iend = vend + 8 + t * 3 * w
        if iend + 24 > L: continue
        # cheap reject before reading everything: the bounds must be where they should be
        v = struct.unpack_from("<%df" % (3 * n), b, o + 4)
        if not all(math.isfinite(x) for x in v): continue
        bb = (min(v[0::3]), min(v[1::3]), min(v[2::3]), max(v[0::3]), max(v[1::3]), max(v[2::3]))
        if b[iend:iend + 24] != struct.pack("<6f", *bb): continue
        ix = struct.unpack_from("<%d%s" % (3 * t, "H" if w == 2 else "I"), b, vend + 8)
        if max(ix) >= n: continue
        found.append(dict(n=n, t=t, v=v, ix=ix, bounds=bb, off=o, end=iend + 24))
    # drop candidates nested in a bigger accepted one
    found.sort(key=lambda m: (m["off"], -m["end"])); res = []
    for m in found:
        if not any(r["off"] <= m["off"] and m["end"] <= r["end"] for r in res): res.append(m)
    return res

def find_nav(b, window=1024):
    """NavCollision body: int32 N, N x 3 float64 (vertices), int32 M, M x int32 indices (M % 3 == 0, all < N) -> list of dict(n, t, v, ix).  Chaos/UE writes the nav triangle soup unwelded, so N is normally M."""
    r = _find_nav(b, min(window, len(b) - 16))
    return r or _find_nav(b, len(b) - 16)

def _find_nav(b, upto):
    found = []; L = len(b)
    for o in range(0, upto):
        n, = struct.unpack_from("<i", b, o)
        if not 3 <= n < 40000000: continue
        e = o + 4 + 24 * n
        if e + 4 > L: continue
        m, = struct.unpack_from("<i", b, e)
        if not 3 <= m < 40000000 or m % 3 or e + 4 + 4 * m > L: continue
        ix = struct.unpack_from("<%di" % m, b, e + 4)
        if min(ix) < 0 or max(ix) >= n: continue
        v = struct.unpack_from("<%dd" % (3 * n), b, o + 4)
        if not all(math.isfinite(x) and abs(x) < 1e7 for x in v): continue
        found.append(dict(n=n, t=m // 3, v=v, ix=ix, off=o, end=e + 4 + 4 * m))
    found.sort(key=lambda r: (r["off"], -r["end"])); res = []
    for r in found:
        if not any(q["off"] <= r["off"] and r["end"] <= q["end"] for q in res): res.append(r)
    return res

def _vertex_arrays(b, fmt, size):
    """every  int32 N (4..256), N x 3 <fmt>  in the bytes that looks like vertices -> list of vertex lists"""
    out = []; o = 0; L = len(b)
    while o + 4 <= L:
        n, = struct.unpack_from("<i", b, o)
        if 4 <= n <= 256 and o + 4 + 3 * size * n <= L:
            v = struct.unpack_from("<%d%s" % (3 * n, fmt), b, o + 4)
            # an author's hull has float noise for zero (-0.000105, 4e-06): only what no coordinate can be is refused (a misread gives numbers under 1e-12)
            if all(math.isfinite(x) and abs(x) < 1e6 and (x == 0 or abs(x) > 1e-12) for x in v):
                pts = [v[i:i + 3] for i in range(0, 3 * n, 3)]
                if len(set(pts)) > 3 and max(max(v[i::3]) - min(v[i::3]) for i in (0, 1, 2)) > 0.5: out.append(pts); o += 4 + 3 * size * n; continue
        o += 1
    return out

HULL_TOL = 0.5      # uu: a cooked hull keeps the author's vertices as float32

def _among(p, verts): return any(abs(p[0] - q[0]) < HULL_TOL and abs(p[1] - q[1]) < HULL_TOL and abs(p[2] - q[2]) < HULL_TOL for q in verts)

def find_hulls(b, render):
    """A body that holds only convex elements.  -> the cooked hulls (vertex lists) that carry the whole mesh, or None.
    Accepted only when all of this holds: the body has authored elements (float64 vertex arrays of AggGeom), each counted cooked hull (float32 array)
    takes every vertex from one authored element, and EVERY collision-enabled render triangle has its three corners on one cooked hull (the visible
    mesh IS the hulls, so the player collides with all of it).  A visual mesh with a few simple boxes does not pass."""
    if not render or not render.get("pos") or not render["ix"]: return None
    authored = _vertex_arrays(b, "d", 8)
    hulls = [h for h in _vertex_arrays(b, "f", 4) if any(all(_among(p, a) for p in h) for a in authored)] if authored else []
    if not hulls: return None
    P = render["pos"]; ix = render["ix"]; used = []
    for k in range(0, len(ix), 3):
        tri = [P[3 * i:3 * i + 3] for i in ix[k:k + 3]]
        h = next((h for h in hulls if all(_among(p, h) for p in tri)), None)
        if h is None: return None
        if h not in used: used.append(h)
    return used

def render_pos(sm, nv):
    """render vertex positions: stored as  int32 12, int32 N, int32 12, int32 N, N x 3 float32  (N >= every index + 1); None when not found"""
    p = sm.find(struct.pack("<i", 12))
    while p >= 0:
        if p + 16 <= len(sm):
            a, n, c, d = struct.unpack_from("<4i", sm, p)
            if a == 12 and c == 12 and n == d and n >= nv and p + 16 + 12 * n <= len(sm):
                v = struct.unpack_from("<%df" % (3 * n), sm, p + 16)
                if all(math.isfinite(x) for x in v): return v
        p = sm.find(struct.pack("<i", 12), p + 1)
    return None

def render_info(sm):
    """triangles written in the cooked StaticMesh export (LOD0 sections), or None when it cannot be proven.  Sections (count, then per section: material, first index,
    NumTriangles, min vertex, max vertex, 0/1, 0/1, ...) are accepted only when an index buffer of exactly 3 * sum(NumTriangles) entries (16 or 32 bit, every index <= the max
    vertex of the sections) sits in the same export."""
    L = len(sm)
    for o in range(0, min(L - 40, 3000)):
        n, = struct.unpack_from("<i", sm, o)
        if not 1 <= n <= 16: continue
        for stride in (7, 8, 9, 10, 11, 12):
            if o + 4 + 4 * stride * n > L: continue
            secs = [struct.unpack_from("<%di" % stride, sm, o + 4 + 4 * stride * k) for k in range(n)]
            if not all(0 <= s[0] < 256 and s[1] >= 0 and s[2] > 0 and s[3] >= 0 and s[4] >= s[3] and s[5] in (0, 1) and s[6] in (0, 1) for s in secs): continue
            if any(secs[k][1] != sum(x[2] for x in secs[:k]) * 3 for k in range(n)): continue
            T = sum(s[2] for s in secs); mx = max(s[4] for s in secs)
            for w in (2, 4):
                pat = struct.pack("<i", 3 * T * w); p = sm.find(pat, o)
                while p >= 0:
                    if p + 4 + 3 * T * w <= L:
                        ix = struct.unpack_from("<%d%s" % (3 * T, "H" if w == 2 else "I"), sm, p + 4)
                        if max(ix) <= mx: return dict(T=T, ix=ix, pos=render_pos(sm, max(ix) + 1), secs=[tuple(x) for x in secs])
                    p = sm.find(pat, p + 1)
    return None

def tri_set(m):
    """semantic content: set of triangles as sorted position triples (welding and vertex order do not matter); degenerate ones counted apart"""
    v = m["v"]; P = lambda i: (v[3 * i], v[3 * i + 1], v[3 * i + 2]); s = set(); deg = 0
    for k in range(0, len(m["ix"]), 3):
        a, b2, c = (P(i) for i in m["ix"][k:k + 3])
        if a == b2 or b2 == c or a == c: deg += 1; continue
        s.add(tuple(sorted((a, b2, c))))
    return s, deg

def used_positions(m):
    v = m["v"]; return {(v[3 * i], v[3 * i + 1], v[3 * i + 2]) for i in set(m["ix"])}

def summary(uasset):
    """-> dict(status ok|empty|unreadable, meshes [..], nav_len, nav_sha, body_len, why)"""
    try: ex = exports(uasset)
    except Exception as e: return dict(status="unreadable", why="package: %r" % (e,), meshes=[])
    bs = ex.get("BodySetup", []); nv = ex.get("NavCollision", [])
    if len(bs) != 1: return dict(status="unreadable", why="%d BodySetup exports" % len(bs), meshes=[])
    b = bs[0]; r = dict(body_len=len(b), nav_len=sum(len(x) for x in nv), meshes=[])
    r["nav_sha"] = hashlib.sha256(b"".join(nv)).hexdigest()[:16]
    nb = b"".join(nv); r["nav"] = find_nav(nb) if len(nb) > 200 else []
    r["nav_tris"] = sum(x["t"] for x in r["nav"])
    sm = ex.get("StaticMesh", [])
    ri = render_info(sm[0]) if len(sm) == 1 else None
    if ri:   # only sections with collision switched on count as written collision (section field 5 = bEnableCollision); the others are a setting of the mesh
        ci = []
        for sc in ri["secs"]:
            if sc[5]: ci += ri["ix"][sc[1]:sc[1] + 3 * sc[2]]
        ri["ix_all"] = ri["ix"]; ri["ix"] = tuple(ci); ri["T_all"] = ri["T"]; ri["T"] = len(ci) // 3
    r["render_tris"] = ri["T"] if ri else None; r["render"] = ri
    if len(b) <= 80: r["status"] = "empty"; return r
    ms = find_trimesh(b)
    if not ms:
        hulls = find_hulls(b, ri)
        if hulls:
            r["status"] = "convex"; r["hulls"] = sorted(sorted(tuple(h_p) for h_p in h) for h in hulls); return r
        r["status"] = "unreadable"; r["why"] = "no consistent triangle mesh in %d bytes" % len(b); return r
    r["status"] = "ok"; r["meshes"] = ms; return r

if __name__ == "__main__":
    for f in sys.argv[1:]:
        s = summary(f); print(os.path.basename(f), s["status"], s.get("why", ""), "body", s.get("body_len"), "nav", s.get("nav_len"),
              [(m["n"], m["t"], tuple(round(x) for x in m["bounds"])) for m in s["meshes"]])


def lost_triangles(s, area_min=1.0):
    """render triangles (non-degenerate by index) that have NO counterpart in the cooked body mesh (same three positions, any order).  -> (list of (area, centroid, normal z, tri), n_render_distinct) or None
    when the render positions cannot be read.  A triangle under area_min uu2 is a sliver the cook may drop; it is returned too, the caller decides."""
    ri = s.get("render")
    if not ri or not ri.get("pos"): return None
    pos = ri["pos"]; ix = ri["ix"]; have = set()
    for m in s["meshes"]: have |= tri_set(m)[0]
    P = lambda i: (pos[3 * i], pos[3 * i + 1], pos[3 * i + 2]); lost = []; seen = set()
    for k in range(0, len(ix), 3):
        t = tuple(P(i) for i in ix[k:k + 3])
        if len({ix[k], ix[k + 1], ix[k + 2]}) < 3: continue
        key = tuple(sorted(t))
        if key in seen: continue
        seen.add(key)
        if key in have: continue
        a, b, c = t; ux = [b[i] - a[i] for i in range(3)]; vx = [c[i] - a[i] for i in range(3)]
        cr = (ux[1] * vx[2] - ux[2] * vx[1], ux[2] * vx[0] - ux[0] * vx[2], ux[0] * vx[1] - ux[1] * vx[0]); l = math.sqrt(sum(x * x for x in cr))
        lost.append((l / 2.0, tuple(sum(q[i] for q in t) / 3 for i in range(3)), (cr[2] / l if l else 0.0), t))
    return lost, len(seen)
