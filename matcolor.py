"""Colour source of a rebuilt author material (pure python, no editor: the stand-in leg `import_recovered.py` calls it, and
`tools/matcolor/census.py` / `tools/matcolor/test_matcolor.py` run it offline on the real mapsrc material files).

Why it exists.  A map's own full Material has no graph in the cooked source, only its property list, the textures it referenced
and the parameter expression objects.  The stand-in leg wired the FIRST texture that is not obviously a roughness/mask/normal
one as base colour.  That test was name based and let through
  * a second normal map (a material with two normal maps took the second as colour: purple surfaces),
  * noise / gradient / detail / height textures,
  * the plain-named texture of a mask set: FR-Gardens01/02/03 M_Shell_Rock2 samples shell_cloud_mask, shell_pebbles,
    shell_rock_mask and is coloured by four vector PARAMETERS (ColorA..ColorD) that those masks blend; the pebbles texture
    (white speckles on black) became the base colour: black glossy rock,
  * nothing at all while colour parameters exist (the sandstone default, whatever the author painted: green grass terraces).
The rule here keeps every material whose chosen base is a real colour texture exactly as before and only acts on the cases above:
  1. the colour texture is searched again with roles (compression setting from the bundle / package header first, names second),
  2. a stock TWIN (an author copy of a stock material: the same texture list, the same parameter expression objects, a similar
     name; M_Shell_Rock2 is a copy of the stock M_Shell_Rock) is used as the parent: its real graph and parameter defaults,
  3. else a flat mid-tone chosen by name (grass green, stone, wood, ...; neutral grey when the name says nothing), never black,
     with an explicit rough Roughness (the generic parent defaults to 0.8; the glossy look came from the black base).
"""
import re

# compression settings that are never a colour texture
TC_NORMAL = ("TC_Normalmap", "TC_VectorDisplacementmap")
TC_DATA = ("TC_Masks", "TC_Grayscale", "TC_Alpha", "TC_HDR", "TC_DistanceFieldFont", "TC_Displacementmap")

_ALBEDO = ("albedo", "base_color", "basecolor", "diffuse")
# whole name tokens (split on non-letters and camel case, digits dropped) that mark a data texture
_DATA_TOKENS = {"mask", "masks", "noise", "gradient", "rough", "roughness", "metal", "metallic", "metalness", "spec", "specular",
                "ao", "occlusion", "occlution", "ambient", "height", "heightmap", "disp", "displacement", "detail", "details", "flow",
                "distort", "distortion", "falloff", "flicker", "scanline", "scanlines", "ramp", "lut", "orm", "rma", "mrao",
                "h", "r", "m", "e", "emissive", "opacity", "alpha", "bump", "ripples", "random", "angles"}
_NORMAL_TOKENS = {"n", "nrm", "nrml", "normal", "normals", "nm"}
_DATA_SUBSTR = ("mask", "rough", "occlu", "ambient", "metallic", "specular", "heightmap")
# the old test, kept verbatim as substrings: a texture that matched one of these was never the base colour
_OLD_EXCLUDE = ("rough", "metal", "_ao", "ambient", "occlusion", "height", "mask", "_m", "_r")

def tokens(name):
    s = re.sub(r"([a-z])([A-Z])", r"\1_\2", name)
    return [t for t in re.split(r"[^A-Za-z]+", s.lower()) if t]

def stem(pkg):
    return str(pkg).split(".")[0].rsplit("/", 1)[-1]

def is_labeled_albedo(pkg):
    n = stem(pkg).lower()
    return any(k in n for k in _ALBEDO) or n.endswith("_d") or n.endswith("_bc") or n.endswith("_diff")

def texture_role(pkg, tc=None):
    """'normal' | 'data' | 'albedo' | 'color'.  tc = compression setting name when known (bundle meta / package header).
    A data token counts only as the LAST word of the name (T_Brick_M, shell_pebbles_mask, T_Cave_Noise_14), a normal token too
    (T_Pipes1_N); 'mask' counts anywhere (the old test did); "T_Metal_01_D_repurposed" is a colour texture."""
    n = stem(pkg).lower()
    t = tokens(stem(pkg))
    last = t[-1] if t else ""
    if tc in TC_NORMAL or last in _NORMAL_TOKENS or "normal" in n or "nrm" in t:
        return "normal"
    if is_labeled_albedo(pkg):
        return "albedo"
    if tc in TC_DATA or last in _DATA_TOKENS or any(k in n for k in _DATA_SUBSTR):
        return "data"
    return "color"

