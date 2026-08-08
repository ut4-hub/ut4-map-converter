"""fix_liquid_material.py -- give reconstructed liquid surfaces a real material.

The chocolate pool renders GREY: its authored material MI_TubaWater (stock, 236
expressions, translucent) FAILS to compile on Mac Metal (SF_METAL_SM5) -> engine
default grey, and the map-local M_Chocolate/M_ChocolateWaterfall relocated by the
converter are TEXTURELESS opaque stubs (used_textures=[]) -> also grey.  Build a
real BROWN opaque chocolate material (cooks fine on Metal) and rebind every
liquid-SURFACE mesh (pool planes + waterfall) to it -- pool = static brown,
waterfall/flow = brown with a Panner-driven brightness wave so it visibly flows.

Generic: keyword-driven (water/chocolate/tuba/lava/...); no-op when a map has no
liquid surfaces.  Detect the surface by MESH NAME (pickups carry liquid materials
but aren't surfaces).

env: MAPPORT_OUTPKG, MAPPORT_STATUS, MAPPORT_MATFIX_DIR, MAPPORT_CREATED_OUT
"""
import unreal, os

PKG = os.environ.get("MAPPORT_OUTPKG", "/Game/RecoveredMaps/FR-ChocolateFactory")
SF = os.environ.get("MAPPORT_STATUS", "/tmp/fix_liquid_material.txt")
MATFIX = os.environ.get("MAPPORT_MATFIX_DIR", "/Game/RecoveredMaps/MatFix")
CREATED_OUT = os.environ.get("MAPPORT_CREATED_OUT", "")
open(SF, "w").close()
def m(s):
    with open(SF, "a") as f: f.write(str(s) + "\n"); f.flush()
    unreal.log("LIQMAT: " + str(s))

EAL = unreal.EditorAssetLibrary
MEL = unreal.MaterialEditingLibrary
AT = unreal.AssetToolsHelpers.get_asset_tools()

# surfaces to rebind (mesh-name keywords); FLOW_KW -> the animated waterfall variant
SURF_KW = ("water", "chocolate", "tuba", "lava", "slime", "goo", "liquid", "fluid", "waterfall")
FLOW_KW = ("waterfall", "fall", "flow", "cascade", "stream")
BROWN = unreal.LinearColor(0.11, 0.045, 0.02, 1.0)     # dark chocolate
created = []

