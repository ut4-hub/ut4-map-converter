"""Recovered-asset importer (generic map-reconstruction leg).

Reads the dumper `recover` output for a map (meshes -> geometry JSON, textures ->
PNG, materials -> param JSON, all keyed to their ORIGINAL /Game paths) and
re-creates those packages in the editor content tree so the map's actors resolve
them instead of being skipped.  This is what fills the "black / no-floor" holes:
the missing floor/wall/pillar meshes only ever lived in the source cooked pak.

For each entry (from manifest.json), if the target /Game asset does NOT already
exist in the project content tree:
  * mesh     -> UStaticMesh built from positions/normals/uvs/indices/sections,
               one material slot per section, complex-as-simple collision so it
               is both visible AND walkable.  Slot material = a resolvable stock
               default (Temple master) refined per-instance by the actor's
               OverrideMaterials at import_map2 time.
  * texture  -> imported PNG at the original path (srgb from meta).
  * material -> MaterialInstanceConstant parented to a stock master (custom
               source-pak material GRAPHS are unrecoverable; this is an honest
               visual substitute that keeps surfaces textured, not checkered).

Idempotent: skips anything already present.  Records the list of packages it
created to MAPPORT_RECOVER_CREATED so the Mac recook knows what to sync+cook.

env: MAPPORT_RECOVER_DIR   recovered-assets/<Map> dir (has manifest.json)
     MAPPORT_STATUS        status file
     MAPPORT_RECOVER_CREATED  (optional) path to write created-package list
     MAPPORT_DEFAULT_MESH_MAT  (optional) stock material for recovered mesh slots
     MAPPORT_MAT_REALPARENT  0 = off; default: a recovered MaterialInstanceConstant whose parent is in the tree is rebuilt on that parent
"""
import unreal, os, json, math
import sys as _sys, os as _os
_f = globals().get('__file__') or ''
for _p in (_os.environ.get('MAPPORT_SCRIPTS') or _os.environ.get('MAPPORT_WORK', ''), _os.path.dirname(_os.path.abspath(_f)) if _f else '', _os.path.dirname(_os.path.dirname(_os.path.abspath(_f))) if _f else ''):
    if _p and _p not in _sys.path: _sys.path.insert(0, _p)
import ue_compat as ue
try:
    import matcolor                       # colour source of a rebuilt author material (pure python, tools/matcolor)
except Exception as _mcex:
    matcolor = None

def _finite3(p):
    try:
        return (math.isfinite(float(p[0])) and math.isfinite(float(p[1]))
                and math.isfinite(float(p[2])))
    except Exception:
        return False

RDIR = os.environ.get("MAPPORT_RECOVER_DIR",
                      (__import__("os").environ.get("MAPPORT_WORK") or "/path/to/work-mapport") + "/recovered-assets/FR-Horus_WIP03")
SF = os.environ.get("MAPPORT_STATUS", (__import__("os").environ.get("MAPPORT_WORK") or "/path/to/work-mapport") + "/import_recovered_status.txt")
CREATED_OUT = os.environ.get("MAPPORT_RECOVER_CREATED", "")
DEFAULT_MESH_MAT = os.environ.get(
    "MAPPORT_DEFAULT_MESH_MAT",
    "/Game/StarterContent/Materials/M_Rock_Sandstone")

open(SF, "w").close()
def m(s):
    with open(SF, "a") as f:
        f.write(str(s) + "\n"); f.flush()
    unreal.log("RECOVER: " + str(s))

at = unreal.AssetToolsHelpers.get_asset_tools()
created = []

def exists(pkg):
    return ue.asset_exists(pkg)

def split(target):
    d, n = target.rsplit("/", 1)
    return d, n

# ---- default slot material (must resolve) -----------------------------------
default_mat = unreal.load_asset(DEFAULT_MESH_MAT)
if default_mat is None:
    # last-ditch engine default so a slot is never left invalid
    default_mat = unreal.load_asset("/Engine/BasicShapes/BasicShapeMaterial")
m("default mesh slot material=%s loaded=%s" % (DEFAULT_MESH_MAT, default_mat is not None))

