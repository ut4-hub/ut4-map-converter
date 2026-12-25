"""Terrain material of a rebuilt Landscape (pure python; import_landscape.py calls it, tools/matcolor/test_landscape.py tests it).

The terrain is rebuilt as a static mesh, so the Landscape material itself can never be used when it is layered (weight maps; the
layer blend shows nothing on a mesh), and the weight map textures are not in the source (the bundle has only the heightmaps; the
level dump lists them as Texture2D_n of the level package).  What the source does keep: the Landscape's material, the textures of
a recovered layered material, and for every component the layers it allocates (LandscapeLayerInfo names, in channel order).
Plan, per Landscape actor:
  PLAIN-TREE    the material is in the content tree and is not layered (a stock plain material): use it as it is
  PLAIN-AUTHOR  the author's own plain material (rebuilt by the stand-in leg at its path): use it
  LAYERS        a layered material: the layer allocated by the most components that has a colour texture (matched by the layer's
                name) covers the whole terrain, ONE slot (weights unknown: per-component layers would be a patchwork of guesses)
  SAND          nothing usable: the old Tuba sand stand-in (reported by MATERIAL-COLOR-CHECK)
"""
import re
import matcolor

LAND_EXPR = ("LandscapeLayerBlend", "LandscapeLayerCoords", "LandscapeLayerSample", "LandscapeLayerWeight", "LandscapeLayerSwitch")

def _pk(p):
    p = str(p or "").split(".")[0]
    for pre in ("UnrealTournament/Content/", "/UnrealTournament/Content/"):
        if p.startswith(pre): return "/Game/" + p[len(pre):]
    return p

def chain(pkg, recovered):
    """-> (base recovered Material JSON or None, [instance JSONs up to it])"""
    j = recovered(pkg); seen = []
    while j is not None and j.get("type") == "MaterialInstanceConstant" and len(seen) < 8:
        seen.append(j)
        par = _pk((((j.get("properties") or {}).get("Properties") or {}).get("Parent") or {}).get("ObjectPath"))
        j = recovered(par)
    return j, seen

def layer_key(name):
    return re.sub(r"(?i)_?layerinfo$", "", str(name).split("/")[-1].split(".")[0])

def match_layer_textures(layers, refs, tcs=None):
    """layer name -> (colour texture, normal texture or None)"""
    tcs = tcs or {}; refs = [str(r).split(".")[0] for r in refs]
    roles = {p: matcolor.texture_role(p, tcs.get(p)) for p in refs}
    out = {}
    for ly in layers:
        k = layer_key(ly).lower(); kt = set(matcolor.tokens(layer_key(ly)))
        col = [p for p in refs if roles[p] in ("albedo", "color") and matcolor.stem(p).lower().startswith(k)]
        if not col and kt:
            col = [p for p in refs if roles[p] in ("albedo", "color") and kt <= set(matcolor.tokens(matcolor.stem(p)))]
        if not col: continue
        nrm = [p for p in refs if roles[p] == "normal" and matcolor.stem(p).lower().startswith(k)]
        out[ly] = (col[0], nrm[0] if nrm else None)
    return out

def plan(mat_pkg, comp_layers, recovered, in_tree, layered_stock, tcs=None):
    """mat_pkg: the Landscape actor's LandscapeMaterial (/Game/...); comp_layers: {component: [layer names in channel order]};
    recovered(pkg) -> material JSON of the mapsrc or None; in_tree(pkg) -> bool; layered_stock: {pkg: textures} (matcolor_landscape.LAYERED)"""
    mat_pkg = _pk(mat_pkg)
    out = dict(kind="SAND", material=None, layer_tex={}, comp_layer={}, why="")
    if not mat_pkg:
        out["why"] = "no LandscapeMaterial"; return out
    base, insts = chain(mat_pkg, recovered)
    layers = sorted({l for ls in comp_layers.values() for l in ls})
    if mat_pkg in layered_stock or (base is not None and any(k in matcolor.expr_counts((base.get("properties") or {}).get("Properties")) for k in LAND_EXPR)):
        refs = list(base.get("textureRefs") or []) if base is not None else list(layered_stock.get(mat_pkg, ()))
        lt = match_layer_textures(layers, refs, tcs)
        if not lt:                                             # layers not named like the textures: the first colour texture for everything
            col = [p for p in refs if matcolor.texture_role(p, (tcs or {}).get(str(p).split(".")[0])) in ("albedo", "color")]
            if not col:
                out["why"] = "layered material %s: no colour texture to take" % matcolor.stem(mat_pkg); return out
            lt = {"*": (str(col[0]).split(".")[0], None)}
        freq = {}
        for ls in comp_layers.values():
            for l in ls:
                if l in lt: freq[l] = freq.get(l, 0) + 1
        glob = max(lt, key=lambda l: (freq.get(l, 0), -sorted(lt).index(l))) if lt else None
        # the weights are not in the source, so a per-component layer is a guess and a patchwork of guesses looks worse than one
        # plain ground: ONE texture for the whole terrain, the layer allocated by the most components
        lt = {glob: lt[glob]}
        cl = {c: glob for c in comp_layers}
        out.update(kind="LAYERS", layer_tex=lt, comp_layer=cl, why="layered material %s: one texture for the whole terrain (%s, the most allocated layer), weights not in the source" % (matcolor.stem(mat_pkg), glob))
        return out
    if in_tree(mat_pkg):
        out.update(kind="PLAIN-TREE", material=mat_pkg, why="plain material of the tree"); return out
    if base is not None:
        out.update(kind="PLAIN-AUTHOR", material=mat_pkg, why="author's plain material, rebuilt by the stand-in leg"); return out
    out["why"] = "material %s is neither in the tree nor in the source" % mat_pkg
    return out