def build_mat(name, flow):
    dst = MATFIX + "/" + name
    if EAL.does_asset_exist(dst):
        return unreal.load_asset(dst)
    EAL.make_directory(MATFIX)
    mat = AT.create_asset(name, MATFIX, unreal.Material, unreal.MaterialFactoryNew())
    if mat is None:
        m("FAIL create %s" % dst); return None
    col = MEL.create_material_expression(mat, unreal.MaterialExpressionConstant3Vector, -600, 0)
    col.set_editor_property("constant", BROWN)
    if flow:
        # Panner-driven downward-moving brightness bands -> visible chocolate flow
        try:
            tc = MEL.create_material_expression(mat, unreal.MaterialExpressionTextureCoordinate, -1100, 250)
            pan = MEL.create_material_expression(mat, unreal.MaterialExpressionPanner, -900, 250)
            pan.set_editor_property("speed_x", 0.0); pan.set_editor_property("speed_y", 0.35)
            MEL.connect_material_expressions(tc, "", pan, "Coordinate")
            mask = MEL.create_material_expression(mat, unreal.MaterialExpressionComponentMask, -700, 250)
            mask.set_editor_property("r", False); mask.set_editor_property("g", True)
            mask.set_editor_property("b", False); mask.set_editor_property("a", False)
            MEL.connect_material_expressions(pan, "", mask, "")
            mul = MEL.create_material_expression(mat, unreal.MaterialExpressionMultiply, -560, 250)
            mul.set_editor_property("const_b", 6.0)
            MEL.connect_material_expressions(mask, "", mul, "A")
            frac = MEL.create_material_expression(mat, unreal.MaterialExpressionFrac, -430, 250)
            MEL.connect_material_expressions(mul, "", frac, "")
            # base * (0.6 + 0.4*frac)
            sc = MEL.create_material_expression(mat, unreal.MaterialExpressionMultiply, -300, 250)
            sc.set_editor_property("const_b", 0.4)
            MEL.connect_material_expressions(frac, "", sc, "A")
            add = MEL.create_material_expression(mat, unreal.MaterialExpressionAdd, -180, 250)
            add.set_editor_property("const_b", 0.6)
            MEL.connect_material_expressions(sc, "", add, "A")
            tint = MEL.create_material_expression(mat, unreal.MaterialExpressionMultiply, -120, 0)
            MEL.connect_material_expressions(col, "", tint, "A")
            MEL.connect_material_expressions(add, "", tint, "B")
            MEL.connect_material_property(tint, "", unreal.MaterialProperty.MP_BASE_COLOR)
        except Exception as ex:
            m("  flow-node build failed (%r) -> static brown" % ex)
            MEL.connect_material_property(col, "", unreal.MaterialProperty.MP_BASE_COLOR)
    else:
        MEL.connect_material_property(col, "", unreal.MaterialProperty.MP_BASE_COLOR)
    # wet look
    rough = MEL.create_material_expression(mat, unreal.MaterialExpressionConstant, -600, 220)
    rough.set_editor_property("r", 0.18)
    MEL.connect_material_property(rough, "", unreal.MaterialProperty.MP_ROUGHNESS)
    spec = MEL.create_material_expression(mat, unreal.MaterialExpressionConstant, -600, 320)
    spec.set_editor_property("r", 0.9)
    MEL.connect_material_property(spec, "", unreal.MaterialProperty.MP_SPECULAR)
    mat.set_editor_property("blend_mode", unreal.BlendMode.BLEND_OPAQUE)
    mat.set_editor_property("two_sided", True)
    MEL.recompile_material(mat)
    EAL.save_asset(dst)
    created.append(dst)
    m("built %s (flow=%s)" % (dst, flow))
    return mat

pool_mat = build_mat("M_ChocolatePool", False)
flow_mat = build_mat("M_ChocolateFlow", True)

world = unreal.EditorLoadingAndSavingUtils.load_map(PKG)
eas = unreal.get_editor_subsystem(unreal.EditorActorSubsystem)
MAPTOK = PKG.rsplit("/", 1)[-1].lower().replace("-", "_")
rebound = 0
for a in eas.get_all_level_actors():
    try:
        comps = a.get_components_by_class(unreal.StaticMeshComponent)
    except Exception:
        continue
    for c in comps:
        sm = c.get_editor_property("static_mesh")
        if not sm:
            continue
        mn = sm.get_name().lower().replace(MAPTOK, "")
        if not any(k in mn for k in SURF_KW):
            continue
        # skip the big BSP shell / collision meshes (name carried the map token)
        if any(s in sm.get_name().lower() for s in ("_bsp_", "blockingvol", "_collision", "_landscape")):
            continue
        target = flow_mat if any(k in mn for k in FLOW_KW) else pool_mat
        if target is None:
            continue
        nslots = len(sm.get_editor_property("static_materials")) or 1
        c.set_editor_property("override_materials", [target] * nslots)
        rebound += 1
        m("rebound %s (%s) -> %s" % (a.get_actor_label(), sm.get_name(),
                                     "M_ChocolateFlow" if target is flow_mat else "M_ChocolatePool"))
m("rebound %d liquid-surface component(s)" % rebound)
if rebound:
    unreal.EditorLoadingAndSavingUtils.save_map(world, PKG)
if CREATED_OUT and created:
    with open(CREATED_OUT, "a") as f:
        f.write("\n".join(created) + "\n")
m("done")
