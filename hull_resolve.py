"""hull_resolve.py -- pure helpers (no unreal) for import_baked_collision leg B.

A source-pak dump file is named after the package path with '/' turned into '_' ("tidu_Lifted_ramp_array_01"
for /Game/tidu/Lifted/ramp_array_01).  That is ambiguous to reverse: asset and folder names contain underscores.
The package path is not stored in the dump (entries carry only Type/Name/Properties), so the name is resolved by
an EXACT match against the keys of the assets that exist in the tree: key(path) = path under /Game with '/' -> '_'.
More than one asset with the same key = unresolved (never guess)."""


def key_of(asset_path):
    p = str(asset_path).split(".")[0]
    if p.startswith("/Game/"):
        p = p[len("/Game/"):]
    return p.strip("/").replace("/", "_").lower()   # package names are case-insensitive in the engine (the dump of SteakIsland says maps_, the asset lives in Maps/)


def build_index(asset_paths):
    """key -> sorted list of distinct asset paths (without the .Name suffix)."""
    idx = {}
    for ap in asset_paths:
        p = str(ap).split(".")[0]
        lst = idx.setdefault(key_of(p), [])
        if p not in lst:
            lst.append(p)
    return idx


def resolve(rel, idx):
    """-> (path, why).  path is None when unresolved; why is 'ok', 'none' or 'ambiguous:<a>|<b>'."""
    c = idx.get(rel.lower()) or []
    if len(c) == 1:
        return c[0], "ok"
    if not c:
        return None, "none"
    return None, "ambiguous:" + "|".join(sorted(c))


# ---- the converter's own rename: a recovered mesh keeps the author's name plus "_N" -------------------------------
FIT_TOL = 8.0   # uu per axis: hull envelope vs mesh bounds ("same extent within a few units")


def hull_dims(hulls):
    """hulls: list of vertex lists [(x,y,z),...] -> (dx,dy,dz) of the box around all of them, or None."""
    pts = [v for h in hulls for v in h]
    if not pts:
        return None
    return tuple(max(p[i] for p in pts) - min(p[i] for p in pts) for i in range(3))


def fits(hull_d, mesh_d, tol=FIT_TOL):
    return bool(hull_d and mesh_d and all(abs(a - b) <= tol for a, b in zip(hull_d, mesh_d)))


def resolve_n(rel, idx, hulls, mesh_dims_of, tol=FIT_TOL):
    """exact key first (resolve); else key + "_N" with exactly ONE candidate whose bounds fit the hull file.
    mesh_dims_of(path) -> (dx,dy,dz) of the asset's bounds.  -> (path, why) with why 'ok', 'ok_N', 'none',
    'ambiguous:...', 'ambiguous_N:...' or 'bounds_N:<hull dims> vs <mesh dims>'."""
    p, why = resolve(rel, idx)
    if p or why != "none":
        return p, why
    c = idx.get((rel + "_N").lower()) or []
    if not c:
        return None, "none"
    if len(c) > 1:
        return None, "ambiguous_N:" + "|".join(sorted(c))
    hd, md = hull_dims(hulls), mesh_dims_of(c[0])
    if not fits(hd, md, tol):
        return None, "bounds_N:%s vs %s" % (tuple(round(v) for v in hd) if hd else None, tuple(round(v) for v in md) if md else None)
    return c[0], "ok_N"


def resolve_targets(rel, idx, hulls, mesh_dims_of, tol=FIT_TOL):
    """Every asset that must carry the author's hulls: the exact-key asset AND the converter's "_N" twin (the level
    places the twin; the plain one often exists beside it).  -> (targets [(path, why)], problems [text]).
    Rules: exact key first; the twin only with exactly ONE candidate whose bounds fit the hull file; more than one
    candidate or unfitting bounds = a problem line, never a guess.  No target and no problem = nothing named like it."""
    targets, problems = [], []
    p, why = resolve(rel, idx)
    if p:
        hd, md = hull_dims(hulls), mesh_dims_of(p)
        if fits(hd, md, tol):
            targets.append((p, why))
        else:
            problems.append("bounds:%s vs %s" % (tuple(round(v) for v in hd) if hd else None, tuple(round(v) for v in md) if md else None))
    elif why != "none":
        problems.append(why)
    c = idx.get((rel + "_N").lower()) or []
    if len(c) > 1:
        problems.append("ambiguous_N:" + "|".join(sorted(c)))
    elif len(c) == 1:
        hd, md = hull_dims(hulls), mesh_dims_of(c[0])
        if fits(hd, md, tol):
            targets.append((c[0], "ok_N"))
        else:
            problems.append("bounds_N:%s vs %s" % (tuple(round(v) for v in hd) if hd else None, tuple(round(v) for v in md) if md else None))
    return targets, problems


def trace_flag_name(author_flag):
    """The author's BodySetup.CollisionTraceFlag (dump text, may be missing = engine default) -> the engine enum member
    name the asset must get.  The author's flag is kept: a mesh that was complex-as-simple in the original stays so."""
    s = str(author_flag or "").replace("ECollisionTraceFlag::", "")
    s = s.replace("CTF_", "").replace("_", "").lower()
    return {"": "CTF_USE_DEFAULT", "none": "CTF_USE_DEFAULT", "usedefault": "CTF_USE_DEFAULT",
            "usesimpleandcomplex": "CTF_USE_SIMPLE_AND_COMPLEX", "usesimpleascomplex": "CTF_USE_SIMPLE_AS_COMPLEX",
            "usecomplexassimple": "CTF_USE_COMPLEX_AS_SIMPLE"}.get(s)


def load_hulls(path):
    """Convex hulls (lists of (x,y,z)) of an author hull file (BodySetup AggGeom ConvexElems), [] when none/unreadable."""
    import json
    try:
        d = json.load(open(path))
    except Exception:
        return []
    out = []
    for e in d:
        if e.get("Type") == "BodySetup":
            for ce in (((e.get("Properties") or {}).get("AggGeom") or {}).get("ConvexElems") or []):
                v = [(float(q.get("X", 0)), float(q.get("Y", 0)), float(q.get("Z", 0))) for q in (ce.get("VertexData") or [])]
                if len(v) >= 4:
                    out.append(v)
    return out


def hull_file_for(truth_dir, mesh_pkg):
    """The author hull file of a mesh package '/Game/a/b/Name' or its converter twin '.../Name_N' (case-insensitive), else None."""
    import os
    rel = mesh_pkg[len("/Game/"):] if mesh_pkg.startswith("/Game/") else mesh_pkg.lstrip("/")
    names = {f.lower(): f for f in os.listdir(truth_dir)} if os.path.isdir(truth_dir) else {}
    for r in (rel, rel[:-2] if rel.endswith("_N") else None):
        if r:
            f = names.get((r.replace("/", "_") + ".json").lower())
            if f:
                return os.path.join(truth_dir, f)
    return None
