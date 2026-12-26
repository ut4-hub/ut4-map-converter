"""Lighting leg v3 for the UT4 map-reconstruction batch (UE5.8 UT editor, headless).

Why v1 regressed: cooked 4.15 paks only serialize NON-DEFAULT light properties, so
reconstructed PointLights came up with modern UE5.8 defaults (a few candela,
inverse-square, small radius) = near-zero illumination; and a captured-scene
SkyLight in a map with no sky renders BLACK ambient; auto-exposure then crushes
the rest.

Why v2 still looked OFF vs the originals (fidelity audit 2026-08-09, 77-map dump
census): v2 applied only Intensity+AttenuationRadius and DISCARDED every other
serialized light property -- LightColor (5,583 point-light comps across the dump
set carry an authored color: Morbias' teal/blue/red palette rendered WHITE),
bUseInverseSquaredFalloff (forced OFF for all lights, wrong falloff curve for
every light that kept the 4.15 inverse-square default), MinRoughness (=1.0 kills
specular hotspots by design), SourceRadius/SourceLength, Temperature,
bVisible/bAffectsWorld (originally DISABLED lights re-lit at 5000), and
IndirectLightingIntensity.  It also replaced the map's authored SkyLight cubemap
+ intensity (e.g. Morbias: T_Vista_01 @ 3.0) with a generic engine daylight
cubemap @ 0.5 -> wrong ambient color and level.

v3 = faithful dump-driven reconstruction (all deterministic, no bake/GPU):
  1. every point light -> MOVABLE, UNITLESS intensity, cast_shadows OFF (a
     mass of shadowing movable lights would crush perf), and EVERY serialized
     non-default property applied from the dump: intensity, attenuation radius,
     LIGHT COLOR, inverse-square flag (dump else 4.15 default ON), falloff
     exponent, source radius/length, temperature, specular scale (from 4.15
     MinRoughness), indirect intensity, disabled flags.  Unserialized props =
     4.15 class defaults.  MAPPORT_LIGHT_CLASSIC=1 restores the v2 forced
     exponent-falloff behavior as an escape hatch.
  2. SkyLight -> MOVABLE, SLS_SPECIFIED_CUBEMAP with the map's OWN dumped
     cubemap + intensity + color when present (falls back to the engine
     DaylightAmbientCubemap @ 0.5).
  3. PostProcessVolume restored from the dump (exposure range, film toe, bloom,
     ambient cubemap, SSR, fringe/flare/grain).
  4. one dim MOVABLE shadowless DirectionalLight as a base key light.

env: MAPPORT_OUTPKG=/Game/RecoveredMaps/<Map>  MAPPORT_JSON=<actors dump json, optional>
     MAPPORT_STATUS=<status file>
"""
import unreal, os, json, re
import sys as _sys, os as _os
_f = globals().get('__file__') or ''
for _p in (_os.environ.get('MAPPORT_SCRIPTS') or _os.environ.get('MAPPORT_WORK', ''), _os.path.dirname(_os.path.abspath(_f)) if _f else '', _os.path.dirname(_os.path.dirname(_os.path.abspath(_f))) if _f else ''):
    if _p and _p not in _sys.path: _sys.path.insert(0, _p)
import ue_compat as ue
import class_rot_default

PKG = os.environ.get("MAPPORT_OUTPKG", "/Game/RecoveredMaps/FR-Morbias")
JSON_IN = os.environ.get("MAPPORT_JSON", "")
SF = os.environ.get("MAPPORT_STATUS", (__import__("os").environ.get("MAPPORT_WORK") or "/path/to/work-mapport") + "/lights_fix_status.txt")
open(SF, "w").close()
def m(s):
    with open(SF, "a") as f:
        f.write(str(s) + "\n"); f.flush()
    unreal.log("LIGHTFIX: " + str(s))

# UE4.15 PointLightComponent class defaults (cooked paks omit defaults)
DEF_INTENSITY = float(os.environ.get("MAPPORT_LIGHT_INTENSITY", "5000"))
DEF_ATTEN = float(os.environ.get("MAPPORT_LIGHT_ATTEN", "1000"))   # 4.15 class default
FALLOFF_EXP = float(os.environ.get("MAPPORT_LIGHT_FALLOFF", "8"))  # 4.15 class default