def classify_textures_old(refs):
    """the leg's original choice, verbatim (import_recovered.classify_textures)"""
    base = norm = fallback = None
    for r in refs or []:
        pkg = str(r).split(".")[0]
        n = pkg.rsplit("/", 1)[-1].lower()
        if base is None and (any(k in n for k in ("albedo", "base_color", "basecolor", "diffuse")) or n.endswith("_d")):
            base = pkg
        elif norm is None and ("normal" in n or n.endswith("_n")):
            norm = pkg
        elif fallback is None and not any(k in n for k in _OLD_EXCLUDE):
            fallback = pkg
    return (base or fallback), norm

def expr_counts(props):
    """class -> count of the parameter expression objects the dump lists (Expressions[].ObjectName 'MaterialExpressionX'...)"""
    out = {}
    for e in (props or {}).get("Expressions") or []:
        if not e: continue
        m = re.match(r"MaterialExpression(\w+)'", str(e.get("ObjectName", "")))
        if m: out[m.group(1)] = out.get(m.group(1), 0) + 1
    return out

def is_mask_set(refs, roles, ex):
    """FR-Gardens M_Shell_Rock2: several mask textures plus one plain-named one, coloured by vector parameters.  The plain-named
    texture is one more weight/detail map, not the colour: >= 2 vector parameters, no albedo-labelled texture, and more mask
    textures (by name token 'mask' or compression) than colour candidates."""
    if ex.get("VectorParameter", 0) < 2: return False
    if any(r == "albedo" for r in roles.values()): return False
    masks = [p for p in roles if "mask" in tokens(stem(p)) or roles[p] == "data"]
    colors = [p for p in roles if roles[p] == "color"]
    return len(masks) > len(colors) and len(colors) <= 1

_ALBEDO_LAST = {"a", "d", "c", "bc", "col", "color", "colour", "diff", "diffuse", "albedo", "basecolor", "base", "tex", "texture"}

def _score(pkg, role):
    """how good a colour texture a candidate is: 3 labelled albedo, 2 plain colour texture, 1 colour by role but the old test left
    it out (a substring such as "_ml" in T_ML_Canvas_Grey01), 0 not a colour texture"""
    if role == "albedo" or (tokens(stem(pkg)) or [""])[-1] in _ALBEDO_LAST: return 3
    if role == "color":
        return 2 if not any(k in stem(pkg).lower() for k in _OLD_EXCLUDE) else 1
    return 0

def choose_base(refs, tcs=None, ex=None):
    """-> (base, normal, why).  The old choice stands (why "") unless it is a normal / data texture or the plain-named texture
    of a mask set.  Materials the old test found no base for are not touched here (decide() looks at their parameters)."""
    tcs = tcs or {}; ex = ex or {}
    refs = [str(r).split(".")[0] for r in refs or []]
    old_base, norm = classify_textures_old(refs)
    roles = {p: texture_role(p, tcs.get(p)) for p in refs}
    if norm is None:
        norm = next((p for p in refs if roles[p] == "normal"), None)
    if old_base is None:
        return None, norm, "no colour texture"
    r = roles[old_base]
    maskset = is_mask_set(refs, roles, ex)
    if r in ("albedo", "color") and not maskset:
        return old_base, norm, ""
    why = "chosen base %s is %s" % (stem(old_base), "the plain-named texture of a mask set" if maskset else "a %s texture" % r)
    cands = [] if maskset else sorted(((-_score(p, roles[p]), i, p) for i, p in enumerate(refs) if p != old_base and roles[p] != "normal" and _score(p, roles[p]) > 0))
    if cands:
        return cands[0][2], norm, why
    return None, norm, why

# --- stock twin ---------------------------------------------------------------------------------------------------------
def _name_tokens(name):
    return [t for t in tokens(name) if t not in ("m", "mat", "material", "mi")]

