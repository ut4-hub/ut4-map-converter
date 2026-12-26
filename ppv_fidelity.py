#!/usr/bin/env python3
"""ppv_fidelity.py - every PostProcessVolume of the source arrives in the built level: brush, priority, blend radius/weight,
enabled, and every setting whose override flag is set, under its 5.9 name.  Pure Python (the editor legs lights_fix.py and
ppv_check.py call it); runs offline on a dump (`<Map>-actors.json`, a list of exports) or a mapsrc map.json.

Why (FR-Serenity_UT4, 2026-12-25): the old lights_fix.py step took the FIRST unbound volume, deleted every other one and spawned one
unbound "PPV_Restored" with about a dozen settings.  Bounded volumes were lost with all their settings, and of the unbound one
IndirectLightingIntensity/Color, SceneColorTint, ColorContrast/Gamma/Saturation/Gain/Offset, AutoExposureMethod ... never arrived.

4.15 facts this module depends on (engine source, read only; numbers only here):
  * a setting counts only when its bOverride_<Name> flag is set.  The dump lists non-default properties, so an overridden setting
    without a value means the 4.15 class default (DEFAULT_415 below, from the FPostProcessSettings constructor).
  * AutoExposureMin/MaxBrightness are in luminance units, as in the 5.9 project (r.DefaultFeature.AutoExposure.ExtendDefaultLuminanceRange
    is 0 there), so values are copied unchanged.  The 4.15 default AutoExposureBias is 1.0 (5.9: r.DefaultFeature.AutoExposure.Bias 1.0).
"""
import json, math, re, sys

# --- 4.15 defaults of overridable settings (FPostProcessSettings constructor), for "override flag set, value not serialized" -------------
DEFAULT_415 = {
    "WhiteTemp": 6500.0, "WhiteTint": 0.0,
    "ColorSaturation": (1, 1, 1, 1), "ColorContrast": (1, 1, 1, 1), "ColorGamma": (1, 1, 1, 1), "ColorGain": (1, 1, 1, 1), "ColorOffset": (0, 0, 0, 0),
    "ColorSaturationShadows": (1, 1, 1, 1), "ColorContrastShadows": (1, 1, 1, 1), "ColorGammaShadows": (1, 1, 1, 1), "ColorGainShadows": (1, 1, 1, 1), "ColorOffsetShadows": (0, 0, 0, 0),
    "ColorSaturationMidtones": (1, 1, 1, 1), "ColorContrastMidtones": (1, 1, 1, 1), "ColorGammaMidtones": (1, 1, 1, 1), "ColorGainMidtones": (1, 1, 1, 1), "ColorOffsetMidtones": (0, 0, 0, 0),
    "ColorSaturationHighlights": (1, 1, 1, 1), "ColorContrastHighlights": (1, 1, 1, 1), "ColorGammaHighlights": (1, 1, 1, 1), "ColorGainHighlights": (1, 1, 1, 1), "ColorOffsetHighlights": (0, 0, 0, 0),
    "ColorCorrectionShadowsMax": 0.09, "ColorCorrectionHighlightsMin": 0.5,
    "FilmSlope": 0.88, "FilmToe": 0.55, "FilmShoulder": 0.26, "FilmBlackClip": 0.0, "FilmWhiteClip": 0.04,
    "SceneColorTint": (1, 1, 1, 1), "SceneFringeIntensity": 0.0,
    "BloomIntensity": 0.675, "BloomThreshold": -1.0, "BloomSizeScale": 4.0,
    "Bloom1Tint": (0.3034, 0.37, 0.366823, 1), "Bloom1Size": 0.3, "Bloom2Tint": (0.116966, 0.15, 0.148567, 1), "Bloom2Size": 1.0,
    "Bloom3Tint": (0.104394, 0.13, 0.119775, 1), "Bloom3Size": 2.0, "Bloom4Tint": (0.051, 0.073243, 0.075, 1), "Bloom4Size": 10.0,
    "Bloom5Tint": (0.075, 0.062625, 0.062625, 1), "Bloom5Size": 30.0, "Bloom6Tint": (0.075, 0.064338, 0.07335, 1), "Bloom6Size": 64.0,
    "BloomDirtMaskIntensity": 10.0, "BloomDirtMaskTint": (0.5, 0.5, 0.5, 1),
    "AmbientCubemapIntensity": 1.0, "AmbientCubemapTint": (1, 1, 1, 1),
    "AutoExposureMethod": "AEM_Histogram", "AutoExposureLowPercent": 80.0, "AutoExposureHighPercent": 98.3,
    "AutoExposureMinBrightness": 1.0, "AutoExposureMaxBrightness": 1.0, "AutoExposureBias": 1.0, "AutoExposureSpeedUp": 3.0, "AutoExposureSpeedDown": 1.0,
    "HistogramLogMin": -8.0, "HistogramLogMax": 4.0,
    "LensFlareIntensity": 0.0, "LensFlareTint": (1, 1, 1, 1), "LensFlareBokehSize": 3.0, "LensFlareThreshold": 8.0,
    "VignetteIntensity": 0.4, "GrainIntensity": 0.0, "GrainJitter": 0.0,
    "AmbientOcclusionIntensity": 0.5, "AmbientOcclusionStaticFraction": 1.0, "AmbientOcclusionRadius": 200.0, "AmbientOcclusionFadeDistance": 8000.0,
    "AmbientOcclusionFadeRadius": 5000.0, "AmbientOcclusionPower": 2.0, "AmbientOcclusionBias": 3.0, "AmbientOcclusionQuality": 50.0,
    "AmbientOcclusionMipBlend": 0.6, "AmbientOcclusionMipScale": 1.7, "AmbientOcclusionMipThreshold": 0.01, "AmbientOcclusionRadiusInWS": False,
    "IndirectLightingColor": (1, 1, 1, 1), "IndirectLightingIntensity": 1.0, "ColorGradingIntensity": 1.0,
    "DepthOfFieldFocalDistance": 1000.0, "DepthOfFieldFstop": 4.0, "DepthOfFieldSensorWidth": 24.576, "DepthOfFieldDepthBlurAmount": 1.0,
    "DepthOfFieldDepthBlurRadius": 0.0, "DepthOfFieldFocalRegion": 0.0, "DepthOfFieldNearTransitionRegion": 300.0, "DepthOfFieldFarTransitionRegion": 500.0,
    "DepthOfFieldScale": 0.0, "DepthOfFieldNearBlurSize": 15.0, "DepthOfFieldFarBlurSize": 15.0, "DepthOfFieldOcclusion": 0.4,
    "DepthOfFieldSkyFocusDistance": 0.0, "DepthOfFieldVignetteSize": 200.0,
    "MotionBlurAmount": 0.0, "MotionBlurMax": 5.0, "MotionBlurPerObjectSize": 0.5,
    "ScreenSpaceReflectionIntensity": 100.0, "ScreenSpaceReflectionQuality": 100.0, "ScreenSpaceReflectionMaxRoughness": 0.6,
}