# Targeted center-room over-brightness damp (opt-in per map): cooked paks strip
# default light intensities so every default-restored light gets DEF_INTENSITY
# (5000 unitless); several stacked near a map's center room read as blown out.
# MAPPORT_CENTER_DAMP="cx,cy,radius,intensity" -> any DEFAULT-restored point light
# whose actor is within horizontal `radius` of (cx,cy) gets `intensity` instead
# of DEF_INTENSITY.  Lights that carry an explicit dump intensity are untouched.
CENTER_DAMP = None
_cd = os.environ.get("MAPPORT_CENTER_DAMP", "").strip()
if _cd:
    try:
        cx, cy, cr, ci = (float(x) for x in _cd.split(","))
        CENTER_DAMP = (cx, cy, cr, ci)
    except Exception:
        CENTER_DAMP = None

# optional per-light overrides + spotlights + skylight + PPV settings from the CUE4Parse dump
dump_props = {}     # actor name -> FULL point-light component props (serialized = non-default)
dump_spots = {}     # actor name -> spotlight component props
dump_sky = None     # first SkyLightComponent Properties block (authored cubemap/intensity)
dump_ppv = None     # first unbound PostProcessVolume Properties block
if JSON_IN and os.path.exists(JSON_IN):
    exports = json.load(open(JSON_IN, encoding="utf-8"))
    # actors of a Blueprint class (map-local or stock) own their light components: the component's RelativeLocation is
    # relative to the actor's root and (for a class template) mostly not even in the instance, so a stand-alone SpotLight
    # actor spawned from it sat near the world origin (FR-Poundhouse01: 12 WindyLightBP lamps at (633, 0, -121)).
    # restore_bp_actors.py adds those lights at the source world transform; only actors of a native light class count here.
    import bp_templates as _bt
    _actor_class = _bt.level_actor_classes(exports)
    def _native_light_actor(key):
        return not _bt.blueprint_owned(_actor_class, key)
    bp_owned = 0
    for c in exports:
        t = c.get("Type", "")
        outer = c.get("Outer")
        oname = outer.get("ObjectName", "") if isinstance(outer, dict) else str(outer or "")
        mm = re.search(r"PersistentLevel\.([^.']+)", oname)
        key = mm.group(1) if mm else oname
        p = c.get("Properties", {}) or {}
        if t.startswith("PointLightComponent"):
            dump_props[key] = p
        elif t.startswith("SpotLightComponent"):
            if not _native_light_actor(key):
                bp_owned += 1
                continue
            dump_spots[key] = p
        elif t.startswith("SkyLightComponent"):
            if dump_sky is None:
                dump_sky = p
        elif t == "PostProcessVolume" and (c.get("Properties") or {}).get("bUnbound"):
            if dump_ppv is None:
                dump_ppv = c["Properties"]
    m("dump light-prop entries=%d spotlights=%d skylight=%s ppv=%s"
      % (len(dump_props), len(dump_spots), dump_sky is not None, dump_ppv is not None))
    m("spot lights owned by Blueprint actors (left to restore_bp_actors): %d" % bp_owned)

# v2 escape hatch: force the old exponent-falloff-for-everything behavior
CLASSIC = os.environ.get("MAPPORT_LIGHT_CLASSIC", "") == "1"

def apply_light_fidelity(c, p):
    """Apply the serialized (non-default) 4.15 light props from dump block `p` to
    live component `c`; anything unserialized keeps the 4.15 class default set
    by the caller.  Shared by point + spot lights."""
    lc = p.get("LightColor")
    if lc:
        sset(c, "light_color", unreal.Color(r=int(lc.get("R", 255)), g=int(lc.get("G", 255)),
                                            b=int(lc.get("B", 255)), a=int(lc.get("A", 255))))
    if p.get("SourceRadius") is not None:
        sset(c, "source_radius", float(p["SourceRadius"]))
    if p.get("SourceLength") is not None:
        sset(c, "source_length", float(p["SourceLength"]))
    if p.get("bUseTemperature"):
        sset(c, "use_temperature", True)
        sset(c, "temperature", float(p.get("Temperature", 6500.0)))
    if p.get("IndirectLightingIntensity") is not None:
        sset(c, "indirect_lighting_intensity", float(p["IndirectLightingIntensity"]))
    # 4.15 MinRoughness clamped the specular highlight (1.0 = no hotspot); the
    # UE5 equivalent knob is SpecularScale (1 = full, 0 = none).
    if p.get("MinRoughness") is not None:
        sset(c, "specular_scale", max(0.0, min(1.0, 1.0 - float(p["MinRoughness"]))))
    # authored-disabled lights must STAY dark (v2 re-lit them at 5000)
    if p.get("bVisible") is False or p.get("bAffectsWorld") is False or p.get("bHiddenInGame"):
        sset(c, "affects_world", False)

