"""Apply stock-material ERA fixes to a reconstructed map (editor leg).

Consumes the stock_matfix.py output (<Map>-matfix.json): for every stock
material whose modern tree version DIVERGED from the 4.15-era original the map
author saw (repurposed ShellResources etc.), build an era-correct substitute
under /Game/RecoveredMaps/MatFix/ (MI of M_RecoveredPBR wired to the ORIGINAL
recovered albedo/normal + tint) and repoint every component material slot in
the map that currently resolves to the diverged stock asset.

Stock tree assets are NEVER modified (the base pak + shell scene keep them);
the swap is per-slot component overrides inside OUR umap only, so it ships in
the map pak and cannot regress stock maps.

env: MAPPORT_OUTPKG        /Game/RecoveredMaps/<Map>
     MAPPORT_MATFIX_JSON   stock_matfix.py output
     MAPPORT_MATFIX_CREATED  file to write created/modified pkg list (Mac sync)
     MAPPORT_STATUS        status file
"""
import unreal, os, json
import sys as _sys, os as _os
_f = globals().get('__file__') or ''
for _p in (_os.environ.get('MAPPORT_SCRIPTS') or _os.environ.get('MAPPORT_WORK', ''), _os.path.dirname(_os.path.abspath(_f)) if _f else '', _os.path.dirname(_os.path.dirname(_os.path.abspath(_f))) if _f else ''):
    if _p and _p not in _sys.path: _sys.path.insert(0, _p)
import ue_compat as ue

PKG = os.environ["MAPPORT_OUTPKG"]
FIXJSON = os.environ["MAPPORT_MATFIX_JSON"]
CREATED_OUT = os.environ.get("MAPPORT_MATFIX_CREATED", "")
SF = os.environ.get("MAPPORT_STATUS", (__import__("os").environ.get("MAPPORT_WORK") or "/path/to/work-mapport") + "/matfix_status.txt")
MATFIX_DIR = "/Game/RecoveredMaps/MatFix"
PBR_PARENT = "/Game/RecoveredMaps/M_RecoveredPBR"

open(SF, "w").close()
def m(s):
    with open(SF, "a") as f:
        f.write(str(s) + "\n"); f.flush()
    unreal.log("MATFIX: " + str(s))

fixes = json.load(open(FIXJSON))
if not fixes:
    m("no diverged stock materials for this map")
    fixes = {}

at = unreal.AssetToolsHelpers.get_asset_tools()
mel = unreal.MaterialEditingLibrary
created = []

def exists(p):
    return ue.asset_exists(p)

def ensure_pbr_parent():
    if exists(PBR_PARENT):
        return unreal.load_asset(PBR_PARENT)
    d, name = PBR_PARENT.rsplit("/", 1)
    mat = at.create_asset(name, d, unreal.Material, unreal.MaterialFactoryNew())
    base = mel.create_material_expression(mat, unreal.MaterialExpressionTextureSampleParameter2D, -700, -250)
    base.set_editor_property("parameter_name", "BaseColor")
    wt = unreal.load_asset("/Engine/EngineResources/WhiteSquareTexture")
    if wt:
        base.set_editor_property("texture", wt)
    tint = mel.create_material_expression(mat, unreal.MaterialExpressionVectorParameter, -700, 20)
    tint.set_editor_property("parameter_name", "Tint")
    tint.set_editor_property("default_value", unreal.LinearColor(1, 1, 1, 1))
    mul = mel.create_material_expression(mat, unreal.MaterialExpressionMultiply, -350, -120)
    mel.connect_material_expressions(base, "RGB", mul, "A")
    mel.connect_material_expressions(tint, "", mul, "B")
    mel.connect_material_property(mul, "", unreal.MaterialProperty.MP_BASE_COLOR)
    rough = mel.create_material_expression(mat, unreal.MaterialExpressionScalarParameter, -700, 250)
    rough.set_editor_property("parameter_name", "Roughness")
    rough.set_editor_property("default_value", 0.8)
    mel.connect_material_property(rough, "", unreal.MaterialProperty.MP_ROUGHNESS)
    norm = mel.create_material_expression(mat, unreal.MaterialExpressionTextureSampleParameter2D, -700, 450)
    norm.set_editor_property("parameter_name", "Normal")
    try:
        norm.set_editor_property("sampler_type", unreal.MaterialSamplerType.SAMPLERTYPE_NORMAL)
        fn = unreal.load_asset("/Engine/EngineMaterials/FlatNormal")
        if fn:
            norm.set_editor_property("texture", fn)
    except Exception:
        pass
    mel.connect_material_property(norm, "RGB", unreal.MaterialProperty.MP_NORMAL)
    ue.compile_material(mat, m)
    ue.assets.save_asset(PBR_PARENT)
    created.append(PBR_PARENT)
    m("built PBR parent %s" % PBR_PARENT)
    return mat