# --- settings of 4.15 that have no property in the 5.9 FPostProcessSettings (diff of the two Scene.h files, read only) -------------------
NO_COUNTERPART = frozenset("""DepthOfFieldBokehShape DepthOfFieldColorThreshold DepthOfFieldMaxBokehSize DepthOfFieldMethod DepthOfFieldSizeThreshold
FilmChannelMixerBlue FilmChannelMixerGreen FilmChannelMixerRed FilmContrast FilmDynamicRange FilmHealAmount FilmSaturation FilmShadowTint
FilmShadowTintAmount FilmShadowTintBlend FilmToeAmount FilmWhitePoint GrainJitter
LPVDiffuseOcclusionExponent LPVDiffuseOcclusionIntensity LPVDirectionalOcclusionIntensity LPVDirectionalOcclusionRadius LPVEmissiveInjectionIntensity
LPVGeometryVolumeBias LPVIntensity LPVSecondaryBounceIntensity LPVSecondaryOcclusionIntensity LPVSize LPVSpecularOcclusionExponent
LPVSpecularOcclusionIntensity LPVVplInjectionBias ScreenPercentage""".split())
# renamed in 5.9 (the engine's own migration target); semantics as close as the engine itself makes them
RENAMED = {"GrainIntensity": "FilmGrainIntensity"}
# volume properties of the actor (not Settings)
ACTOR_PROPS = {"Priority": 0.0, "BlendRadius": 100.0, "BlendWeight": 1.0, "bEnabled": True, "bUnbound": False}

def snake(name):
    """C++ property -> UE python name: AutoExposureMinBrightness -> auto_exposure_min_brightness; bUnbound -> unbound; Bloom1Tint -> bloom1_tint;
    ColorGradingLUT -> color_grading_lut."""
    n = name[1:] if re.match(r"^b[A-Z]", name) else name
    n = re.sub(r"([A-Z]+)([A-Z][a-z])", r"\1_\2", n)
    n = re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", n)
    return n.lower()