MOV = unreal.ComponentMobility.MOVABLE
world = ue.load_map(PKG)
eas = ue.actors()
actors = eas.get_all_level_actors()
m("loaded %s actors=%d" % (PKG, len(actors)))

def sset(obj, prop, val):
    try:
        obj.set_editor_property(prop, val)
        return True
    except Exception as ex:
        m("  set %s failed on %s: %r" % (prop, obj.get_name(), ex))
        return False

def sset_radius(c, p):
    # An authored radius of 0 is a light the mapper switched off (it lights nothing in 4.15).  `or DEF_ATTEN` lit it with
    # the default radius, and radius 0 itself is NaN power in Lightmass (see rebake_prep.py): disable it instead.
    r = p.get("AttenuationRadius")
    r = DEF_ATTEN if r is None else float(r)
    if r > 0.0:
        sset(c, "attenuation_radius", r)
    else:
        sset(c, "affects_world", False)
        m("  light with authored radius %s disabled: %s" % (r, c.get_path_name().rsplit(":", 1)[-1]))

fixed = 0
for a in actors:
    if a.get_class().get_name().endswith("_C"):
        continue   # blueprint instances (pickups/jumppads/...) keep their class-designed lighting
    comps = a.get_components_by_class(unreal.PointLightComponent)
    if not comps:
        continue
    label = a.get_actor_label()
    src = dump_props.get(label) or dump_props.get(a.get_name()) or {}
    intensity = float(src.get("Intensity") or DEF_INTENSITY)
    # center-room damp: only default-restored lights (no explicit dump intensity)
    if CENTER_DAMP is not None and not src.get("Intensity"):
        cx, cy, cr, ci = CENTER_DAMP
        loc = a.get_actor_location()
        if ((loc.x - cx) ** 2 + (loc.y - cy) ** 2) ** 0.5 <= cr:
            m("center-damp %s (%.0f,%.0f,%.0f) %.0f -> %.0f"
              % (label, loc.x, loc.y, loc.z, intensity, ci))
            intensity = ci
    for c in comps:
        sset(c, "mobility", MOV)
        sset(c, "cast_shadows", False)
        try:
            c.set_editor_property("intensity_units", unreal.LightUnits.UNITLESS)
        except Exception:
            pass
        # falloff: honor the dumped flag; unserialized = 4.15 class default
        # (inverse-square ON).  UNITLESS units keep the legacy 4.15 intensity
        # scale under inverse-square.  MAPPORT_LIGHT_CLASSIC=1 = old v2 forcing.
        if CLASSIC:
            invsq = False
        elif "bUseInverseSquaredFalloff" in src:
            invsq = bool(src["bUseInverseSquaredFalloff"])
        else:
            invsq = True
        sset(c, "use_inverse_squared_falloff", invsq)
        sset(c, "light_falloff_exponent", float(src.get("LightFalloffExponent") or FALLOFF_EXP))
        sset(c, "intensity", intensity)
        sset_radius(c, src)
        apply_light_fidelity(c, src)
    fixed += 1
m("point lights fixed=%d" % fixed)

# --- SpotLights: the 4.15 import only handled PointLights; restore them from the dump ---
existing_labels = {a.get_actor_label() for a in actors}
spot_count = 0
for name, p in sorted(dump_spots.items()):
    label = "RESTORED_" + name
    if label in existing_labels:
        m("spot %s already present" % label)
        continue
    loc = p.get("RelativeLocation") or {}
    _rp, _ry, _rr = class_rot_default.expected("SpotLight", p.get("RelativeRotation"))      # not in the dump = the class default (-90), not 0
    s = eas.spawn_actor_from_class(
        unreal.SpotLight,
        unreal.Vector(float(loc.get("X", 0)), float(loc.get("Y", 0)), float(loc.get("Z", 0))),
        unreal.Rotator(roll=_rr, pitch=_rp, yaw=_ry))
    s.set_actor_label(label)
    c = s.get_editor_property("spot_light_component")
    sset(c, "mobility", MOV)
    sset(c, "cast_shadows", False)
    try:
        c.set_editor_property("intensity_units", unreal.LightUnits.UNITLESS)
    except Exception:
        pass
    sset(c, "use_inverse_squared_falloff",
         False if CLASSIC else bool(p.get("bUseInverseSquaredFalloff", True)))
    sset(c, "light_falloff_exponent", float(p.get("LightFalloffExponent", 8.0)))
    sset(c, "intensity", float(p.get("Intensity", DEF_INTENSITY)))
    sset_radius(c, p)
    sset(c, "inner_cone_angle", float(p.get("InnerConeAngle", 0.0)))
    sset(c, "outer_cone_angle", float(p.get("OuterConeAngle", 44.0)))
    apply_light_fidelity(c, p)
    spot_count += 1
