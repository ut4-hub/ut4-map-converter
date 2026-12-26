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
import sys as _sys, os as _os
_f = globals().get('__file__') or ''
for _p in (_os.environ.get('MAPPORT_SCRIPTS') or _os.environ.get('MAPPORT_WORK', ''), _os.path.dirname(_os.path.abspath(_f)) if _f else '', _os.path.dirname(_os.path.dirname(_os.path.abspath(_f))) if _f else ''):
    if _p and _p not in _sys.path: _sys.path.insert(0, _p)
import ue_compat as ue

PKG = os.environ.get("MAPPORT_OUTPKG", "/Game/RecoveredMaps/FR-ChocolateFactory")
SF = os.environ.get("MAPPORT_STATUS", "/tmp/fix_liquid_material.txt")
MATFIX = os.environ.get("MAPPORT_MATFIX_DIR", "/Game/RecoveredMaps/MatFix")
CREATED_OUT = os.environ.get("MAPPORT_CREATED_OUT", "")
open(SF, "w").close()
def m(s):
    with open(SF, "a") as f: f.write(str(s) + "\n"); f.flush()
    unreal.log("LIQMAT: " + str(s))

EAL = ue.assets
MEL = unreal.MaterialEditingLibrary
AT = unreal.AssetToolsHelpers.get_asset_tools()

# surfaces to rebind (mesh-name keywords); FLOW_KW -> the animated waterfall variant
SURF_KW = ("water", "chocolate", "tuba", "lava", "slime", "goo", "liquid", "fluid", "waterfall")
FLOW_KW = ("waterfall", "fall", "flow", "cascade", "stream")
BROWN = unreal.LinearColor(0.11, 0.045, 0.02, 1.0)     # dark chocolate
created = []

def build_mat(name, flow):
    dst = MATFIX + "/" + name
    if ue.asset_exists(dst):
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
    ue.compile_material(mat, m)
    EAL.save_asset(dst)
    created.append(dst)
    m("built %s (flow=%s)" % (dst, flow))
    return mat

# --- FIX 2: clean translucent glass ------------------------------------------
# Authored glass (M_Shell_Glass, MI_WR_Glass_05, ...) is BLEND_TRANSLUCENT but
# ships in the BASE pak with a broken/failed Metal (SF_METAL_SM5) shadermap ->
# renders as the engine default OPAQUE grey, so the defender-spawn security-door
# window looks solid.  Rebind any glass/window slot to a KNOWN-GOOD translucent
# glass:
#   primary  = STOCK StarterContent M_Glass (blend verified BLEND_TRANSLUCENT at
#              runtime below; its cooked uexp carries fully-compiled Metal
#              shaders -- ~630KB, never on a Failed-to-compile list);
#   fallback = the minimal custom M_GlassClear (also compiles clean on Metal).
#
# REBIND PERSISTENCE (the bug that shipped an opaque window TWICE): this leg
# runs mid-pipeline, but LATER legs re-save the map and rerun Blueprint
# construction scripts; a BP actor (BP_TeamDoor's SM_SecurityDoor) rebuilds its
# override_materials as [None, MID_lock] -- LENGTH 2, silently dropping the
# glass override on slot 2.  So every rebind is recorded in a MANIFEST
# (MAPPORT_GLASS_MANIFEST) and convert_map.sh re-runs this script as the LAST
# map mutation before export; the re-run re-applies the manifest entries even
# when the wiped slot no longer carries a glass-named material to detect.
GLASS_KW = ("glass", "window", "windshield", "transparent", "wr_glass")
# never treat these as glass even if the name matches (avoid nuking real surfaces)
GLASS_SKIP = ("glasses", "hourglass", "glassware")
GLASS_STOCK = os.environ.get("MAPPORT_GLASS_STOCK", "/Game/StarterContent/Materials/M_Glass")
MANIFEST = os.environ.get("MAPPORT_GLASS_MANIFEST", "")

def build_glass():
    # prefer the stock, proven-translucent glass; verify its blend mode instead
    # of trusting the name ("assigned a material that isn't actually translucent"
    # is the exact failure mode this leg exists to kill).
    if ue.asset_exists(GLASS_STOCK):
        gm = unreal.load_asset(GLASS_STOCK)
        try:
            base = gm if isinstance(gm, unreal.Material) else gm.get_base_material()
            bm = base.get_editor_property("blend_mode")
        except Exception as ex:
            bm = None
            m("  stock glass blend probe failed (%r)" % ex)
        if bm == unreal.BlendMode.BLEND_TRANSLUCENT:
            m("glass = STOCK %s (verified blend=%s)" % (GLASS_STOCK, bm))
            return gm
        m("stock glass %s blend=%s NOT translucent -> custom fallback" % (GLASS_STOCK, bm))
    dst = MATFIX + "/M_GlassClear"
    if ue.asset_exists(dst):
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
    ue.compile_material(mat, m)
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

