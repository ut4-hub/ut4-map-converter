#!/usr/bin/env python3
"""cooked_coll.py <cooked .uasset> ...  - read-only: the cooked collision of a static mesh package (BodySetup export) in plain Python.
Cooked UE 5.9 BodySetup holds the Chaos triangle mesh as: int32 N, N x 3 float32 (vertices), int32 0, int32 T, T x 3 index (uint16 when N < 65536 else uint32),
then the exact float32 bounds (min xyz, max xyz) of the vertices.  A candidate is accepted ONLY when all of this holds (indices < N, bounds equal the vertex bounds
bit for bit); anything else with a body bigger than the empty stub is unreadable, never same.   ASSUMED (not proven for all meshes): one triangle mesh per body; no convex elements."""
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

def find_trimesh(b):
    """-> list of dict(n, t, verts(bytes), idx(bytes), bounds) for every consistent triangle mesh in the body bytes"""
    found = []; L = len(b)
    for o in range(0, L - 16):
        n, = struct.unpack_from("<i", b, o)
        if not 3 <= n < 4000000: continue
        vend = o + 4 + 12 * n
        if vend + 8 > L: continue
        z, t = struct.unpack_from("<ii", b, vend)
        if z != 0 or not 1 <= t < 8000000: continue
        w = 2 if n < 65536 else 4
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
    if len(b) <= 80: r["status"] = "empty"; return r
    ms = find_trimesh(b)
    if not ms: r["status"] = "unreadable"; r["why"] = "no consistent triangle mesh in %d bytes" % len(b); return r
    r["status"] = "ok"; r["meshes"] = ms; return r

if __name__ == "__main__":
    for f in sys.argv[1:]:
        s = summary(f); print(os.path.basename(f), s["status"], s.get("why", ""), "body", s.get("body_len"), "nav", s.get("nav_len"),
              [(m["n"], m["t"], tuple(round(x) for x in m["bounds"])) for m in s["meshes"]])