# ---- build one static mesh from recovered geometry --------------------------
def build_mesh(j):
    target = j["target"]
    if exists(target):
        m("mesh exists %s" % target); return
    pos = j.get("positions") or []
    idx = j.get("indices") or []
    uvs = j.get("uvs") or []
    nrm = j.get("normals") or []
    secs = j.get("sections") or [{"materialIndex": 0, "firstIndex": 0,
                                  "numTriangles": len(idx) // 3}]
    if not pos or not idx:
        m("mesh SKIP (empty) %s" % target); return
    d, name = split(target)
    sm = at.create_asset(name, d, unreal.StaticMesh, None)
    if sm is None:
        m("mesh create FAILED %s" % target); return
    desc = sm.create_static_mesh_description()
    vids = []
    nan_v = 0
    for p in pos:
        # sanitize NaN/inf vertices -> origin so bounds stay finite (NaN bounds
        # break render culling AND collision = invisible + fall-through floors)
        if not _finite3(p):
            p = (0.0, 0.0, 0.0); nan_v += 1
        vid = desc.create_vertex()
        desc.set_vertex_position(vid, unreal.Vector(float(p[0]), float(p[1]), float(p[2])))
        vids.append(vid)
    nv = len(vids)
    if nan_v:
        m("  WARN %s had %d NaN/inf verts (clamped)" % (target, nan_v))
    # group sections by material slot so multi-material meshes keep their slots
    # (OverrideMaterials on the actor are index-matched to these slots)
    slots = sorted({int(s.get("materialIndex", 0)) for s in secs})
    slot_group = {}
    for si in slots:
        slot_group[si] = desc.create_polygon_group()
    ntri = 0
    for s in secs:
        mi = int(s.get("materialIndex", 0))
        grp = slot_group[mi]
        fi = int(s.get("firstIndex", 0))
        nt = int(s.get("numTriangles", 0))
        for k in range(nt):
            tri_ids = idx[fi + 3 * k: fi + 3 * k + 3]
            if len(tri_ids) < 3:
                continue
            vinst = []
            ok = True
            for vi in tri_ids:
                vi = int(vi)
                if vi < 0 or vi >= nv:
                    ok = False; break
                inst = desc.create_vertex_instance(vids[vi])
                if vi < len(uvs) and uvs[vi]:
                    try:
                        desc.set_vertex_instance_uv(inst, unreal.Vector2D(float(uvs[vi][0]),
                                                                          float(uvs[vi][1])), 0)
                    except Exception:
                        pass
                if vi < len(nrm) and nrm[vi]:
                    try:
                        desc.set_vertex_instance_normal(
                            inst, unreal.Vector(float(nrm[vi][0]), float(nrm[vi][1]),
                                                float(nrm[vi][2])))
                    except Exception:
                        pass
                vinst.append(inst)
            if ok and len(vinst) == 3:
                try:
                    desc.create_triangle(grp, vinst)
                    ntri += 1
                except Exception:
                    pass
    sm.build_from_static_mesh_descriptions([desc])
    # material slots: bind the ORIGINAL slot materials where the dump carries
    # them (mesh JSON materials[] - StaticMaterials or import-table fallback);
    # a lost binding here is what painted obelisks/buildings with the generic
    # Temple-master default (mossy grey) instead of the author look.
    orig_mats = [str(x or "").split(".")[0] for x in (j.get("materials") or [])]
    stat_mats = []
    for k, si in enumerate(slots):
        slot_mat = default_mat
        cand = orig_mats[k] if k < len(orig_mats) else (orig_mats[-1] if orig_mats else None)
        if cand and cand.startswith("/Game/"):
            # cooker refuses /Game/Maps/** packages: relocate those under RecoveredMaps
            if cand.startswith("/Game/Maps/"):
                reloc, have = ue.reloc_target(cand)
                if not have and exists(cand):
                    ue.assets.make_directory("/Game/RecoveredMaps/MatFix")
                    if ue.assets.duplicate_asset(cand, reloc):
                        ue.reloc_mark(reloc, cand)
                        ue.assets.save_asset(reloc)
                        created.append(reloc)
                        m("  relocated uncookable %s -> %s" % (cand, reloc))
                cand = reloc
            cm = unreal.load_asset(cand) if exists(cand) else None
            if cm:
                slot_mat = cm
            else:
                m("  slot %d original material unresolved %s (default kept)" % (si, cand))
        stat_mats.append(unreal.StaticMaterial(material_interface=slot_mat,
                                               material_slot_name="Slot%d" % si))
    try:
        sm.set_editor_property("static_materials", stat_mats)
    except Exception as ex:
        m("  slot assign failed %s: %r" % (name, ex))
    # collision: complex-as-simple so floors/walls block the player
    bs = sm.get_editor_property("body_setup")
    if bs is None:
        sm.set_editor_property("body_setup", unreal.BodySetup())
        bs = sm.get_editor_property("body_setup")
    bs.set_editor_property("collision_trace_flag",
                           unreal.CollisionTraceFlag.CTF_USE_COMPLEX_AS_SIMPLE)
    ue.assets.save_asset(target)
    created.append(target)
    m("mesh OK %s verts=%d tris=%d slots=%d" % (target, nv, ntri, len(slots)))

# ---- texture import ---------------------------------------------------------
def import_texture(target, png_path):
    if exists(target):
        m("tex exists %s" % target); return
    if not os.path.exists(png_path):
        m("tex file MISSING %s" % png_path); return
    d, name = split(target)
    task = unreal.AssetImportTask()
    task.filename = png_path
    task.destination_path = d
    task.destination_name = name
    task.automated = True
    task.save = True
    task.replace_existing = True
    at.import_asset_tasks([task])
    if exists(target):
        meta_p = png_path + ".meta.json"
        if os.path.exists(meta_p):
            try:
                meta = json.load(open(meta_p))
                tex = unreal.load_asset(target)
                tex.set_editor_property("srgb", bool(meta.get("srgb", True)))
                ue.assets.save_asset(target)
            except Exception:
                pass
        created.append(target)
        m("tex OK %s" % target)
    else:
        m("tex FAIL %s" % target)

# ---- material reconstruction ------------------------------------------------
# The custom material GRAPH is unrecoverable, but the cooked pak carries the
# textures it sampled (albedo/normal/roughness - including BAKED Substance
# outputs like MASTER_MATERIAL_Base_Color).  Rebuild each custom material as an
# instance of a generic PBR parent wired to its own recovered textures; only
# when no textures survive do we fall back to the sandstone substitute.
PBR_PARENT = "/Game/RecoveredMaps/M_RecoveredPBR"
MAT_UPGRADE = os.environ.get("MAPPORT_MAT_UPGRADE", "0") == "1"

def master_usage(mat):
    """A stand-in sits on lightmapped meshes and instanced meshes: without the usage flag the game falls back to the
    default material ("missing usage flag StaticLighting": FR-Ashes01's sky stayed a grid).  -> True when changed"""
    ch = False
    for f in ("used_with_static_lighting", "used_with_instanced_static_meshes"):
        try:
            if not mat.get_editor_property(f):
                mat.set_editor_property(f, True); ch = True
        except Exception as ex:
            m("  usage flag %s not set: %r" % (f, ex))
    return ch

def ensure_pbr_parent():
    if exists(PBR_PARENT):
        mat = unreal.load_asset(PBR_PARENT)
        if master_usage(mat): ue.assets.save_asset(PBR_PARENT)   # parents made before the usage flags fell back to the default material
        return mat
    d, name = split(PBR_PARENT)
    mel = unreal.MaterialEditingLibrary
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
    master_usage(mat)
    try:
        mel.recompile_material(mat)
    except Exception:
        pass
    ue.assets.save_asset(PBR_PARENT)
    m("built PBR parent %s" % PBR_PARENT)
    return mat

# Stand-ins by the ORIGINAL material's type.  The cooked Material keeps BlendMode / ShadingModel / TwoSided; an opaque
# lit stand-in for a translucent, additive or unlit material is the wrong surface (opaque glass, black sky domes, dead
# glows).  One master per type; the instance carries the texture, the tint and the TwoSided override.
MASTERS = {"pbr": PBR_PARENT,
           "masked": "/Game/RecoveredMaps/M_RecoveredMasked",
           "translucent": "/Game/RecoveredMaps/M_RecoveredTranslucent",
           "additive": "/Game/RecoveredMaps/M_RecoveredAdditive",
           "unlit": "/Game/RecoveredMaps/M_RecoveredUnlit",
           "unlit_cube": "/Game/RecoveredMaps/M_RecoveredUnlitCube",
           "unlit_translucent": "/Game/RecoveredMaps/M_RecoveredUnlitTranslucent"}
MAT_TYPED = os.environ.get("MAPPORT_MAT_TYPED", "1") == "1"

def master_kind(props):
    bm = str((props or {}).get("BlendMode", "")).split("::")[-1]
    unlit = "Unlit" in str((props or {}).get("ShadingModel", ""))
    # an unlit opaque sky whose emissive is a cube texture sample (FR-8-Ball billiard_hall_1k_Mat): a cube master, not a 2D one
    if unlit and bm in ("", "BLEND_Opaque") and any("ParameterCube" in str((e or {}).get("ObjectName", "")) or "TextureSampleCube" in str((e or {}).get("ObjectName", ""))
                                                    for e in ((props or {}).get("Expressions") or [])):
        return "unlit_cube"
    if bm == "BLEND_Masked": return "masked"
    if bm == "BLEND_Additive": return "additive"
    if bm in ("BLEND_Translucent", "BLEND_Modulate", "BLEND_AlphaComposite"): return "unlit_translucent" if unlit else "translucent"
    return "unlit" if unlit else "pbr"

def ensure_master(kind):
    path = MASTERS[kind]
    if kind == "pbr":
        return ensure_pbr_parent()
    if exists(path):
        mat = unreal.load_asset(path)
        if master_usage(mat): ue.assets.save_asset(path)
        return mat
    d, name = split(path)
    mel = unreal.MaterialEditingLibrary; MP = unreal.MaterialProperty
    mat = at.create_asset(name, d, unreal.Material, unreal.MaterialFactoryNew())
    master_usage(mat)
    if kind == "unlit_cube":
        # Emissive = Cube(sample, coordinates = the engine's default, the reflection vector as in the 4.15 original) * EmissiveScale
        mat.set_editor_property("shading_model", unreal.MaterialShadingModel.MSM_UNLIT)
        mat.set_editor_property("two_sided", True)
        cube = mel.create_material_expression(mat, unreal.MaterialExpressionTextureSampleParameterCube, -800, -250)
        cube.set_editor_property("parameter_name", "Cube")
        sc = mel.create_material_expression(mat, unreal.MaterialExpressionScalarParameter, -800, 20)
        sc.set_editor_property("parameter_name", "EmissiveScale"); sc.set_editor_property("default_value", 1.0)
        mul = mel.create_material_expression(mat, unreal.MaterialExpressionMultiply, -450, -120)
        mel.connect_material_expressions(cube, "RGB", mul, "A"); mel.connect_material_expressions(sc, "", mul, "B")
        mel.connect_material_property(mul, "", MP.MP_EMISSIVE_COLOR)
        try: mel.recompile_material(mat)
        except Exception as ex: m("  recompile skipped for %s: %s" % (name, str(ex)[:80]))
        ue.assets.save_asset(path)
        m("built %s parent %s" % (kind, path))
        return mat
    base = mel.create_material_expression(mat, unreal.MaterialExpressionTextureSampleParameter2D, -800, -250)
    base.set_editor_property("parameter_name", "BaseColor")
    wt = unreal.load_asset("/Engine/EngineResources/WhiteSquareTexture")
    if wt: base.set_editor_property("texture", wt)
    tint = mel.create_material_expression(mat, unreal.MaterialExpressionVectorParameter, -800, 20)
    tint.set_editor_property("parameter_name", "Tint"); tint.set_editor_property("default_value", unreal.LinearColor(1, 1, 1, 1))
    col = mel.create_material_expression(mat, unreal.MaterialExpressionMultiply, -450, -120)
    mel.connect_material_expressions(base, "RGB", col, "A"); mel.connect_material_expressions(tint, "", col, "B")
    def scalar(pname, default, y):
        e = mel.create_material_expression(mat, unreal.MaterialExpressionScalarParameter, -800, y)
        e.set_editor_property("parameter_name", pname); e.set_editor_property("default_value", default); return e
    def times(x, xo, y, yy):
        e = mel.create_material_expression(mat, unreal.MaterialExpressionMultiply, -200, yy)
        mel.connect_material_expressions(x, xo, e, "A"); mel.connect_material_expressions(y, "", e, "B"); return e
    emissive = kind in ("additive", "unlit", "unlit_translucent")
    if emissive:
        mat.set_editor_property("shading_model", unreal.MaterialShadingModel.MSM_UNLIT)
        mel.connect_material_property(times(col, "", scalar("EmissiveScale", 1.0, 200), 0), "", MP.MP_EMISSIVE_COLOR)
    else:
        mel.connect_material_property(col, "", MP.MP_BASE_COLOR)
        mel.connect_material_property(scalar("Roughness", 0.8 if kind == "masked" else 0.2, 200), "", MP.MP_ROUGHNESS)
    if kind == "masked":
        mat.set_editor_property("blend_mode", unreal.BlendMode.BLEND_MASKED)
        mel.connect_material_property(base, "A", MP.MP_OPACITY_MASK)
    elif kind == "additive":
        mat.set_editor_property("blend_mode", unreal.BlendMode.BLEND_ADDITIVE)
    elif kind in ("translucent", "unlit_translucent"):
        mat.set_editor_property("blend_mode", unreal.BlendMode.BLEND_TRANSLUCENT)
        mel.connect_material_property(times(base, "A", scalar("Opacity", 0.5 if kind == "translucent" else 1.0, 380), 300), "", MP.MP_OPACITY)
    try:
        mel.recompile_material(mat)       # refuses under -nullrhi ("this editor has no renderer"); the bake and cook legs compile it
    except Exception as ex:
        m("  recompile skipped for %s: %s" % (name, str(ex)[:80]))
    ue.assets.save_asset(path)
    m("built %s parent %s" % (kind, path))
    return mat

def typed_texture(refs, target):
    """colour/emissive texture for a non-opaque stand-in: the map's own textures before stock utility ones (FR-Ashes01's
    sky lists two stock noise textures before its own cloud texture), never a normal map or a noise/mask helper."""
    own_dir = target.rsplit("/", 1)[0].lower(); cands = []
    for r in refs or []:
        pkg = str(r).split(".")[0]; n = pkg.rsplit("/", 1)[-1].lower()
        if "normal" in n or n.endswith("_n") or n.endswith("_nrm"): continue
        helper = any(k in n for k in ("noise", "mask", "gradient", "rough", "metal", "_ao", "occlusion", "height", "distort", "flow"))
        own = pkg.rsplit("/", 1)[0].lower() == own_dir
        cands.append((0 if own and not helper else 1 if not helper else 2 if own else 3, len(cands), pkg))
    cands = [c for c in sorted(cands) if exists(c[2])]
    return cands[0][2] if cands and cands[0][0] < 3 else None

def make_typed(target, j, kind):
    """-> True when a typed stand-in was made"""
    props = (j.get("properties") or {}).get("Properties") or {}
    d, name = split(target); mel = unreal.MaterialEditingLibrary
    if kind == "unlit_cube":
        cube_p = next((str(r).split(".")[0] for r in (j.get("textureRefs") or []) if exists(str(r).split(".")[0])
                       and isinstance(unreal.load_asset(str(r).split(".")[0]), unreal.TextureCube)), None)
        if cube_p is None:
            m("mat %s: cube texture not in the tree (refs %s) -> stand-in" % (target, [str(r).split(".")[0] for r in (j.get("textureRefs") or [])])); return False
        parent = ensure_master(kind)
        mic = at.create_asset(name, d, unreal.MaterialInstanceConstant, unreal.MaterialInstanceConstantFactoryNew())
        if mic is None or parent is None:
            m("mat create FAILED %s" % target); return False
        mel.set_material_instance_parent(mic, parent)
        mel.set_material_instance_texture_parameter_value(mic, "Cube", unreal.load_asset(cube_p))
        ue.assets.save_asset(target); created.append(target)
        m("mat TYPED %s kind=unlit_cube texture=%s" % (target, cube_p))
        return True
    tex_p = typed_texture(j.get("textureRefs"), target)
    parent = ensure_master(kind)
    mic = at.create_asset(name, d, unreal.MaterialInstanceConstant, unreal.MaterialInstanceConstantFactoryNew())
    if mic is None or parent is None:
        m("mat create FAILED %s" % target); return False
    mel.set_material_instance_parent(mic, parent)
    if tex_p:
        mel.set_material_instance_texture_parameter_value(mic, "BaseColor", unreal.load_asset(tex_p))
    else:
        c = (props.get("EmissiveColor" if kind in ("additive", "unlit", "unlit_translucent") else "BaseColor") or {}).get("Constant")
        if isinstance(c, dict) and (c.get("R", 0) + c.get("G", 0) + c.get("B", 0)) > 0:
            mel.set_material_instance_vector_parameter_value(mic, "Tint", unreal.LinearColor(c.get("R", 0) / 255.0, c.get("G", 0) / 255.0, c.get("B", 0) / 255.0, 1.0))
        elif kind == "translucent":
            mel.set_material_instance_vector_parameter_value(mic, "Tint", unreal.LinearColor(0.75, 0.85, 0.9, 1.0))
        if kind == "translucent":
            mel.set_material_instance_scalar_parameter_value(mic, "Opacity", 0.35)
    if props.get("TwoSided") or kind in ("unlit", "unlit_translucent"):      # a dome is seen from inside
        try:
            o = mic.get_editor_property("base_property_overrides")
            o.set_editor_property("override_two_sided", True); o.set_editor_property("two_sided", True)
            mic.set_editor_property("base_property_overrides", o); mel.update_material_instance(mic)
        except Exception as ex:
            m("  two-sided override failed %s: %r" % (name, ex))
    ue.assets.save_asset(target)
    created.append(target)
    m("mat TYPED %s kind=%s texture=%s two_sided=%s" % (target, kind, tex_p, bool(props.get("TwoSided"))))
    return True


# ---- colour source of a rebuilt author material (matcolor.py) ---------------------------------------------------------
MAT_COLOR = os.environ.get("MAPPORT_MAT_COLOR", "1") == "1" and matcolor is not None    # 0: the old texture choice everywhere
FLAT_TAG = "MapportFlatColor"        # metadata tag on a stand-in whose colour is a flat Tint (value = why)
_RUN_T0 = __import__("time").time()
colour_gaps = []                     # rebuilt opaque Materials that end without any colour source (the MATERIAL-COLOR-CHECK line)
_TC_NAMES = {"TC_NORMALMAP": "TC_Normalmap", "TC_MASKS": "TC_Masks", "TC_GRAYSCALE": "TC_Grayscale", "TC_ALPHA": "TC_Alpha", "TC_HDR": "TC_HDR",
             "TC_DISTANCEFIELDFONT": "TC_DistanceFieldFont", "TC_VECTORDISPLACEMENTMAP": "TC_VectorDisplacementmap", "TC_DISPLACEMENTMAP": "TC_Displacementmap"}

def tc_name(pkg):
    """compression setting of a texture: the recovered texture's own meta first, else the asset in the tree; None when unknown"""
    try:
        meta = os.path.join(RDIR, "textures", pkg.rsplit("/", 1)[-1] + ".png.meta.json")
        if os.path.exists(meta):
            return json.load(open(meta)).get("compression")
        if exists(pkg):
            tex = unreal.load_asset(pkg)
            if tex is not None:
                v = str(tex.get_editor_property("compression_settings")).split(".")[-1].upper()
                return _TC_NAMES.get(v)
    except Exception:
        pass
    return None

def color_decision(j):
    """matcolor.decide for an opaque lit author Material -> dict, or None when the rule is off / failed (old choice stands)"""
    if not MAT_COLOR: return None
    try:
        refs = [str(r).split(".")[0] for r in j.get("textureRefs") or []]
        return matcolor.decide(j, {p: tc_name(p) for p in refs})
    except Exception as ex:
        m("  matcolor failed %s: %r (old texture choice kept)" % (j.get("name"), ex))
        return None

def make_flat(target, d, why):
    """opaque stand-in with no base texture: Tint = the chosen mid-tone, an explicit Roughness, the material's normal map"""
    dd, name = split(target); mel = unreal.MaterialEditingLibrary
    parent = ensure_pbr_parent()
    mic = at.create_asset(name, dd, unreal.MaterialInstanceConstant, unreal.MaterialInstanceConstantFactoryNew())
    if mic is None or parent is None:
        m("mat create FAILED %s" % target); return False
    mel.set_material_instance_parent(mic, parent)
    t = d["tint"]
    mel.set_material_instance_vector_parameter_value(mic, "Tint", unreal.LinearColor(t[0], t[1], t[2], 1.0))
    mel.set_material_instance_scalar_parameter_value(mic, "Roughness", float(d.get("rough") or 0.85))
    if d.get("normal") and exists(d["normal"]):
        nt = unreal.load_asset(d["normal"])
        if nt: mel.set_material_instance_texture_parameter_value(mic, "Normal", nt)
    try:
        EAL.set_metadata_tag(mic, FLAT_TAG, why[:120])
    except Exception as ex:
        m("  tag: %s" % str(ex)[:60])
    ue.assets.save_asset(target)
    created.append(target)
    m("mat TINT %s tint=(%.3f, %.3f, %.3f) roughness=%.2f normal=%s [%s]" % (target, t[0], t[1], t[2], float(d.get("rough") or 0.85), d.get("normal"), why))
    return True

def make_twin(target, d):
    """instance of the stock twin (an author copy of a stock material): its graph and parameter defaults"""
    twin = d["twin"]
    if not in_tree(twin):
        m("mat TWIN-FALLBACK %s twin %s is not in the tree" % (target, twin)); return False
    pa = unreal.load_asset(twin)
    if pa is None or not isinstance(pa, unreal.MaterialInterface):
        m("mat TWIN-FALLBACK %s twin %s does not load as a material" % (target, twin)); return False
    dd, name = split(target); mel = unreal.MaterialEditingLibrary
    mic = at.create_asset(name, dd, unreal.MaterialInstanceConstant, unreal.MaterialInstanceConstantFactoryNew())
    if mic is None:
        m("mat create FAILED %s" % target); return False
    mel.set_material_instance_parent(mic, pa)
    try:
        mel.update_material_instance(mic)
        EAL.set_metadata_tag(mic, REAL_TAG, twin)
    except Exception as ex:
        m("  tag/update: %s" % str(ex)[:60])
    ue.assets.save_asset(target)
    created.append(target)
    m("mat TWIN %s parent=%s [%s]" % (target, twin, d.get("why")))
    return True

def flat_in_chain(q):
    hops = 0
    while q is not None and hops < 16:
        try:
            if EAL.get_metadata_tag(q, FLAT_TAG): return True
            q = q.get_editor_property("parent") if isinstance(q, unreal.MaterialInstance) else None
        except Exception:
            return False
        hops += 1
    return False

def classify_textures(refs):
    base = norm = fallback = None
    for r in refs or []:
        pkg = str(r).split(".")[0]
        n = pkg.rsplit("/", 1)[-1].lower()
        if base is None and (any(k in n for k in ("albedo", "base_color", "basecolor", "diffuse")) or n.endswith("_d")):
            base = pkg
        elif norm is None and ("normal" in n or n.endswith("_n")):
            norm = pkg
        elif fallback is None and not any(k in n for k in
                ("rough", "metal", "_ao", "ambient", "occlusion", "height", "mask", "_m", "_r")):
            fallback = pkg   # unlabeled color texture (e.g. Substance "pharoe")
    return (base or fallback), norm

# ---- instances of a REAL parent ------------------------------------------------
# A recovered MaterialInstanceConstant whose parent is in the content tree (a stock material, or an instance rebuilt here
# before it) is rebuilt as an instance of THAT parent with its recorded parameter values: the parent's graph does the
# work, so the surface looks as authored (FR-City's background buildings are instances of the stock Building_01_Mat with
# a mask texture; as an M_RecoveredPBR stand-in the mask was the base colour).  MAPPORT_MAT_REALPARENT=0 turns it off.
MAT_REALPARENT = os.environ.get("MAPPORT_MAT_REALPARENT", "1") == "1"
MAT_CHAIN_STANDIN = os.environ.get("MAPPORT_MAT_CHAIN_STANDIN", "1") == "1"   # 0: an instance of one of our stand-ins is an independent stand-in, as before
REAL_TAG = "MapportRealParent"       # metadata tag on every instance made here (value = its parent): how an upgrade run knows it is ours
EAL = unreal.EditorAssetLibrary
MAT_FILES = {}                       # manifest material target -> its JSON (filled before the manifest loop; parents are built first)
_mat_done = set(); _mat_stack = []

def in_tree(pkg):
    """kept name; the registry-miss handling (/Game/maps beside /Game/Maps) now lives in ue.asset_exists, which exists() calls"""
    return exists(pkg)

try:
    import case_fold as _cf
    _CONTENT = str(unreal.Paths.project_content_dir()).rstrip("/")
except Exception:
    _cf = None; _CONTENT = ""

def fold(pkg):
    """the folder spellings that already exist in this Content tree (Maps/P4V, not a second Maps/p4v: the cook's file layer ignores case and one would hide the other)"""
    if not _cf or not _CONTENT or not pkg: return pkg
    try: return _cf.fold(_CONTENT, pkg)
    except Exception: return pkg

def game_path(op):
    """dump object path -> package path ('UnrealTournament/Content/A/B.0' and '/Game/A/B.B' -> '/Game/A/B')"""
    op = str(op or "").strip()
    if not op or op == "None": return ""
    d, _, n = op.rpartition("/")
    op = (d + "/" if d else "") + n.split(".")[0]
    for pre, to in (("UnrealTournament/Content/", "/Game/"), ("/UnrealTournament/Content/", "/Game/"), ("Engine/Content/", "/Engine/")):
        if op.startswith(pre): return fold(to + op[len(pre):])
    return fold(op)

def is_standin_instance(a):
    """a MaterialInstanceConstant on the sandstone default, on one of our generic masters, or without a parent"""
    try:
        if isinstance(a, unreal.MaterialInstanceConstant):
            par = a.get_editor_property("parent")
            pp = par.get_path_name().split(".")[0] if par else ""
            return pp in (DEFAULT_MESH_MAT, PBR_PARENT) or pp in MASTERS.values() or par is None
    except Exception:
        pass
    return False

def real_tag(a):
    try:
        return str(EAL.get_metadata_tag(a, REAL_TAG) or "")
    except Exception:
        return ""

def is_our_substitute(target):
    """Only OUR reconstructions may be rebuilt: a MaterialInstanceConstant
    parented to the sandstone default or to one of our masters, or one that carries
    our metadata tag (an instance rebuilt on its real parent).  Real stock/tree
    materials must NEVER be clobbered (regression across every map)."""
    a = unreal.load_asset(target)
    if a is None:
        return True
    if not isinstance(a, unreal.MaterialInstanceConstant):
        return False
    return is_standin_instance(a) or bool(real_tag(a))

def _enum(cls, s, default=None):
    """'EBlendMode::BLEND_AlphaComposite' / 'MSM_DefaultLit' -> the Python enum value"""
    n = str(s or "").split("::")[-1]
    if not n: return default
    pre, _, rest = n.partition("_")
    snake = "".join(("_" + c) if (c.isupper() and i and not rest[i - 1].isupper() and rest[i - 1] != "_") else c for i, c in enumerate(rest))
    for cand in (n.upper(), (pre + "_" + snake).upper()):
        v = getattr(cls, cand, None)
        if v is not None: return v
    return default

def _pname(e):
    return str(e.get("ParameterName") or ((e.get("ParameterInfo") or {}).get("Name")) or "")

def _names(fn, parent):
    """lower-cased parameter names the parent exposes, None when they cannot be read (then every value is applied)"""
    try:
        return set(str(x).lower() for x in fn(parent))
    except Exception:
        return None

def make_instance(target, j):
    """-> True when the instance was rebuilt on its real parent"""
    P = (j.get("properties") or {}).get("Properties") or {}
    par = game_path((P.get("Parent") or {}).get("ObjectPath"))
    if not par or par == target:
        return False
    if par in MAT_FILES and par not in _mat_done and par not in _mat_stack:      # a recovered parent is built first
        make_material(par, MAT_FILES[par])
    if not in_tree(par):
        m("mat INSTANCE-FALLBACK %s parent=%s is not in the tree -> stand-in" % (target, par)); return False
    pa = unreal.load_asset(par)
    if pa is None or not isinstance(pa, unreal.MaterialInterface):
        m("mat INSTANCE-FALLBACK %s parent=%s does not load as a material -> stand-in" % (target, par)); return False
    # a stand-in anywhere in the chain (the parent is a recovered full Material, whose graph is lost): the instance still
    # sits on that rebuilt parent, so the chain stays intact; only parameters the stand-in really has are applied
    q = pa; hops = 0; on_standin = False
    while isinstance(q, unreal.MaterialInstance) and hops < 16:
        if is_standin_instance(q): on_standin = True; break
        q = q.get_editor_property("parent"); hops += 1
    if q is not None and q.get_path_name().split(".")[0] in (list(MASTERS.values()) + [DEFAULT_MESH_MAT]): on_standin = True
    if on_standin and not MAT_CHAIN_STANDIN:
        m("mat INSTANCE-FALLBACK %s parent=%s is one of our stand-ins (MAPPORT_MAT_CHAIN_STANDIN=0) -> stand-in" % (target, par)); return False
    d, name = split(target); mel = unreal.MaterialEditingLibrary
    sn = _names(mel.get_scalar_parameter_names, pa); vn = _names(mel.get_vector_parameter_names, pa); tn = _names(mel.get_texture_parameter_names, pa)
    tps = [game_path(v.get("ObjectPath")) for v in [e.get("ParameterValue") for e in P.get("TextureParameterValues") or []] if isinstance(v, dict)]
    tps = [t for t in tps if t]
    col = typed_texture(tps, target) if (on_standin and tps) else None
    if col and "basecolor" not in (tn or ()):
        # e.g. a sandstone substitute parent: the instance's own colour texture could not be shown on it
        m("mat INSTANCE-FALLBACK %s parent=%s is a stand-in without a BaseColor parameter and the instance has its own colour texture -> stand-in" % (target, par)); return False
    mic = at.create_asset(name, d, unreal.MaterialInstanceConstant, unreal.MaterialInstanceConstantFactoryNew())
    if mic is None:
        m("mat create FAILED %s" % target); return False
    mel.set_material_instance_parent(mic, pa)
    notes = []
    role_flat = ""
    s_ok = s_all = v_ok = v_all = t_ok = t_all = 0
    for e in P.get("ScalarParameterValues") or []:
        n = _pname(e); s_all += 1
        if not n or (sn is not None and n.lower() not in sn): continue
        try:
            mel.set_material_instance_scalar_parameter_value(mic, n, float(e.get("ParameterValue") or 0.0)); s_ok += 1
        except Exception as ex:
            notes.append("scalar %s: %s" % (n, str(ex)[:60]))
    flat = MAT_COLOR and on_standin and flat_in_chain(pa)          # the parent is a flat-colour stand-in of ours
    flat_done = False
    for e in P.get("VectorParameterValues") or []:
        n = _pname(e); v_all += 1; c = e.get("ParameterValue") or {}
        if flat and not flat_done and isinstance(c, dict) and matcolor.is_color_param(n) and (vn is None or "tint" in vn):
            # the author's own colour for this instance: the stand-in's Tint (its colour came from nothing but a guess)
            try:
                mel.set_material_instance_vector_parameter_value(mic, "Tint", unreal.LinearColor(float(c.get("R", 0)), float(c.get("G", 0)), float(c.get("B", 0)), 1.0))
                v_ok += 1; flat_done = True; role_flat = " Tint=%s" % n
                continue
            except Exception as ex:
                notes.append("vector %s -> Tint: %s" % (n, str(ex)[:60]))
        if not n or not isinstance(c, dict) or (vn is not None and n.lower() not in vn): continue
        try:
            mel.set_material_instance_vector_parameter_value(mic, n, unreal.LinearColor(float(c.get("R", 0)), float(c.get("G", 0)), float(c.get("B", 0)), float(c.get("A", 1))))
            v_ok += 1
        except Exception as ex:
            notes.append("vector %s: %s" % (n, str(ex)[:60]))
    for e in P.get("TextureParameterValues") or []:
        n = _pname(e); t_all += 1; v = e.get("ParameterValue")
        tp = game_path(v.get("ObjectPath") if isinstance(v, dict) else v)
        if not n or (tn is not None and n.lower() not in tn):
            notes.append("texture parameter %s is not in the parent" % n); continue
        if not tp:
            continue                                                         # recorded as empty: the parent's default stays
        tex = unreal.load_asset(tp) if in_tree(tp) else None
        if tex is None or not isinstance(tex, unreal.Texture):
            notes.append("texture %s=%s missing (parent default kept)" % (n, tp)); continue
        try:
            mel.set_material_instance_texture_parameter_value(mic, n, tex); t_ok += 1
        except Exception as ex:
            notes.append("texture %s: %s" % (n, str(ex)[:60]))
    unmapped = (s_all - s_ok) + (v_all - v_ok) + (t_all - t_ok)
    role = role_flat
    if on_standin and tn:
        # the stand-in masters expose BaseColor (and Normal on the PBR one): an instance that overrides textures shows its
        # own colour texture there, chosen as for any stand-in; nothing else is guessed
        named = set(_pname(e).lower() for e in P.get("TextureParameterValues") or [])
        nrm = classify_textures(tps)[1] if tps else None
        for pname, tp in (("BaseColor", col), ("Normal", nrm)):
            if not tp or pname.lower() not in tn or pname.lower() in named or not in_tree(tp): continue
            tex = unreal.load_asset(tp)
            if tex is None or not isinstance(tex, unreal.Texture): continue
            try:
                mel.set_material_instance_texture_parameter_value(mic, pname, tex); unmapped -= 1
                role += " %s=%s" % (pname, tp.rsplit("/", 1)[-1])
            except Exception as ex:
                notes.append("texture %s: %s" % (pname, str(ex)[:60]))
    if on_standin:
        notes = [n for n in notes if "is not in the parent" not in n]          # counted in unmapped
    fonts = len(P.get("FontParameterValues") or [])
    # base property overrides: only the ones the dump flags (an unflagged value is the struct default)
    bpo = P.get("BasePropertyOverrides") or {}; bpo_n = 0
    if any(bpo.get(k) for k in bpo if k.startswith("bOverride_")):
        try:
            o = mic.get_editor_property("base_property_overrides")
            if bpo.get("bOverride_BlendMode"):
                o.set_editor_property("override_blend_mode", True); o.set_editor_property("blend_mode", _enum(unreal.BlendMode, bpo.get("BlendMode"), unreal.BlendMode.BLEND_OPAQUE)); bpo_n += 1
            if bpo.get("bOverride_TwoSided"):
                o.set_editor_property("override_two_sided", True); o.set_editor_property("two_sided", bool(bpo.get("TwoSided", False))); bpo_n += 1
            if bpo.get("bOverride_OpacityMaskClipValue"):
                o.set_editor_property("override_opacity_mask_clip_value", True); o.set_editor_property("opacity_mask_clip_value", float(bpo.get("OpacityMaskClipValue", 0.3333))); bpo_n += 1
            if bpo.get("bOverride_ShadingModel"):
                o.set_editor_property("override_shading_model", True); o.set_editor_property("shading_model", _enum(unreal.MaterialShadingModel, bpo.get("ShadingModel"), unreal.MaterialShadingModel.MSM_DEFAULT_LIT)); bpo_n += 1
            if bpo.get("bOverride_DitheredLODTransition"):
                o.set_editor_property("override_dithered_lod_transition", True); o.set_editor_property("dithered_lod_transition", bool(bpo.get("DitheredLODTransition", False))); bpo_n += 1
            mic.set_editor_property("base_property_overrides", o)
        except Exception as ex:
            notes.append("base property overrides: %s" % str(ex)[:80])
    # static switches / component masks: applied only when the dump carries them AND the Python API has the setter
    sp = P.get("StaticParameters") or P.get("StaticParametersRuntime") or {}
    static_set = static_skipped = 0
    setter = getattr(mel, "set_material_instance_static_switch_parameter_value", None)
    for e in sp.get("StaticSwitchParameters") or []:
        n = _pname(e)
        if not e.get("bOverride", True): continue
        if setter is None or not n:
            static_skipped += 1; continue
        try:
            setter(mic, n, bool(e.get("Value"))); static_set += 1
        except Exception as ex:
            static_skipped += 1; notes.append("static switch %s: %s" % (n, str(ex)[:60]))
    static_skipped += len([e for e in (sp.get("StaticComponentMaskParameters") or []) if e.get("bOverride", True)])   # no Python setter
    pm = game_path((P.get("PhysMaterial") or {}).get("ObjectPath"))
    if pm and in_tree(pm):
        try: mic.set_editor_property("phys_material", unreal.load_asset(pm))
        except Exception: pass
    try:
        mel.update_material_instance(mic)       # no recompile_material here: it raises without a renderer (-nullrhi)
    except Exception as ex:
        notes.append("update: %s" % str(ex)[:60])
    try:
        EAL.set_metadata_tag(mic, REAL_TAG, par)
    except Exception as ex:
        notes.append("tag: %s" % str(ex)[:60])
    ue.assets.save_asset(target)
    created.append(target)
    m("mat %s %s parent=%s scalars=%d/%d vectors=%d/%d textures=%d/%d overrides=%d static_set=%d static_skipped=%d%s%s%s" % (
        "INSTANCE-ON-STANDIN" if on_standin else "INSTANCE", target, par, s_ok, s_all, v_ok, v_all, t_ok, t_all, bpo_n, static_set, static_skipped,
        (" unmapped=%d by_role:%s" % (unmapped, role or " none")) if on_standin else "",
        " static_values_not_in_dump=1" if (P.get("bHasStaticPermutationResource") and not sp) else "",
        " fonts_skipped=%d" % fonts if fonts else ""))
    for n in notes: m("  %s" % n)
    return True

def make_material(target, json_file=None):
    if target in _mat_done:                     # already handled as the parent of an earlier instance
        return
    _mat_done.add(target); _mat_stack.append(target)
    try:
        _make_material(target, json_file)
    finally:
        _mat_stack.pop()

def decision_mismatch(target, json_file):
    """the colour rule's decision (TWIN / REBASE) against the asset already in the tree: True when it is one of OUR stand-ins that the rule would build
    differently (FR-Gardens01..03 M_Shell_Rock2: the 2026-12-24 stand-in took the mask shell_pebbles as colour and every later build kept it, 'mat exists (kept)')"""
    if not MAT_COLOR or not json_file or not os.path.exists(json_file): return None
    try:
        j = json.load(open(json_file))
        if j.get("type") != "Material" or master_kind((j.get("properties") or {}).get("Properties")) != "pbr": return None
        d = color_decision(j)
        plain = bool(d) and d["action"] == "TINT" and str(d.get("why") or "").startswith("plain constant colour")
        if not d or (d["action"] not in ("TWIN", "REBASE") and not plain): return None
        a = unreal.load_asset(target)
        if not isinstance(a, unreal.MaterialInstanceConstant) or real_tag(a) or not is_standin_instance(a): return None
        if plain:       # FR-Process WallSimpleGray: our 12-25 instance sits on the textured sandstone default; a flat-colour rebuild has the flat tag
            try:
                if EAL.get_metadata_tag(a, FLAT_TAG): return None
            except Exception: pass
            par = a.get_editor_property("parent"); pp = par.get_path_name().split(".")[0] if par else ""
            return "rule TINT (%s), asset is an instance on %s" % (d["why"], pp.rsplit("/", 1)[-1]) if pp == DEFAULT_MESH_MAT else None
        if d["action"] == "TWIN": return "rule TWIN %s, asset is a stand-in instance" % d["twin"]
        base = d.get("base")
        for tv in a.get_editor_property("texture_parameter_values") or []:
            if str(tv.parameter_info.name) == "BaseColor":
                tex = tv.parameter_value.get_path_name().split(".")[0] if tv.parameter_value else ""
                if base and tex != base: return "rule REBASE base %s, asset has %s" % (base, tex)
        return None
    except Exception as ex:
        m("  decision check failed %s: %r (asset kept)" % (target, ex)); return None

def _make_material(target, json_file=None):
    if exists(target) or (MAT_UPGRADE and in_tree(target)):
        upg = bool(MAT_UPGRADE and json_file and is_our_substitute(target))
        if not upg:
            why = decision_mismatch(target, json_file)
            if why:
                upg = True; m("mat decision-rebuild %s: %s" % (target, why))
        if not upg:
            m("mat exists (kept) %s" % target); return
        ue.assets.delete_asset(target)
        m("mat upgrade: rebuilding %s" % target)
    j = None
    if json_file and os.path.exists(json_file):
        try:
            j = json.load(open(json_file))
        except Exception:
            j = None
    base_t = norm_t = None
    tint = None
    if j:
        base_t, norm_t = classify_textures(j.get("textureRefs"))
        try:
            c = (((j.get("properties") or {}).get("Properties") or {}).get("BaseColor") or {}).get("Constant")
            if isinstance(c, dict) and base_t is None:
                tint = unreal.LinearColor(c.get("R", 128) / 255.0, c.get("G", 128) / 255.0, c.get("B", 128) / 255.0, 1.0)
        except Exception:
            pass
    if j and MAT_REALPARENT and j.get("type") == "MaterialInstanceConstant":
        try:
            if make_instance(target, j): return
        except Exception as ex:
            m("mat INSTANCE failed %s: %r -> stand-in" % (target, ex))
        if in_tree(target): ue.assets.delete_asset(target)
    if j and MAT_TYPED and j.get("type") == "Material":
        kind = master_kind((j.get("properties") or {}).get("Properties"))
        if kind != "pbr":                       # opaque lit materials keep the stand-in they always had
            try:
                if make_typed(target, j, kind): return
            except Exception as ex:
                m("mat TYPED failed %s: %r -> opaque stand-in" % (target, ex))
                if exists(target): ue.assets.delete_asset(target)
    cdec = color_decision(j) if (j and j.get("type") == "Material" and master_kind((j.get("properties") or {}).get("Properties")) == "pbr") else None
    if cdec and cdec["action"] != "KEEP":
        a = cdec["action"]
        if a == "REBASE":
            m("mat COLOR-REBASE %s base %s -> %s [%s]" % (target, base_t, cdec["base"], cdec["why"]))
            base_t, norm_t = cdec["base"], cdec["normal"]
        elif a == "TWIN" and make_twin(target, cdec):
            return
        elif a in ("TINT", "TWIN") and cdec.get("tint"):
            if make_flat(target, cdec, cdec["why"]): return
            if exists(target): ue.assets.delete_asset(target)
    d, name = split(target)
    mel = unreal.MaterialEditingLibrary
    mic = at.create_asset(name, d, unreal.MaterialInstanceConstant,
                          unreal.MaterialInstanceConstantFactoryNew())
    if mic is None:
        m("mat create FAILED %s" % target); return
    base_tex = unreal.load_asset(base_t) if (base_t and exists(base_t)) else None
    if base_tex or (norm_t and exists(norm_t)):
        parent = ensure_pbr_parent()
        mel.set_material_instance_parent(mic, parent)
        if base_tex:
            mel.set_material_instance_texture_parameter_value(mic, "BaseColor", base_tex)
        if norm_t and exists(norm_t):
            nt = unreal.load_asset(norm_t)
            if nt:
                mel.set_material_instance_texture_parameter_value(mic, "Normal", nt)
        ue.assets.save_asset(target)
        created.append(target)
        m("mat PBR %s base=%s normal=%s" % (target, base_t, norm_t))
        if not base_tex: colour_gaps.append(target)
        return
    parent = unreal.load_asset(DEFAULT_MESH_MAT)
    if parent:
        try:
            mel.set_material_instance_parent(mic, parent)
        except Exception as ex:
            m("  parent set failed %s: %r" % (name, ex))
    if tint:
        try:
            mel.set_material_instance_vector_parameter_value(mic, "Tint", tint)
        except Exception:
            pass
    ue.assets.save_asset(target)
    created.append(target)
    m("mat SUBSTITUTE %s (parent=%s) [no recoverable textures]" % (target, DEFAULT_MESH_MAT))
    colour_gaps.append(target)

# ---- cube textures (the dumper's cubemaps/): before any material, a sky material needs its cube in the tree ----------------
try:
    if os.path.isdir(os.path.join(RDIR, "cubemaps")) and os.environ.get("MAPPORT_CUBEMAPS", "1") == "1":
        import import_cubemaps as _ic
        _n, _w = _ic.import_all(os.path.join(RDIR, "cubemaps"), m, os.path.dirname(SF) or "/tmp")
except Exception as _ex:
    m("CUBEMAP-CHECK FAIL cube import raised %r" % (_ex,))

# ---- drive from manifest ----------------------------------------------------
manifest = json.load(open(os.path.join(RDIR, "manifest.json")))
mesh_n = tex_n = mat_n = miss_n = 0
seen = set()
present = []   # every recovered package now in the tree (created OR pre-existing);
               # this is the full set the Mac recook must sync + cook, so it must
               # NOT depend on whether THIS run created them.
def note_present(target):
    if target and exists(target) and target not in present:
        present.append(target)
# textures first, then MATERIALS, then meshes: mesh slot binding (below) must be
# able to load recovered materials, so they have to exist before meshes build.
manifest.sort(key=lambda e: {"texture": 0, "material": 1, "mesh": 2}.get(e.get("kind"), 3))
for e in manifest:
    if e.get("kind") == "material" and e.get("path"):
        MAT_FILES[e["path"]] = os.path.join(RDIR, e.get("file", ""))
m("real-parent instances=%s (static switch setter in this editor: %s)" % (MAT_REALPARENT, hasattr(unreal.MaterialEditingLibrary, "set_material_instance_static_switch_parameter_value")))
for e in manifest:
    kind = e.get("kind")
    path = fold(e.get("path"))
    if kind == "missing":
        m("NOT-IN-PAK (unrecoverable) %s" % path); miss_n += 1; continue
    if kind == "mesh":
        j = json.load(open(os.path.join(RDIR, e["file"])))
        j["target"] = fold(j["target"])
        if j["target"] in seen: continue
        seen.add(j["target"])
        build_mesh(j); mesh_n += 1; note_present(j["target"])
    elif kind == "texture":
        # manifest texture entries carry the pkg path; PNG is textures/<Name>.png
        name = e.get("name") or path.rsplit("/", 1)[-1]
        import_texture(path, os.path.join(RDIR, "textures", name + ".png")); tex_n += 1
        note_present(path)
    elif kind == "material":
        make_material(path, os.path.join(RDIR, e.get("file", ""))); mat_n += 1; note_present(path)

m("processed meshes=%d textures=%d materials=%d not-in-pak=%d created=%d present=%d"
  % (mesh_n, tex_n, mat_n, miss_n, len(created), len(present)))
# report only: opaque stand-ins that ended on the sandstone default or on a normal map alone (nothing says what colour they were)
m("MATERIAL-COLOR-CHECK %s %d materials without a colour source%s" % (
    "FAIL" if colour_gaps else "OK", len(colour_gaps), (": " + ", ".join(g.rsplit("/", 1)[-1] for g in colour_gaps[:12]) + (" ..." if len(colour_gaps) > 12 else "")) if colour_gaps else ""))
# every asset this run made must be a file on disk: FR-TheObservatory's recover leg ran on a content tree whose MyContent folder was read-only, 'save_asset'
# did not raise, the log said INSTANCE-ON-STANDIN, and the next step found no 'Black' (92 % of the BSP polys lost their material)
_unsaved = []
try:
    _croot = unreal.Paths.convert_relative_path_to_full(unreal.Paths.project_content_dir())
    for _t in created:
        _f = os.path.join(_croot, _t[len("/Game/"):] + ".uasset")
        try:
            import case_fold; _f = case_fold.asset_file(_croot, _t)
        except ImportError: pass
        # a rebuilt asset whose old file stays because the write failed (FR-TheObservatory Black) has a file but an old time
        if _t.startswith("/Game/") and not (os.path.exists(_f) and os.path.getmtime(_f) >= _RUN_T0 - 5): _unsaved.append(_t)
except Exception as _ex:
    m("RECOVER-SAVE-CHECK skipped: %r" % (_ex,))
m("RECOVER-SAVE-CHECK %s %d of %d new assets are not on disk%s" % (
    ("FAIL ALL-LOST" if created and len(_unsaved) == len(created) else "FAIL") if _unsaved else "OK", len(_unsaved), len(created), (": " + ", ".join(g.rsplit("/", 1)[-1] for g in _unsaved[:12]) + (" ..." if len(_unsaved) > 12 else "")) if _unsaved else ""))
if CREATED_OUT:
    with open(CREATED_OUT, "w") as f:
        f.write("\n".join(present) + ("\n" if present else ""))
    m("wrote recovered-package list (%d) -> %s" % (len(present), CREATED_OUT))
m("done")