world = ue.load_map(PKG)
eas = ue.actors()
MAPTOK = PKG.rsplit("/", 1)[-1].lower().replace("-", "_")
rebound = 0
glass_rebound = 0
manifest = {}          # (label, comp_name, slot) -> kind ("glass"|"pool"|"flow")
if MANIFEST and os.path.exists(MANIFEST):
    for ln in open(MANIFEST):
        p = ln.rstrip("\n").split("\t")
        if len(p) == 4:
            manifest[(p[0], p[1], int(p[2]))] = p[3]
    m("manifest: %d prior rebind(s) loaded from %s" % (len(manifest), MANIFEST))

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
                for i in range(nslots):
                    c.set_material(i, target)   # per-slot: survives override-array pruning
                rebound += 1
                kind = "flow" if target is flow_mat else "pool"
                for i in range(nslots):
                    manifest[(a.get_actor_label(), c.get_name(), i)] = kind
                m("rebound %s (%s) -> %s" % (a.get_actor_label(), sm.get_name(),
                             "M_ChocolateFlow" if target is flow_mat else "M_ChocolatePool"))
                continue

        # --- FIX 2: glass rebind (per-slot material-name driven; BSP glass too) ---
        if glass_mat is None:
            continue
        nslots = max(len(sm.get_editor_property("static_materials")), 1)
        touched = False
        for i in range(nslots):
            cur = _slot_mat(c, sm, i)
            if cur is None:
                continue
            if _is_glass_name(cur.get_name()):
                c.set_material(i, glass_mat)   # per-slot: survives override-array pruning
                touched = True
                manifest[(a.get_actor_label(), c.get_name(), i)] = "glass"
        if touched:
            glass_rebound += 1
            m("glass-rebound %s (%s) -> %s" % (a.get_actor_label(), sm.get_name(),
                                               glass_mat.get_name()))

# --- manifest REASSERT pass: re-apply every recorded rebind whose override was
# wiped since (BP construction-script reruns rebuild override_materials without
# our slots).  Runs off the manifest, so it works even when the wiped slot no
# longer exposes a glass/liquid-named material for the keyword detectors.
reasserted = 0
if manifest:
    KIND_MAT = {"glass": glass_mat, "pool": pool_mat, "flow": flow_mat}
    by_label = {}
    for a in eas.get_all_level_actors():
        try:
            by_label[a.get_actor_label()] = a
        except Exception:
            pass
    for (lbl, cname, slot), kind in sorted(manifest.items()):
        target = KIND_MAT.get(kind)
        a = by_label.get(lbl)
        if target is None or a is None:
            continue
        try:
            allc = list(a.get_components_by_class(unreal.StaticMeshComponent))
        except Exception:
            allc = []
        comps = [c for c in allc if c.get_name() == cname]
        if not comps and len(allc) == 1:
            comps = allc          # BP reconstruction can rename the sole component
        for c in comps:
            # NEVER re-save the shell MESH ASSET here: BSP shell meshes without
            # readable editor sections get their render geometry WIPED by a
            # plain re-save (degenerate bounds -> renderer culls -> invisible;
            # the exact FR-Horus pillar failure).  set_material() is the same
            # per-slot path rebuild_bsp_textured uses and persists where a
            # whole-array override_materials set gets pruned to the mesh's slot
            # count.
            cur = None
            ov = list(c.get_editor_property("override_materials"))
            if slot < len(ov):
                cur = ov[slot]
            if cur is None or cur.get_name() != target.get_name():
                c.set_material(slot, target)
                reasserted += 1
                m("REASSERT %s/%s slot%d -> %s (override had been wiped)"
                  % (lbl, cname, slot, target.get_name()))

m("rebound %d liquid-surface component(s)" % rebound)
m("glass-rebound %d component(s) -> translucent %s" % (
    glass_rebound, glass_mat.get_name() if glass_mat else "?"))
m("reasserted %d wiped override slot(s) from manifest" % reasserted)
if MANIFEST and manifest:
    with open(MANIFEST, "w") as f:
        for (lbl, cname, slot), kind in sorted(manifest.items()):
            f.write("%s\t%s\t%d\t%s\n" % (lbl, cname, slot, kind))
if rebound or glass_rebound or reasserted:
    ue.save_map(world, PKG)
if CREATED_OUT and created:
    with open(CREATED_OUT, "a") as f:
        f.write("\n".join(created) + "\n")
m("done")