def name_similar(a, b):
    A, B = set(_name_tokens(a)), set(_name_tokens(b))
    if not A or not B: return False
    inter = len(A & B)
    if inter == 0: return False
    return inter / float(min(len(A), len(B))) >= 0.99 and (inter >= 2 or len(A) == len(B) == 1)

def find_twin(name, refs, ex, stock):
    """stock: {package: {"textures": [...], "expr": {class: n}}} of stock Materials.  -> package or None.
    The same texture package set, every parameter-ish expression class of the dump no more frequent than in the stock one,
    and a name that is the stock name plus a suffix (M_Shell_Rock2 / M_Shell_Rock; M_Alcantara_Green / M_Alcantara)."""
    key = sorted(set(str(r).split(".")[0] for r in refs or []))
    if not key: return None
    cands = []
    for pkg, s in stock.items():
        if sorted(s.get("textures") or []) != key: continue
        sx = {k.replace("MaterialExpression", ""): v for k, v in (s.get("expr") or {}).items()}
        if any(sx.get(k, 0) < v for k, v in ex.items()): continue
        if not name_similar(name, stem(pkg)): continue
        cands.append(pkg)
    if not cands: return None
    # the closest name: the shortest stock name that the author name starts with, else the shortest
    low = name.lower()
    cands.sort(key=lambda p: (not low.startswith(stem(p).lower()), -len(stem(p)), p))
    return cands[0]

def stock_twins():
    """the generated table (matcolor_stock.py, installed beside this module) as find_twin wants it; {} when it is missing"""
    try:
        import matcolor_stock
    except ImportError:
        return {}
    return {p: {"textures": list(t), "expr": e} for p, (t, e) in matcolor_stock.STOCK.items()}

# --- flat colour fallback -----------------------------------------------------------------------------------------------
_PALETTE = [
    (("grass", "moss", "leaf", "leaves", "foliage", "hedge", "bush", "plant", "vine", "ivy", "lawn"), (0.06, 0.14, 0.03), 0.9),
    (("sand", "desert", "dune"), (0.40, 0.30, 0.17), 0.9),
    (("dirt", "mud", "soil", "ground", "earth", "clay"), (0.11, 0.07, 0.04), 0.9),
    (("rock", "stone", "cliff", "boulder", "cobble", "pebble", "gravel", "rubble", "slate", "granite"), (0.22, 0.17, 0.13), 0.9),
    (("wood", "plank", "bark", "log", "timber", "trunk"), (0.17, 0.09, 0.04), 0.8),
    (("brick",), (0.30, 0.12, 0.08), 0.9),
    (("concrete", "cement", "plaster", "stucco", "asphalt", "road"), (0.30, 0.29, 0.27), 0.9),
    (("metal", "steel", "iron", "chrome", "alu", "rust"), (0.30, 0.31, 0.33), 0.5),
    (("snow", "ice", "frost"), (0.75, 0.80, 0.85), 0.8),
]
NEUTRAL = ((0.22, 0.21, 0.20), 0.85)

def flat_color(name):
    n = name.lower()
    t = set(tokens(name))
    for keys, rgb, rough in _PALETTE:
        if any((k in t) or (len(k) >= 4 and k in n) for k in keys):
            return rgb, rough, True
    return NEUTRAL[0], NEUTRAL[1], False

COLOR_PARAM_NAMES = {"color", "colour", "basecolor", "tint", "albedo", "diffuse", "diffusecolor", "maincolor", "color1", "colour1", "basetint"}

def is_color_param(name):
    """an instance's vector parameter that is the surface colour (not an emissive / glow / second colour)"""
    return re.sub(r"[\s_]+", "", str(name).lower()) in COLOR_PARAM_NAMES

# --- the decision -------------------------------------------------------------------------------------------------------
def _input_expr(props, key):
    return str(((props.get(key) or {}).get("ExpressionName")) or "None")