m("spotlights restored=%d" % spot_count)

# --- center-room over-bright damp on BP-instance ('_C') lights ---
# The main point-light loop skips _C blueprint instances (their lighting is
# class-designed).  But a map's central room can still read as blown out because
# several class-designed deco/powerup lights (e.g. PowerupBase glow, TeamDeco
# chevrons) stack near the center at high intensity.  When MAPPORT_CENTER_DAMP is
# set, clamp any Point/Spot light component within the center radius whose current
# intensity EXCEEDS the damp value down to the damp value.  Dim lights are left
# untouched, so this never darkens the room globally.
if CENTER_DAMP is not None:
    cx, cy, cr, ci = CENTER_DAMP
    damped = 0
    for a in eas.get_all_level_actors():
        loc = a.get_actor_location()
        if ((loc.x - cx) ** 2 + (loc.y - cy) ** 2) ** 0.5 > cr:
            continue
        for ctype in (unreal.PointLightComponent, unreal.SpotLightComponent):
            for c in a.get_components_by_class(ctype):
                try:
                    cur = float(c.get_editor_property("intensity"))
                except Exception:
                    continue
                if cur > ci:
                    if sset(c, "intensity", ci):
                        damped += 1
                        m("center-damp %s (%.0f,%.0f,%.0f) I %.0f -> %.0f"
                          % (a.get_actor_label(), loc.x, loc.y, loc.z, cur, ci))
    m("center-damp components=%d" % damped)

# --- SkyLight: deterministic cubemap ambient, AUTHORED cubemap when dumped ---
# The original maps' ambient is dominated by their SkyLight (the baked-GI bounce
# is gone with the lightmaps).  Most dumps carry the authored cubemap reference
# (e.g. Morbias: T_Vista_01 @ Intensity 3.0, an asset in the shipped base
# content) -- restoring it fixes both the ambient COLOR and LEVEL vs the
# generic engine daylight cubemap @ 0.5 that v2 substituted.
sky = [a for a in actors if a.get_class().get_name() == "SkyLight"]
if not sky:
    s = eas.spawn_actor_from_class(unreal.SkyLight, unreal.Vector(0, 0, 2000), unreal.Rotator(0, 0, 0))
    s.set_actor_label("DynamicSkyLight")
    sky = [s]
cube = None
cube_src = "none"
sky_p = dump_sky or {}
ref = (sky_p.get("Cubemap") or {}).get("ObjectPath", "") if isinstance(sky_p.get("Cubemap"), dict) else ""
if ref:
    path = re.sub(r"\.\d+$", "", ref)
    if not path.startswith("/"):
        # dump paths like UnrealTournament/Content/... -> /Game/...
        path = re.sub(r"^UnrealTournament/Content", "/Game", path)
    cube = unreal.load_asset(path)
    cube_src = "dump:%s" % path
    if cube is None:
        m("authored skylight cubemap NOT resolvable: %s (falling back)" % path)
if cube is None:
    cube = unreal.load_asset("/Engine/MapTemplates/Sky/DaylightAmbientCubemap")
    cube_src = "engine-daylight"
# intensity: env override > authored dump value (safety-clamped) > 0.5 fallback
SKY_INT_MAX = float(os.environ.get("MAPPORT_SKY_INTENSITY_MAX", "4.0"))
if os.environ.get("MAPPORT_SKY_INTENSITY"):
    sky_int = float(os.environ["MAPPORT_SKY_INTENSITY"])
elif sky_p.get("Intensity") is not None:
    sky_int = min(float(sky_p["Intensity"]), SKY_INT_MAX)
