#!/usr/bin/env python3
"""Read-only: placed surface area per material for every map under a mapsrc-out directory (stdout: one JSON line per map:
{"map", "mats": {material package: [placements, area_m2]}}).  Static mesh components only (BSP brushes and meshes that are not in
the bundle are not counted); component scale only (no parent transforms); the author's slot material is used when a component
has no override, an override that is a dynamic instance counts for its Parent.  usage: areas.py MAPSRC_OUT [Map ...]"""
import os, sys, json, glob

def pk(p):
    p = str(p or "").split(".")[0]
    return p

def mesh_info(path, cache):
    if path in cache: return cache[path]
    info = None
    try:
        j = json.load(open(path)); P = j.get("positions") or []; I = j.get("indices") or []
        per = {}
        for s in j.get("sections") or [{"materialIndex": 0, "firstIndex": 0, "numTriangles": len(I) // 3}]:
            a = 0.0; fi = int(s.get("firstIndex", 0))
            for k in range(int(s.get("numTriangles", 0))):
                t = I[fi + 3 * k: fi + 3 * k + 3]
                if len(t) < 3: break
                p0, p1, p2 = P[t[0]], P[t[1]], P[t[2]]
                ux, uy, uz = p1[0] - p0[0], p1[1] - p0[1], p1[2] - p0[2]; vx, vy, vz = p2[0] - p0[0], p2[1] - p0[1], p2[2] - p0[2]
                cx, cy, cz = uy * vz - uz * vy, uz * vx - ux * vz, ux * vy - uy * vx
                a += 0.5 * (cx * cx + cy * cy + cz * cz) ** 0.5
            per[int(s.get("materialIndex", 0))] = per.get(int(s.get("materialIndex", 0)), 0.0) + a / 10000.0    # cm2 -> m2
        info = (per, [pk(m) for m in j.get("materials") or []])
    except Exception:
        info = None
    cache[path] = info
    return info

def main(root, maps):
    for m in sorted(maps or os.listdir(root)):
        mp = os.path.join(root, m, "mapsrc", "map.json")
        if not os.path.exists(mp): continue
        mj = json.load(open(mp)); out = {}; cache = {}
        subs = {}
        for a in mj.get("actors", []):
            for s in a.get("sub", []) or []: subs[s.get("id")] = s
        for a in mj.get("actors", []):
            for s in [a] + (a.get("sub", []) or []):
                if "StaticMeshComponent" not in str(s.get("class", "")): continue
                pr = s.get("props") or {}
                sm = pr.get("StaticMesh") or {}
                an = pk(sm.get("$asset")).rsplit("/", 1)[-1]
                if not an: continue
                info = mesh_info(os.path.join(root, m, "bundle", "meshes", an + ".json"), cache)
                if not info: continue
                per, slots = info
                sc = pr.get("RelativeScale3D") or {}
                sx, sy, sz = abs(sc.get("X", 1.0)), abs(sc.get("Y", 1.0)), abs(sc.get("Z", 1.0))
                f = (sx * sy + sy * sz + sx * sz) / 3.0
                ov = pr.get("OverrideMaterials") or []
                for idx, area in per.items():
                    mat = slots[idx] if idx < len(slots) else ""
                    if idx < len(ov) and isinstance(ov[idx], dict):
                        o = ov[idx]
                        if o.get("$asset"): mat = pk(o["$asset"])
                        elif o.get("$ref") in subs: mat = pk(((subs[o["$ref"]].get("props") or {}).get("Parent") or {}).get("$asset")) or mat
                    if not mat: continue
                    e = out.setdefault(mat, [0, 0.0]); e[0] += 1; e[1] += area * f
        print(json.dumps({"map": m, "mats": {k: [v[0], round(v[1], 1)] for k, v in out.items()}}))

if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2:])
