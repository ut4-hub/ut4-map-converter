#!/usr/bin/env python3
"""mapsrc_compare.py <mapsrc A (reference, e.g. uncooked source)> <mapsrc B (e.g. from the cooked pak)>

Compare two mapsrc v1 exports of the same map object-by-object (ids are name
paths, so no geometric matching is needed).  Validates the cooked-pak exporter
against real source: which actors/sub-objects B lacks, class agreement, and
how many of A's properties B reproduces (value-normalised: enum spelling,
float tolerance, reference target id).
"""
import sys, json, os, collections, re
def load(p):
    import mapsrc
    m, acts = mapsrc.level_actors(p)          # map.json + the bsp/nav buckets of the bundle (heavy actors live there)
    m = dict(m); m["actors"] = acts
    return m
def flat(m):
    out = {}
    def walk(o, top):
        out[o["id"]] = (o, top)
        for s in o.get("sub", []):
            walk(s, top)
    for o in m["actors"]:
        walk(o, o["id"])
    return out
def nv(v):
    if isinstance(v, bool) or v is None: return v
    if isinstance(v, (int, float)): return round(float(v), 2)
    if isinstance(v, str): return v.split("::")[-1]
    if isinstance(v, list): return [nv(x) for x in v]
    if isinstance(v, dict):
        if "$ref" in v: return {"$ref": v["$ref"]}
        if "$asset" in v: return {"$asset": v["$asset"].lower()}
        return {k: nv(x) for k, x in v.items() if not k.startswith("$") and k != "Hex"}
    return v
def eq(a, b):
    if isinstance(a, float) and isinstance(b, float): return abs(a - b) <= max(0.02, 1e-3 * abs(a))
    if isinstance(a, dict) and isinstance(b, dict):
        return all(eq(a[k], b.get(k)) for k in a) if set(a) <= set(b) else False
    if isinstance(a, list) and isinstance(b, list): return len(a) == len(b) and all(eq(x, y) for x, y in zip(a, b))
    return a == b
IGN = {"ActorLabel", "FolderPath", "LightGuid", "OriginalLightGuid", "MapBuildDataId", "bNotForClientOrServer",
       "BrushBuilder", "SpriteScale", "bHiddenEd", "bHiddenEdLayer", "bHiddenEdLevel", "bEditable", "bIsEditorOnlyActor",
       "bLockLocation", "bActorLabelEditable", "GroupActor", "Layers", "StaticMeshImportVersion", "bVisualizeComponent"}
A, B = load(sys.argv[1]), load(sys.argv[2])
fa, fb = flat(A), flat(B)
leaf = lambda c: c.rsplit(".", 1)[-1]
ta = [o for o, t in fa.values() if o["id"] == t]; tb = {o["id"] for o, t in fb.values() if o["id"] == t}
miss = collections.Counter(leaf(o["class"]) for o in ta if o["id"] not in tb)
extra = collections.Counter(leaf(fb[i][0]["class"]) for i in tb if i not in fa)
common = [i for i in fa if i in fb]
cls_ok = sum(1 for i in common if leaf(fa[i][0]["class"]) == leaf(fb[i][0]["class"]))
tot = ok = 0; lost = collections.Counter()
for i in common:
    pa, pb = fa[i][0].get("props") or {}, fb[i][0].get("props") or {}
    for k, v in pa.items():
        if k in IGN: continue
        tot += 1
        if k in pb and eq(nv(v), nv(pb[k])): ok += 1
        else: lost["%s.%s%s" % (leaf(fa[i][0]["class"]), k, "" if k in pb else " (absent)")] += 1
subs_a = sum(1 for i, (o, t) in fa.items() if i != t and t in tb); subs_ok = sum(1 for i, (o, t) in fa.items() if i != t and i in fb)
print("A=%s (%s, %d actors)   B=%s (%s, %d actors)" % (A["name"], A["origin"], len(ta), B["name"], B["origin"], len(tb)))
print("actors of A present in B: %d / %d (%.1f%%)" % (len(ta) - sum(miss.values()), len(ta), 100.0 * (len(ta) - sum(miss.values())) / max(1, len(ta))))
print("  missing from B by class: %s" % dict(miss.most_common(12)))
print("  only in B by class:      %s" % dict(extra.most_common(12)))
print("class agreement on common objects: %d / %d" % (cls_ok, len(common)))
print("sub-objects of common actors present in B: %d / %d" % (subs_ok, subs_a))
print("properties of A reproduced in B (common objects): %d / %d (%.1f%%)" % (ok, tot, 100.0 * ok / max(1, tot)))
for k, n in lost.most_common(25): print("  %5d  %s" % (n, k))
