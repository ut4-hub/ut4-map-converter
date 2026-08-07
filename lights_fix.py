"""Lighting leg v2 for the UT4 map-reconstruction batch (UE5.8 UT editor, headless).

Why v1 regressed: cooked 4.15 paks only serialize NON-DEFAULT light properties, so
reconstructed PointLights came up with modern UE5.8 defaults (a few candela,
inverse-square, small radius) = near-zero illumination; and a captured-scene
SkyLight in a map with no sky renders BLACK ambient; auto-exposure then crushes
the rest. Fix (all deterministic, no Lumen/bake/GPU dependency):
  1. every point light -> MOVABLE, UNITLESS intensity (dump value else UE4.15
     default 5000), inverse-square OFF, falloff exponent 2, attenuation radius
     (dump value else 1600), cast_shadows OFF (53 shadowing movable lights would
     also crush perf).
  2. SkyLight -> MOVABLE, SLS_SPECIFIED_CUBEMAP with the engine
     DaylightAmbientCubemap (present in the shipped client base pak), intensity 1.0.
  3. unbound PostProcessVolume locking eye adaptation (min=max=1) so auto-exposure
     cannot darken the scene.
  4. one dim MOVABLE shadowless DirectionalLight as a base key light.

env: MAPPORT_OUTPKG=/Game/RecoveredMaps/<Map>  MAPPORT_JSON=<actors dump json, optional>
     MAPPORT_STATUS=<status file>
"""
import unreal, os, json, re

PKG = os.environ.get("MAPPORT_OUTPKG", "/Game/RecoveredMaps/FR-Morbias")
JSON_IN = os.environ.get("MAPPORT_JSON", "")
SF = os.environ.get("MAPPORT_STATUS", "/mnt/vms/work-mapport/lights_fix_status.txt")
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

# optional per-light overrides + spotlights + PPV settings from the CUE4Parse dump
dump_props = {}
dump_spots = {}     # actor name -> spotlight component props
dump_ppv = None     # first unbound PostProcessVolume Properties block
if JSON_IN and os.path.exists(JSON_IN):
    exports = json.load(open(JSON_IN, encoding="utf-8"))
    for c in exports:
        t = c.get("Type", "")
        outer = c.get("Outer")
        oname = outer.get("ObjectName", "") if isinstance(outer, dict) else str(outer or "")
        mm = re.search(r"PersistentLevel\.([^.']+)", oname)
        key = mm.group(1) if mm else oname
        p = c.get("Properties", {}) or {}
        if t.startswith("PointLightComponent"):
            dump_props[key] = {
                "Intensity": p.get("Intensity"),
                "AttenuationRadius": p.get("AttenuationRadius"),
            }
        elif t.startswith("SpotLightComponent"):
            dump_spots[key] = p
        elif t == "PostProcessVolume" and (c.get("Properties") or {}).get("bUnbound"):
            if dump_ppv is None:
                dump_ppv = c["Properties"]
    m("dump light-prop entries=%d spotlights=%d ppv=%s"
      % (len(dump_props), len(dump_spots), dump_ppv is not None))

MOV = unreal.ComponentMobility.MOVABLE
world = unreal.EditorLoadingAndSavingUtils.load_map(PKG)
eas = unreal.get_editor_subsystem(unreal.EditorActorSubsystem)
actors = eas.get_all_level_actors()
m("loaded %s actors=%d" % (PKG, len(actors)))