def target_name(src_name):
    """4.15 setting name -> 5.9 setting name, or None when 5.9 has no such setting"""
    if src_name in RENAMED: return RENAMED[src_name]
    if src_name in NO_COUNTERPART: return None
    return src_name

# --- dump access -------------------------------------------------------------------------------------------------------------------------
class Dump:
    def __init__(self, exports):
        self.ex = exports
        self.by_name = {}
        for e in exports: self.by_name.setdefault(e.get("Name"), []).append(e)
    def ref(self, r, want_type=None):
        if not isinstance(r, dict): return None
        name = (r.get("ObjectName") or "").split(".")[-1].rstrip("'").split("'")[-1]
        path = r.get("ObjectPath") or ""
        if "." in path:
            try: i = int(path.rsplit(".", 1)[1])
            except ValueError: i = -1
            if 0 <= i < len(self.ex) and (want_type is None or self.ex[i].get("Type") == want_type): return self.ex[i]
        c = [x for x in (self.by_name.get(name) or []) if want_type is None or x.get("Type") == want_type]
        return c[0] if len(c) == 1 else None

def rot_vec(p, y, r, v):
    """FRotator(pitch, yaw, roll) in degrees applied to a vector (UE FRotationMatrix: v' = v.x*X + v.y*Y + v.z*Z)"""
    if not (p or y or r): return tuple(v)
    sp, cp = math.sin(math.radians(p)), math.cos(math.radians(p)); sy, cy = math.sin(math.radians(y)), math.cos(math.radians(y))
    sr, cr = math.sin(math.radians(r)), math.cos(math.radians(r))
    X = (cp * cy, cp * sy, sp); Y = (sr * sp * cy - cr * sy, sr * sp * sy + cr * cy, -sr * cp); Z = (-(cr * sp * cy + sr * sy), cy * sr - cr * sp * sy, cr * cp)
    return tuple(v[0] * X[i] + v[1] * Y[i] + v[2] * Z[i] for i in range(3))

def brush_box(d, e):
    """the brush of a volume export as an oriented box: {center, half, rot:(pitch,yaw,roll)}, or None.  From the baked BodySetup ConvexElems
    (authoritative), scaled by the brush component's RelativeScale3D, in the component's own frame; centre carried to the world by its
    RelativeLocation/Rotation.  An exact box for a box brush, the enclosing box of the hull otherwise."""
    P = e.get("Properties") or {}
    bc = d.ref(P.get("BrushComponent")); bcp = (bc.get("Properties") if bc else None) or {}
    L = bcp.get("RelativeLocation") or {}; S = bcp.get("RelativeScale3D") or {}; R = bcp.get("RelativeRotation") or {}
    sx, sy, sz = S.get("X", 1.0), S.get("Y", 1.0), S.get("Z", 1.0)
    bs = d.ref(bcp.get("BrushBodySetup"), "BodySetup")
    ag = ((bs.get("Properties") if bs else None) or {}).get("AggGeom") or {}
    pts = []
    for ce in ag.get("ConvexElems") or []:
        for v in ce.get("VertexData") or []:
            q = (float(v.get("X", 0)) * sx, float(v.get("Y", 0)) * sy, float(v.get("Z", 0)) * sz)
            if all(math.isfinite(c) for c in q): pts.append(q)
    if len(pts) < 4: return None
    lo = [min(p[i] for p in pts) for i in range(3)]; hi = [max(p[i] for p in pts) for i in range(3)]
    rot = (R.get("Pitch", 0.0), R.get("Yaw", 0.0), R.get("Roll", 0.0))
    lc = rot_vec(*rot, [(lo[i] + hi[i]) / 2 for i in range(3)])
    return {"center": tuple(round(L.get(a, 0.0) + lc[i], 3) for i, a in enumerate("XYZ")),
            "half": tuple(round(max(0.5, (hi[i] - lo[i]) / 2), 3) for i in range(3)), "rot": rot}

