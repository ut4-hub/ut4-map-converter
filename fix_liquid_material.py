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

# --- FIX 2: clean translucent glass ------------------------------------------
# Authored glass (M_Shell_Glass, MI_WR_Glass_05, ...) is BLEND_TRANSLUCENT but
# its shader graph FAILS to compile on Mac Metal (SF_METAL_SM5) -> renders as the
# engine default OPAQUE grey, so the defender-spawn security-door window looks
# solid.  Build a MINIMAL translucent glass (few expressions -> compiles clean on
# Metal) and rebind any glass/window slot to it.  Generic: keyword-driven.
GLASS_KW = ("glass", "window", "windshield", "transparent", "wr_glass")
# never treat these as glass even if the name matches (avoid nuking real surfaces)
GLASS_SKIP = ("glasses", "hourglass", "glassware")

def build_glass():
    dst = MATFIX + "/M_GlassClear"
    if EAL.does_asset_exist(dst):
        return unreal.load_asset(dst)
    EAL.make_directory(MATFIX)
    mat = AT.create_asset("M_GlassClear", MATFIX, unreal.Material, unreal.MaterialFactoryNew())
    if mat is None:
        m("FAIL create %s" % dst); return None
    mat.set_editor_property("blend_mode", unreal.BlendMode.BLEND_TRANSLUCENT)
    try:
        # translucency lit so it still catches spec highlights
        mat.set_editor_property("translucency_lighting_mode",
                                unreal.TranslucencyLightingMode.TLM_SURFACE_PER_PIXEL_LIGHTING)
    except Exception as ex:
        m("  glass lighting-mode set skipped (%r)" % ex)
    mat.set_editor_property("two_sided", True)
    # faint cool tint
    col = MEL.create_material_expression(mat, unreal.MaterialExpressionConstant3Vector, -600, 0)
    col.set_editor_property("constant", unreal.LinearColor(0.55, 0.62, 0.70, 1.0))
    MEL.connect_material_property(col, "", unreal.MaterialProperty.MP_BASE_COLOR)
    opac = MEL.create_material_expression(mat, unreal.MaterialExpressionConstant, -600, 140)
    opac.set_editor_property("r", 0.18)                 # see-through
    MEL.connect_material_property(opac, "", unreal.MaterialProperty.MP_OPACITY)
    rough = MEL.create_material_expression(mat, unreal.MaterialExpressionConstant, -600, 240)
    rough.set_editor_property("r", 0.05)                # polished
    MEL.connect_material_property(rough, "", unreal.MaterialProperty.MP_ROUGHNESS)
    spec = MEL.create_material_expression(mat, unreal.MaterialExpressionConstant, -600, 340)
    spec.set_editor_property("r", 1.0)
    MEL.connect_material_property(spec, "", unreal.MaterialProperty.MP_SPECULAR)
    MEL.recompile_material(mat)
    EAL.save_asset(dst)
    created.append(dst)
    m("built %s (translucent glass)" % dst)
    return mat

def _is_glass_name(nm):
    low = nm.lower()
    if any(s in low for s in GLASS_SKIP):
        return False
    return any(k in low for k in GLASS_KW)

pool_mat = build_mat("M_ChocolatePool", False)
flow_mat = build_mat("M_ChocolateFlow", True)
glass_mat = build_glass()

world = unreal.EditorLoadingAndSavingUtils.load_map(PKG)
eas = unreal.get_editor_subsystem(unreal.EditorActorSubsystem)
MAPTOK = PKG.rsplit("/", 1)[-1].lower().replace("-", "_")
rebound = 0
glass_rebound = 0

def _slot_mat(c, sm, i):
    """effective material for slot i: component override wins, else mesh slot."""
    ov = c.get_editor_property("override_materials")
    if i < len(ov) and ov[i] is not None:
        return ov[i]
    sms = sm.get_editor_property("static_materials")
    if i < len(sms):
        mi = sms[i].get_editor_property("material_interface")
        return mi
    return None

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
        is_shell = any(s in sm.get_name().lower()
                       for s in ("_bsp_", "blockingvol", "_collision", "_landscape"))

        # --- liquid surface rebind (mesh-name driven) ---
        if any(k in mn for k in SURF_KW) and not is_shell:
            target = flow_mat if any(k in mn for k in FLOW_KW) else pool_mat
            if target is not None:
                nslots = len(sm.get_editor_property("static_materials")) or 1
                c.set_editor_property("override_materials", [target] * nslots)
                rebound += 1
                m("rebound %s (%s) -> %s" % (a.get_actor_label(), sm.get_name(),
                             "M_ChocolateFlow" if target is flow_mat else "M_ChocolatePool"))
                continue

        # --- FIX 2: glass rebind (per-slot material-name driven; BSP glass too) ---
        if glass_mat is None:
            continue
        nslots = max(len(sm.get_editor_property("static_materials")), 1)
        ov = list(c.get_editor_property("override_materials"))
        while len(ov) < nslots:
            ov.append(None)
        touched = False
        for i in range(nslots):
            cur = _slot_mat(c, sm, i)
            if cur is None:
                continue
            if _is_glass_name(cur.get_name()):
                ov[i] = glass_mat
                touched = True
        if touched:
            c.set_editor_property("override_materials", ov)
            glass_rebound += 1
            m("glass-rebound %s (%s) -> M_GlassClear" % (a.get_actor_label(), sm.get_name()))

m("rebound %d liquid-surface component(s)" % rebound)
m("glass-rebound %d component(s) -> translucent M_GlassClear" % glass_rebound)
if rebound or glass_rebound:
    unreal.EditorLoadingAndSavingUtils.save_map(world, PKG)
if CREATED_OUT and created:
    with open(CREATED_OUT, "a") as f:
        f.write("\n".join(created) + "\n")
m("done")
