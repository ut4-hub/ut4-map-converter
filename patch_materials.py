"""Patch import_recovered.py: real PBR reconstruction from recovered textures
instead of the flat sandstone substitute.  Idempotent."""
src = open("import_recovered.py").read()
if "M_RecoveredPBR" in src:
    print("already patched")
    raise SystemExit

# ---- replace make_material ---------------------------------------------------
old = '''# ---- material substitute (custom graphs are unrecoverable) ------------------
def make_material(target):
    if exists(target):
        m("mat exists %s" % target); return
    d, name = split(target)
    mic = at.create_asset(name, d, unreal.MaterialInstanceConstant,
                          unreal.MaterialInstanceConstantFactoryNew())
    if mic is None:
        m("mat create FAILED %s" % target); return
    parent = unreal.load_asset(DEFAULT_MESH_MAT)
    if parent:
        try:
            unreal.MaterialEditingLibrary.set_material_instance_parent(mic, parent)
        except Exception as ex:
            m("  parent set failed %s: %r" % (name, ex))
    unreal.EditorAssetLibrary.save_asset(target)
    created.append(target)
    m("mat SUBSTITUTE %s (parent=%s) [custom graph unrecoverable]" % (target, DEFAULT_MESH_MAT))'''

new = '''# ---- material reconstruction ------------------------------------------------
# The custom material GRAPH is unrecoverable, but the cooked pak carries the
# textures it sampled (albedo/normal/roughness - including BAKED Substance
# outputs like MASTER_MATERIAL_Base_Color).  Rebuild each custom material as an
# instance of a generic PBR parent wired to its own recovered textures; only
# when no textures survive do we fall back to the sandstone substitute.
PBR_PARENT = "/Game/RecoveredMaps/M_RecoveredPBR"
MAT_UPGRADE = os.environ.get("MAPPORT_MAT_UPGRADE", "0") == "1"

def ensure_pbr_parent():
    if exists(PBR_PARENT):
        return unreal.load_asset(PBR_PARENT)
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
    mel.recompile_material(mat)
    unreal.EditorAssetLibrary.save_asset(PBR_PARENT)
    m("built PBR parent %s" % PBR_PARENT)
    return mat

def classify_textures(refs):
    base = norm = None
    for r in refs or []:
        pkg = str(r).split(".")[0]
        n = pkg.rsplit("/", 1)[-1].lower()
        if base is None and (any(k in n for k in ("albedo", "base_color", "basecolor", "diffuse")) or n.endswith("_d")):
            base = pkg
        elif norm is None and ("normal" in n or n.endswith("_n")):
            norm = pkg
    return base, norm

def make_material(target, json_file=None):
    if exists(target):
        if not (MAT_UPGRADE and json_file):
            m("mat exists %s" % target); return
        unreal.EditorAssetLibrary.delete_asset(target)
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
        unreal.EditorAssetLibrary.save_asset(target)
        created.append(target)
        m("mat PBR %s base=%s normal=%s" % (target, base_t, norm_t))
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
    unreal.EditorAssetLibrary.save_asset(target)
    created.append(target)
    m("mat SUBSTITUTE %s (parent=%s) [no recoverable textures]" % (target, DEFAULT_MESH_MAT))'''

assert old in src, "make_material anchor missing"
src = src.replace(old, new)

# ---- pass the json file through the manifest loop ---------------------------
old2 = '''    elif kind == "material":
        make_material(path); mat_n += 1; note_present(path)'''
new2 = '''    elif kind == "material":
        make_material(path, os.path.join(RDIR, e.get("file", ""))); mat_n += 1; note_present(path)'''
assert old2 in src, "loop anchor missing"
src = src.replace(old2, new2)

# ---- textures must import BEFORE materials (two-pass over the manifest) -----
old3 = '''for e in manifest:
    kind = e.get("kind")'''
new3 = '''manifest.sort(key=lambda e: {"texture": 0, "mesh": 1}.get(e.get("kind"), 2))
for e in manifest:
    kind = e.get("kind")'''
assert old3 in src, "sort anchor missing"
src = src.replace(old3, new3)

open("import_recovered.py", "w").write(src)
print("patched import_recovered.py")