def _val(v):
    """a dump value -> plain data: colours/vectors as tuples, refs as ('ref', path), enums as the short name"""
    if isinstance(v, dict):
        if "ObjectName" in v or "ObjectPath" in v: return ("ref", re.sub(r"\.\d+$", "", str(v.get("ObjectPath") or "")), v.get("ObjectName"))
        if "R" in v and "G" in v: return (v["R"], v["G"], v["B"], v.get("A", 1.0))
        if "X" in v and "W" in v: return (v["X"], v["Y"], v["Z"], v["W"])
        return v
    if isinstance(v, str): return v.split("::")[-1]
    return v

def volume_settings(settings):
    """-> (over, unresolved): over = {4.15 name: value} for every set override flag; unresolved = overridden settings whose value is neither in the dump
    nor in DEFAULT_415 (they keep the 5.9 default)"""
    over, unresolved = {}, []
    for k, flag in (settings or {}).items():
        if not (k.startswith("bOverride_") and flag is True): continue
        n = k[len("bOverride_"):]
        if n in settings: over[n] = _val(settings[n])
        elif n in DEFAULT_415: over[n] = DEFAULT_415[n]
        else: unresolved.append(n)
    return over, unresolved

def complete_settings(settings):
    """the dump's Settings struct with the 4.15 class default written for every setting that is overridden (bOverride_X true) but not stored.
    The T3D import builds the struct from the listed fields only, so an overridden-without-value setting came out as the 5.9 default (FR-Rooftops:
    AutoExposureMaxBrightness 8.0 instead of 1.0, five times darker than the author's).  Floats, bools and colours; enums are left (the 5.9 default
    equals 4.15's) and settings without a 5.9 counterpart are never written."""
    out = dict(settings or {})
    for k, flag in list(out.items()):
        if not (k.startswith("bOverride_") and flag is True): continue
        n = k[len("bOverride_"):]
        if n in out or n not in DEFAULT_415 or target_name(n) is None: continue
        v = DEFAULT_415[n]
        if isinstance(v, str): continue
        if isinstance(v, tuple):
            keys = ("R", "G", "B", "A") if (n.endswith("Tint") or n.endswith("Color")) else ("X", "Y", "Z", "W")
            v = dict(zip(keys, v))
        out[target_name(n)] = v
    return out

def source_volumes(exports):
    """every PostProcessVolume of a dump (list of exports): [{name, unbound, priority, blend_radius, blend_weight, enabled, box, over, unresolved}]"""
    d = Dump(exports); out = []
    for e in exports:
        if e.get("Type") != "PostProcessVolume": continue
        P = e.get("Properties") or {}
        over, unres = volume_settings(P.get("Settings"))
        out.append({"name": e.get("Name"), "unbound": bool(P.get("bUnbound", False)), "priority": float(P.get("Priority", 0.0)),
                    "blend_radius": float(P.get("BlendRadius", 100.0)), "blend_weight": float(P.get("BlendWeight", 1.0)),
                    "enabled": bool(P.get("bEnabled", True)), "box": brush_box(d, e), "over": over, "unresolved": unres})
    return out

def from_mapsrc(actors):
    """the same list from a mapsrc map.json ('actors' + 'level_objects'; nested props/sub).  Used by the sweep."""
    out = []
    for a in actors:
        if not str(a.get("class", "")).endswith("PostProcessVolume"): continue
        p = a.get("props") or {}
        over, unres = volume_settings(p.get("Settings"))
        out.append({"name": a.get("name"), "unbound": bool(p.get("bUnbound", False)), "priority": float(p.get("Priority", 0.0)),
                    "blend_radius": float(p.get("BlendRadius", 100.0)), "blend_weight": float(p.get("BlendWeight", 1.0)),
                    "enabled": bool(p.get("bEnabled", True)), "box": None, "over": over, "unresolved": unres})
    return out

def plan(vol):
    """what to write for one source volume: (assign, no_counterpart, unresolved).  assign = [(5.9 python name, override python name, value)]"""
    assign, none = [], []
    for n, v in sorted(vol["over"].items()):
        t = target_name(n)
        if t is None: none.append(n); continue
        assign.append((snake(t), "override_" + snake(t), v))
    return assign, none, list(vol["unresolved"])

# --- comparison source <-> built level ----------------------------------------------------------------------------------------------------
def aabb(box):
    """world-axis-aligned (center, half) of an oriented box {center, half, rot}"""
    if box.get("aabb"): return tuple(box["center"]), tuple(box["half"])
    ax = [rot_vec(*box["rot"], v) for v in ((1, 0, 0), (0, 1, 0), (0, 0, 1))]
    return tuple(box["center"]), tuple(sum(abs(ax[j][i]) * box["half"][j] for j in range(3)) for i in range(3))

