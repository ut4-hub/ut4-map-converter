#!/usr/bin/env python3
"""Read-only survey of the Landscape actors of every map under a mapsrc-out dir: LandscapeMaterial, whether its Material is in the
mapsrc (author's) / in the content tree, its texture list, the layers (LandscapeLayerInfo names) the components allocate, whether the
weightmap textures are in the bundle.  usage: landscape_survey.py MAPSRC_OUT [STOCK_CONTENT_DIR] > survey.jsonl"""
import os, sys, json, re, collections
root = sys.argv[1]
stock = sys.argv[2] if len(sys.argv) > 2 else ""
def in_tree(p): return bool(stock) and os.path.exists(os.path.join(stock, p[len("/Game/"):] + ".uasset"))
def pk(p): return str(p or "").split(".")[0]
for m in sorted(os.listdir(root)):
    lp = os.path.join(root, m, "mapsrc", "landscape.json")
    if not os.path.exists(lp) or os.path.getsize(lp) < 30: continue
    mj = json.load(open(os.path.join(root, m, "mapsrc", "map.json")))
    mats = {}
    md = os.path.join(root, m, "mapsrc", "materials")
    for f in os.listdir(md):
        j = json.load(open(os.path.join(md, f))); mats[j.get("target")] = j
    out = dict(map=m, actors=[], comps=0, layers=collections.Counter(), weight_tex_in_bundle=0)
    bt = os.path.join(root, m, "bundle", "textures")
    btex = set(os.listdir(bt)) if os.path.isdir(bt) else set()
    for a in mj["actors"]:
        if not a["class"].endswith(("Landscape.Landscape", "LandscapeProxy", "LandscapeStreamingProxy")): continue
        lm = pk(((a.get("props") or {}).get("LandscapeMaterial") or {}).get("$asset"))
        info = dict(name=a["name"], material=lm, in_mapsrc=lm in mats, in_tree=in_tree(lm),
                    mtype=(mats.get(lm) or {}).get("type"))
        j = mats.get(lm); steps = 0
        while j and j.get("type") == "MaterialInstanceConstant" and steps < 8:       # up to the Material
            par = pk(((j["properties"]["Properties"].get("Parent") or {}).get("ObjectPath"))).replace("UnrealTournament/Content/", "/Game/")
            j = mats.get(par); steps += 1
        info["base_material"] = j.get("target") if j else None
        info["base_textures"] = [t.split(".")[0].rsplit("/", 1)[-1] for t in (j or {}).get("textureRefs", [])]
        info["comp_layers"] = {}
        out["actors"].append(info)
        for s in a.get("sub", []) or []:
            if s["class"].endswith("LandscapeComponent"):
                out["comps"] += 1
                al = sorted((s.get("props") or {}).get("WeightmapLayerAllocations") or [], key=lambda x: (x.get("WeightmapTextureIndex", 0), x.get("WeightmapTextureChannel", 0)))
                info["comp_layers"][s["name"]] = [pk((x.get("LayerInfo") or {}).get("$asset")).rsplit("/", 1)[-1] for x in al]
                for al in (s.get("props") or {}).get("WeightmapLayerAllocations") or []:
                    out["layers"][pk((al.get("LayerInfo") or {}).get("$asset")).rsplit("/", 1)[-1]] += 1
                for wt in (s.get("props") or {}).get("WeightmapTextures") or []:
                    r = wt.get("$ref", "").lstrip("~")
                    if (r + ".png") in btex: out["weight_tex_in_bundle"] += 1
    out["layers"] = dict(out["layers"])
    print(json.dumps(out))