else:
    sky_int = 0.5
m("cubemap loaded=%s (%s) intensity=%.2f" % (cube is not None, cube_src, sky_int))
for s in sky:
    sc = s.get_editor_property("light_component")
    sset(sc, "mobility", MOV)
    if cube:
        sset(sc, "source_type", unreal.SkyLightSourceType.SLS_SPECIFIED_CUBEMAP)
        sset(sc, "cubemap", cube)
    sset(sc, "intensity", sky_int)
    lc = sky_p.get("LightColor")
    if lc:
        sset(sc, "light_color", unreal.Color(r=int(lc.get("R", 255)), g=int(lc.get("G", 255)),
                                             b=int(lc.get("B", 255)), a=int(lc.get("A", 255))))
    if sky_p.get("IndirectLightingIntensity") is not None:
        sset(sc, "indirect_lighting_intensity", float(sky_p["IndirectLightingIntensity"]))
    sset(sc, "cast_shadows", False)
    sset(sc, "lower_hemisphere_is_black", bool(sky_p.get("bLowerHemisphereIsBlack", False)))
    try:
        sc.set_editor_property("real_time_capture", False)
    except Exception:
        pass
    try:
        sc.recapture_sky()
    except Exception:
        pass
m("skylight configured (cubemap ambient)")

# --- base key light: dim shadowless movable DirectionalLight ---
dirs = [a for a in actors if a.get_class().get_name() == "DirectionalLight"]
if not dirs:
    d = eas.spawn_actor_from_class(unreal.DirectionalLight, unreal.Vector(0, 0, 3000),
                                   unreal.Rotator(-60.0, 30.0, 0.0))
    d.set_actor_label("FillKeyLight")
    dirs = [d]
    m("added movable DirectionalLight fill")
for d in dirs:
    dc = d.get_editor_property("light_component")
    sset(dc, "mobility", MOV)
    sset(dc, "intensity", float(os.environ.get("MAPPORT_DIR_INTENSITY", "1.0")))  # lux; dim fill
    sset(dc, "cast_shadows", False)
    sset(dc, "atmosphere_sun_light", False)
m("directional fill configured (%d)" % len(dirs))

# --- PostProcessVolume: restore the ORIGINAL map's unbound PPV from the dump ---
# (the source map shipped one: exposure overrides + FilmToe/Bloom/AmbientCubemap/SSR).
# MAPPORT_EXPOSURE_MODE: "dump" = dumped/4.15-default exposure values (0.03/2.0/0),
#                        "lock" = fixed min=max=1 (fallback if dump mode verifies dark)
EXPOSURE_MODE = os.environ.get("MAPPORT_EXPOSURE_MODE", "dump")
for a in list(actors):
    if a.get_class().get_name() == "PostProcessVolume":
        m("removing prior PPV %s" % a.get_actor_label())
        eas.destroy_actor(a)
ppv = eas.spawn_actor_from_class(unreal.PostProcessVolume, unreal.Vector(0, 0, 0), unreal.Rotator(0, 0, 0))
ppv.set_actor_label("PPV_Restored")
sset(ppv, "unbound", True)
sset(ppv, "priority", -1000.0)   # the converter's base volume: any authored volume (restore_ppv.py) outranks it
st = ppv.get_editor_property("settings")
dset = (dump_ppv or {}).get("Settings", {}) if dump_ppv else {}
def ppv_set(prop, val, flag=None):
    try:
        st.set_editor_property(prop, val)
        if flag:
            st.set_editor_property(flag, True)
        return True
    except Exception as ex:
        m("  ppv set %s failed: %r" % (prop, ex))
        return False

# dumped scalar settings (serialized values), else 4.15 class defaults for
# settings whose override flag was set without a serialized value
ppv_set("film_toe", float(dset.get("FilmToe", 0.4)), "override_film_toe")
ppv_set("bloom_intensity", float(dset.get("BloomIntensity", 0.2)), "override_bloom_intensity")
ppv_set("screen_space_reflection_intensity",
        float(dset.get("ScreenSpaceReflectionIntensity", 0.0)),
        "override_screen_space_reflection_intensity")
ppv_set("vignette_intensity", float(dset.get("VignetteIntensity", 0.4)), "override_vignette_intensity")
ppv_set("motion_blur_amount", float(dset.get("MotionBlurAmount", 0.5)), "override_motion_blur_amount")
ppv_set("ambient_occlusion_intensity", float(dset.get("AmbientOcclusionIntensity", 0.5)),
        "override_ambient_occlusion_intensity")