def import_texture(png, name, is_normal):
    target = "%s/%s" % (MATFIX_DIR, name)
    if exists(target):
        return target
    task = unreal.AssetImportTask()
    task.filename = png
    task.destination_path = MATFIX_DIR
    task.destination_name = name
    task.automated = True
    task.save = True
    task.replace_existing = True
    at.import_asset_tasks([task])
    if not exists(target):
        m("  tex import FAIL %s" % png)
        return None
    tex = unreal.load_asset(target)
    meta_p = png + ".meta.json"
    srgb = not is_normal
    if os.path.exists(meta_p):
        try:
            srgb = bool(json.load(open(meta_p)).get("srgb", srgb))
        except Exception:
            pass
    try:
        tex.set_editor_property("srgb", False if is_normal else srgb)
        if is_normal:
            tex.set_editor_property("compression_settings",
                                    unreal.TextureCompressionSettings.TC_NORMALMAP)
    except Exception:
        pass
    ue.assets.save_asset(target)
    created.append(target)
    m("  tex OK %s" % target)
    return target

# ---- build the substitutes --------------------------------------------------
parent = ensure_pbr_parent()
swap = {}   # stock pkg path -> MaterialInstanceConstant
for stock, e in sorted(fixes.items()):
    mf_path = "%s/MF_%s" % (MATFIX_DIR, e["name"])
    if not exists(mf_path):
        alb = import_texture(e["albedo_png"], e["albedo_pkg"].rsplit("/", 1)[-1], False) \
            if e.get("albedo_png") else None
        nrm = import_texture(e["normal_png"], e["normal_pkg"].rsplit("/", 1)[-1], True) \
            if e.get("normal_png") else None
        if not alb:
            m("SKIP %s (no albedo imported)" % stock)
            continue
        mic = at.create_asset("MF_%s" % e["name"], MATFIX_DIR,
                              unreal.MaterialInstanceConstant,
                              unreal.MaterialInstanceConstantFactoryNew())
        mel.set_material_instance_parent(mic, parent)
        mel.set_material_instance_texture_parameter_value(mic, "BaseColor",
                                                          unreal.load_asset(alb))
        if nrm:
            mel.set_material_instance_texture_parameter_value(mic, "Normal",
                                                              unreal.load_asset(nrm))
        t = e.get("tint")
        if t:
            mel.set_material_instance_vector_parameter_value(
                mic, "Tint", unreal.LinearColor(t[0], t[1], t[2], 1.0))
        ue.assets.save_asset(mf_path)
        created.append(mf_path)
        m("built %s (albedo=%s normal=%s tint=%s)"
          % (mf_path, e["albedo_pkg"], e.get("normal_pkg"), e.get("tint")))
    mfa = unreal.load_asset(mf_path)
    if mfa:
        swap[stock] = mfa

# ---- repoint every component slot in the map --------------------------------
world = ue.load_map(PKG)
eas = ue.actors()
counts = {}
ncomp = 0
for a in eas.get_all_level_actors():
    for c in a.get_components_by_class(unreal.StaticMeshComponent):
        sm = c.get_editor_property("static_mesh")
        if sm is None:
            continue
        nmats = c.get_num_materials()
        for i in range(nmats):
            cur = c.get_material(i)
            if cur is None:
                continue
            cp = cur.get_path_name().split(".")[0]
            rep = swap.get(cp)
            if rep is not None:
                c.set_material(i, rep)
                counts[cp] = counts.get(cp, 0) + 1
                ncomp += 1
for cp, n in sorted(counts.items(), key=lambda kv: -kv[1]):
    m("repointed %4d slots  %s" % (n, cp))
m("total slots repointed=%d" % ncomp)
m("save_map ok=%s" % ue.save_map(world, PKG))

if CREATED_OUT:
    with open(CREATED_OUT, "w") as f:
        f.write("\n".join(created) + ("\n" if created else ""))
    m("wrote created list (%d) -> %s" % (len(created), CREATED_OUT))
m("done")