def sset(obj, prop, val):
    try:
        obj.set_editor_property(prop, val)
        return True
    except Exception as ex:
        m("  set %s failed on %s: %r" % (prop, obj.get_name(), ex))
        return False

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
        sset(c, "use_inverse_squared_falloff", False)
        sset(c, "light_falloff_exponent", FALLOFF_EXP)
        sset(c, "intensity", intensity)
        sset(c, "attenuation_radius", float(src.get("AttenuationRadius") or DEF_ATTEN))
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
    rot = p.get("RelativeRotation") or {}
    s = eas.spawn_actor_from_class(
        unreal.SpotLight,
        unreal.Vector(float(loc.get("X", 0)), float(loc.get("Y", 0)), float(loc.get("Z", 0))),
        unreal.Rotator(roll=float(rot.get("Roll", 0)), pitch=float(rot.get("Pitch", 0)),
                       yaw=float(rot.get("Yaw", 0))))
    s.set_actor_label(label)
    c = s.get_editor_property("spot_light_component")
    sset(c, "mobility", MOV)
    sset(c, "cast_shadows", False)
    try:
        c.set_editor_property("intensity_units", unreal.LightUnits.UNITLESS)
    except Exception:
        pass
    sset(c, "use_inverse_squared_falloff", bool(p.get("bUseInverseSquaredFalloff", False)))
    sset(c, "light_falloff_exponent", float(p.get("LightFalloffExponent", 8.0)))
    sset(c, "intensity", float(p.get("Intensity", DEF_INTENSITY)))
    sset(c, "attenuation_radius", float(p.get("AttenuationRadius", DEF_ATTEN)))
    sset(c, "inner_cone_angle", float(p.get("InnerConeAngle", 0.0)))
    sset(c, "outer_cone_angle", float(p.get("OuterConeAngle", 44.0)))
    lc = p.get("LightColor")
    if lc:
        sset(c, "light_color", unreal.Color(r=int(lc.get("R", 255)), g=int(lc.get("G", 255)),
                                            b=int(lc.get("B", 255)), a=int(lc.get("A", 255))))
    if p.get("bAffectsWorld") is False:   # authentic: some source spots are disabled
        sset(c, "affects_world", False)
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

# --- SkyLight: deterministic cubemap ambient ---
sky = [a for a in actors if a.get_class().get_name() == "SkyLight"]
if not sky:
    s = eas.spawn_actor_from_class(unreal.SkyLight, unreal.Vector(0, 0, 2000), unreal.Rotator(0, 0, 0))
    s.set_actor_label("DynamicSkyLight")
    sky = [s]
cube = unreal.load_asset("/Engine/MapTemplates/Sky/DaylightAmbientCubemap")
m("cubemap loaded=%s" % (cube is not None))
for s in sky:
    sc = s.get_editor_property("light_component")
    sset(sc, "mobility", MOV)
    if cube:
        sset(sc, "source_type", unreal.SkyLightSourceType.SLS_SPECIFIED_CUBEMAP)
        sset(sc, "cubemap", cube)
    sset(sc, "intensity", float(os.environ.get("MAPPORT_SKY_INTENSITY", "0.5")))
    sset(sc, "cast_shadows", False)
    sset(sc, "lower_hemisphere_is_black", False)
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

ok = unreal.EditorLoadingAndSavingUtils.save_map(world, PKG)
m("save_map ok=%s" % ok)

# verify pass: reload, sample values
world = unreal.EditorLoadingAndSavingUtils.load_map(PKG)
actors = unreal.get_editor_subsystem(unreal.EditorActorSubsystem).get_all_level_actors()
import collections
cnt = collections.Counter(a.get_class().get_name() for a in actors)
m("final classes=%s" % dict(cnt))
sample = 0
for a in actors:
    for c in a.get_components_by_class(unreal.PointLightComponent):
        if sample < 3:
            m("verify %s intensity=%s atten=%s falloffexp=%s invsq=%s shadows=%s mobility=%s" % (
                a.get_actor_label(),
                c.get_editor_property("intensity"),
                c.get_editor_property("attenuation_radius"),
                c.get_editor_property("light_falloff_exponent"),
                c.get_editor_property("use_inverse_squared_falloff"),
                c.get_editor_property("cast_shadows"),
                c.get_editor_property("mobility")))
            sample += 1
m("done")