ppv_set("ambient_occlusion_radius", float(dset.get("AmbientOcclusionRadius", 200.0)),
        "override_ambient_occlusion_radius")
# the source PPVs also flag these overrides (values = 4.15 class defaults when
# not serialized); apply them so UE5.8's different project/class defaults can't
# drift the mood
if dset.get("SceneFringeIntensity") is not None or dset.get("bOverride_SceneFringeIntensity"):
    ppv_set("scene_fringe_intensity", float(dset.get("SceneFringeIntensity", 0.0)),
            "override_scene_fringe_intensity")
if dset.get("LensFlareIntensity") is not None or dset.get("bOverride_LensFlareIntensity"):
    ppv_set("lens_flare_intensity", float(dset.get("LensFlareIntensity", 1.0)),
            "override_lens_flare_intensity")
# (4.15 GrainJitter has no UE5.8 equivalent -- the film-grain system was
# replaced; dumped values are 0/off, so nothing to carry over)
cube_ref = (dset.get("AmbientCubemap") or {}).get("ObjectPath", "")
if cube_ref:
    amb = unreal.load_asset(re.sub(r"\.\d+$", "", cube_ref))
    if amb:
        ppv_set("ambient_cubemap", amb)
        ppv_set("ambient_cubemap_intensity", float(dset.get("AmbientCubemapIntensity", 1.0)),
                "override_ambient_cubemap_intensity")
        m("ambient cubemap restored: %s intensity=%s" % (cube_ref, dset.get("AmbientCubemapIntensity")))
    else:
        m("ambient cubemap NOT in project/base pak: %s" % cube_ref)
if EXPOSURE_MODE == "lock":
    ppv_set("auto_exposure_method", unreal.AutoExposureMethod.AEM_HISTOGRAM, "override_auto_exposure_method")
    ppv_set("auto_exposure_min_brightness", 1.0, "override_auto_exposure_min_brightness")
    ppv_set("auto_exposure_max_brightness", 1.0, "override_auto_exposure_max_brightness")
    ppv_set("auto_exposure_bias", 0.0, "override_auto_exposure_bias")
else:
    ppv_set("auto_exposure_min_brightness", float(dset.get("AutoExposureMinBrightness", 0.03)),
            "override_auto_exposure_min_brightness")
    ppv_set("auto_exposure_max_brightness", float(dset.get("AutoExposureMaxBrightness", 2.0)),
            "override_auto_exposure_max_brightness")
    ppv_set("auto_exposure_bias", float(dset.get("AutoExposureBias", 0.0)),
            "override_auto_exposure_bias")
ppv.set_editor_property("settings", st)
m("PPV restored from dump (exposure_mode=%s, dumped_settings=%s)" % (EXPOSURE_MODE, bool(dump_ppv)))

ok = ue.save_map(world, PKG)
m("save_map ok=%s" % ok)

# verify pass: reload, sample values
world = ue.load_map(PKG)
actors = ue.actors().get_all_level_actors()
import collections
cnt = collections.Counter(a.get_class().get_name() for a in actors)
m("final classes=%s" % dict(cnt))
sample = 0
colored = 0
disabled = 0
for a in actors:
    if a.get_class().get_name().endswith("_C"):
        continue
    for c in a.get_components_by_class(unreal.PointLightComponent):
        try:
            col = c.get_editor_property("light_color")
            if (col.r, col.g, col.b) != (255, 255, 255):
                colored += 1
            if not c.get_editor_property("affects_world"):
                disabled += 1
        except Exception:
            pass
        if sample < 5:
            m("verify %s intensity=%s atten=%s falloffexp=%s invsq=%s color=%s spec=%s shadows=%s mobility=%s" % (
                a.get_actor_label(),
                c.get_editor_property("intensity"),
                c.get_editor_property("attenuation_radius"),
                c.get_editor_property("light_falloff_exponent"),
                c.get_editor_property("use_inverse_squared_falloff"),
                c.get_editor_property("light_color"),
                c.get_editor_property("specular_scale"),
                c.get_editor_property("cast_shadows"),
                c.get_editor_property("mobility")))
            sample += 1
m("verify colored_point_lights=%d disabled_point_lights=%d" % (colored, disabled))
m("done")