def _num_eq(a, b):
    if isinstance(a, str) and isinstance(b, str): return a.upper() == b.upper()
    if isinstance(a, bool) or isinstance(b, bool): return bool(a) == bool(b)
    if isinstance(a, (int, float)) and isinstance(b, (int, float)): return abs(float(a) - float(b)) <= 1e-3 * max(1.0, abs(float(a)))
    if isinstance(a, (tuple, list)) and isinstance(b, (tuple, list)) and len(a) == len(b): return all(_num_eq(x, y) for x, y in zip(a, b))
    return a == b

def compare(src, built, tol=1.0):
    """src: source_volumes(); built: the same shape read back from the saved level (name, unbound, priority, blend_radius, blend_weight, enabled,
    box, over = {5.9-name-in-4.15-spelling: value} for every override flag that is set).  -> (status, line, details)
    FAIL: a different count; a source volume without a built partner (matched by box centre/half-extent for bounded, by priority + settings for
    unbound); a bound that is off by more than `tol` uu; priority/blend/enabled that differ; an overridden setting (with a 5.9 counterpart) that is
    missing or different."""
    det = []
    if len(src) != len(built): det.append("count source=%d built=%d" % (len(src), len(built)))
    left = list(built)
    for s in src:
        def score(b):
            if s["unbound"] != b["unbound"]: return 1e9
            if s["unbound"] or not s["box"] or not b.get("box"): return abs(s["priority"] - b["priority"])
            (sc, sh), (bc, bh) = aabb(s["box"]), aabb(b["box"])
            return sum(abs(x - y) for x, y in zip(sc, bc)) + sum(abs(x - y) for x, y in zip(sh, bh))
        if not left: det.append("%s: no built volume" % s["name"]); continue
        b = min(left, key=score)
        if score(b) >= 1e9: det.append("%s: no built %s volume" % (s["name"], "unbound" if s["unbound"] else "bounded")); continue
        left.remove(b)
        if not s["unbound"] and s["box"] and b.get("box"):
            (sc, sh), (bc, bh) = aabb(s["box"]), aabb(b["box"])
            dc = max(abs(x - y) for x, y in zip(sc, bc)); dh = max(abs(x - y) for x, y in zip(sh, bh))
            if dc > tol or dh > tol: det.append("%s: bounds off centre %.1f half %.1f uu" % (s["name"], dc, dh))
        elif not s["unbound"] and s["box"] and not b.get("box"): det.append("%s: built volume has no readable bounds" % s["name"])
        for k in ("priority", "blend_radius", "blend_weight"):
            if not _num_eq(s[k], b[k]): det.append("%s: %s source=%s built=%s" % (s["name"], k, s[k], b[k]))
        if s["enabled"] != b["enabled"]: det.append("%s: enabled source=%s built=%s" % (s["name"], s["enabled"], b["enabled"]))
        for n, v in sorted(s["over"].items()):
            t = target_name(n)
            if t is None: continue
            if t not in b["over"]: det.append("%s: %s not overridden in the level" % (s["name"], t)); continue
            if not _num_eq(v, b["over"][t]) and not (isinstance(v, tuple) and v and v[0] == "ref"):
                det.append("%s: %s source=%s built=%s" % (s["name"], t, v, b["over"][t]))
    n_none = sorted({n for s in src for n in s["over"] if target_name(n) is None})
    n_unres = sorted({n for s in src for n in s["unresolved"]})
    line = "PPV-CHECK %s volumes=%d built=%d settings=%d problems=%d no_5.9_counterpart=%s unresolved_defaults=%s" % (
        "FAIL" if det else "OK", len(src), len(built), sum(len(s["over"]) for s in src), len(det), ",".join(n_none) or "none", ",".join(n_unres) or "none")
    if det: line += " first: " + " | ".join(det[:4])
    return ("FAIL" if det else "OK"), line, det

if __name__ == "__main__":
    for f in sys.argv[1:]:
        data = json.load(open(f))
        vs = source_volumes(data) if isinstance(data, list) else from_mapsrc(data.get("actors", []) + data.get("level_objects", []))
        for v in vs:
            a, none, un = plan(v)
            print(v["name"], "unbound" if v["unbound"] else "bounded", "prio", v["priority"], "box", v["box"], "settings", len(a), "no_counterpart", none, "unresolved", un)