def plain_constant(j, props, refs):
    """FR-Process WallSimpleGray / FloorSimpleGray: an opaque lit Material whose BaseColor is a plain Constant3Vector, Roughness a plain Constant, no texture,
    no emissive / opacity / world-offset source and no metallic: -> {tint, rough, hex}, else None (the material stays as it was and is reported).
    The colour is the Constant of the dump (bytes, sRGB like the UseConstant case); the expression node itself is not in the dump."""
    if refs or j.get("type") != "Material": return None
    if not _input_expr(props, "BaseColor").startswith(("MaterialExpressionConstant3Vector", "MaterialExpressionConstant4Vector")): return None
    for k in ("EmissiveColor", "Opacity", "OpacityMask", "WorldPositionOffset", "Refraction", "SubsurfaceColor", "AmbientOcclusion", "Normal"):
        if k in props and _input_expr(props, k) not in ("None", ""): return None
    if _input_expr(props, "Metallic") not in ("None", "") and float((props.get("Metallic") or {}).get("Constant") or 0.0) > 0.0: return None
    c = (props.get("BaseColor") or {}).get("Constant")
    if not isinstance(c, dict): return None
    rough = 0.85
    r = props.get("Roughness") or {}
    if str(r.get("ExpressionName") or "").startswith("MaterialExpressionConstant_") and isinstance(r.get("Constant"), (int, float)):
        rough = float(r["Constant"])
    tint = tuple(round((c.get(k, 128) / 255.0) ** 2.2, 4) for k in ("R", "G", "B"))
    return {"tint": tint, "rough": rough, "hex": c.get("Hex") or ""}

def decide(j, tcs=None, stock=None):
    """j: a recovered Material JSON (mapsrc/materials/<Name>.json).  -> dict(action, base, normal, twin, tint, rough, why)
    action: KEEP    the old choice stands (textured with a colour texture, or opaque with nothing to say)
            REBASE  another texture of the material is the colour texture
            TWIN    instance of a stock twin
            TINT    flat colour (+ the normal map when there is one), no base texture
            SANDSTONE  nothing to go on: the sandstone default as before"""
    props = (j.get("properties") or {}).get("Properties") or {}
    refs = j.get("textureRefs") or []
    ex = expr_counts(props)
    name = j.get("name") or stem(j.get("target", ""))
    old_base, old_norm = classify_textures_old(refs)
    base, norm, why = choose_base(refs, tcs, ex)
    out = dict(action="KEEP", base=base, normal=norm, twin=None, tint=None, rough=None, why=why, colors=ex.get("VectorParameter", 0))
    if base is not None and not why:
        return out
    if base is not None:                                    # a better texture of the same material
        out["action"] = "REBASE"; return out
    # no usable colour texture.  Only act when the original is coloured by something: colour parameters, or a texture that was
    # picked wrongly; a material without either keeps what it had (sandstone / its normal map)
    wrong_pick = bool(old_base)
    has_color_params = ex.get("VectorParameter", 0) > 0
    uc = (props.get("BaseColor") or {}).get("UseConstant")
    flat = plain_constant(j, props, refs)
    if flat is not None:                                    # FR-Process WallSimpleGray: a plain Constant3Vector colour, no texture, no other source
        out.update(action="TINT", tint=flat["tint"], rough=flat["rough"], why="plain constant colour %s, roughness %.2f (colour value is the dump's, expression not resolved)" % (flat["hex"], flat["rough"]))
        return out
    if not (wrong_pick or has_color_params or uc):
        out["action"] = "KEEP"; out["base"] = None; out["why"] = ""      # nothing says it is coloured: as before
        return out
    rgb, rough, named = flat_color(name)
    tw = find_twin(name, refs, ex, stock if stock is not None else stock_twins())
    if tw:       # tint/rough stay as the leg's fallback when the twin is not in the tree
        out.update(action="TWIN", twin=tw, base=None, tint=rgb, rough=rough, why=(why or "colour parameters, no colour texture") + "; stock twin " + stem(tw)); return out
    c = (props.get("BaseColor") or {}).get("Constant")
    if uc and isinstance(c, dict):
        out.update(action="TINT", tint=tuple(round((c.get(k, 128) / 255.0) ** 2.2, 4) for k in ("R", "G", "B")), rough=0.85, why=why or "BaseColor constant")
        return out
    out.update(action="TINT", tint=rgb, rough=rough, why=(why or "colour parameters, no colour texture") + ("; colour from the name" if named else "; neutral mid-tone"))
    return out
