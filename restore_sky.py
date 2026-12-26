"""Sky reconstruction leg (generic, outdoor community maps).

Cooked 4.15 paks store the sky as an AtmosphericFog + a DirectionalLight flagged
bUsedAsAtmosphereSunLight + a captured-scene SkyLight.  import_map2 imports none
of these (only PointLights), and lights_fix substitutes a DIM generic fill
DirectionalLight with atmosphere OFF + a fixed cubemap SkyLight -> the sky is a
black void and the ground light is flat/washed.

This leg, run AFTER lights_fix, rebuilds a real sky when the dump shows the map
had one (AtmosphericFog / SkyAtmosphere / a sun-flagged DirectionalLight):
  1. spawn a modern SkyAtmosphere (physically-based sky gradient, no mesh, driven
     by the sun) -> fills the black void.
  2. reconstruct the map's DirectionalLight as the ATMOSPHERE SUN from the dump
     (intensity / color / temperature / rotation), cast dynamic shadows -> real
     directional shading instead of flat fill.
  3. switch the SkyLight to capture the (now non-black) sky in real time -> ambient
     that matches the sky instead of a canned cubemap.
  4. add a subtle ExponentialHeightFog for aerial depth.

Generic + no-op-safe: if the dump has NO sky signature, the leg does nothing and
the map keeps lights_fix's indoor cubemap ambient.  Nothing here is Horus-specific.

env: MAPPORT_OUTPKG, MAPPORT_JSON, MAPPORT_STATUS
     MAPPORT_SKY_CAPTURE_INTENSITY (default 1.0), MAPPORT_SUN_INTENSITY_MAX (10)
     MAPPORT_FORCE_SKY=1 to build a sky even without a dump signature
"""
import unreal, os, json, re, sys
import sys as _sys, os as _os
_f = globals().get('__file__') or ''
for _p in (_os.environ.get('MAPPORT_SCRIPTS') or _os.environ.get('MAPPORT_WORK', ''), _os.path.dirname(_os.path.abspath(_f)) if _f else '', _os.path.dirname(_os.path.dirname(_os.path.abspath(_f))) if _f else ''):
    if _p and _p not in _sys.path: _sys.path.insert(0, _p)
import ue_compat as ue

PKG = os.environ.get("MAPPORT_OUTPKG", "/Game/RecoveredMaps/FR-Horus_WIP03")
JSON_IN = os.environ.get("MAPPORT_JSON", "")
SF = os.environ.get("MAPPORT_STATUS", (__import__("os").environ.get("MAPPORT_WORK") or "/path/to/work-mapport") + "/restore_sky_status.txt")
SKY_CAP = float(os.environ.get("MAPPORT_SKY_CAPTURE_INTENSITY", "0.9"))
SUN_MAX = float(os.environ.get("MAPPORT_SUN_INTENSITY_MAX", "20"))
FORCE = os.environ.get("MAPPORT_FORCE_SKY", "") == "1"
# UE4.15 -> UE5.8 directional-light unit conversion.  Cooked 4.15 paks store the
# sun's intensity as a 4.15 unitless brightness (default ~3.14 = bright day); in
# UE5.8 the DirectionalLight default is ~10 for the same daylight look, so the
# dumped value must be scaled up or the sun reads as dusk (flat, point-lights
# dominate).  Scale = 10/3.14 ~= 3.2.  Dump-driven: each map's own sun x scale.
SUN_LUX_SCALE = float(os.environ.get("MAPPORT_SUN_LUX_SCALE", "3.2"))
# When a sky/sun is added, the map's reconstructed interior PointLights (restored
# at the 4.15 default 5000 unitless by lights_fix) STACK on top of full sun+sky
# ambient and blow the scene out.  Under a strong sun they are subtle accents,
# so cap them.  0 disables the cap.
PL_CAP = float(os.environ.get("MAPPORT_SKY_POINTLIGHT_CAP", "400"))
# Exposure: let the map's PPV auto-exposure adapt across interior<->exterior; just
# bound the range so a sunlit scene can't blow out and an interior can't go black.
EXPO_BIAS = float(os.environ.get("MAPPORT_SKY_EXPOSURE_BIAS", "0.0"))
EXPO_MIN = float(os.environ.get("MAPPORT_SKY_EXPOSURE_MIN", "0.35"))
EXPO_MAX = float(os.environ.get("MAPPORT_SKY_EXPOSURE_MAX", "1.3"))

open(SF, "w").close()
def m(s):
    with open(SF, "a") as f:
        f.write(str(s) + "\n"); f.flush()
    unreal.log("SKY: " + str(s))

def sset(o, p, v):
    try:
        o.set_editor_property(p, v); return True
    except Exception as ex:
        m("  set %s failed: %r" % (p, ex)); return False

# ---- read sky signature from the dump ---------------------------------------
sun = None        # DirectionalLightComponent props
skyl = None       # SkyLightComponent props
has_atmos = False
has_heightfog = False
if JSON_IN and os.path.exists(JSON_IN):
    for c in json.load(open(JSON_IN, encoding="utf-8")):
        t = c.get("Type", "")
        p = c.get("Properties", {}) or {}
        if t.startswith("DirectionalLightComponent"):
            # prefer the atmosphere-sun-flagged one
            if sun is None or p.get("bUsedAsAtmosphereSunLight"):
                sun = p
        elif t.startswith("SkyLightComponent"):
            skyl = p
        elif t in ("AtmosphericFogComponent", "SkyAtmosphereComponent") or t.startswith("SkyAtmosphere"):
            has_atmos = True
        elif t.startswith("ExponentialHeightFogComponent"):
            has_heightfog = True

# A SkyLightComponent alone is NOT sky evidence: nearly every 4.15 map -- fully
# indoor ones included -- carries a cubemap/captured SkyLight for AMBIENT
# (60/77 dumps).  Treating it as one fabricated an intensity-10 SUN + blue
# sky-capture ambient in indoor maps (e.g. FR-Morbias), crushed their authored
# interior lights via PL_CAP and forced the -1.5 EV bias = the dominant
# "lighting is off" failure on indoor maps.  Real sky evidence = an atmosphere
# component or a DirectionalLight (outdoor maps light with one even when their
# visual sky is a skybox mesh, which the reconstruction preserves anyway).
sky_map = has_atmos or (sun is not None) or FORCE
m("dump signature: atmos=%s sun=%s skylight=%s heightfog=%s -> build_sky=%s"
  % (has_atmos, sun is not None, skyl is not None, has_heightfog, sky_map))
if not sky_map:
    # idempotent cleanup: an EARLIER conversion (skylight-only trigger) may have
    # fabricated sky actors into this umap -- remove them so a reconvert heals.
    world = ue.load_map(PKG)
    eas = ue.actors()
    stale = [a for a in eas.get_all_level_actors()
             if a.get_class().get_name() in ("SkyAtmosphere", "AtmosphericFog",
                                             "ExponentialHeightFog")
             or (a.get_class().get_name() == "DirectionalLight"
                 and a.get_actor_label() in ("SkySun", "RestoredSun"))]
    if stale:
        for a in stale:
            m("removing stale fabricated sky actor %s (%s)"
              % (a.get_actor_label(), a.get_class().get_name()))
            eas.destroy_actor(a)
        ok = ue.save_map(world, PKG)
        m("stale-sky cleanup save_map ok=%s" % ok)
    m("no sky signature; leaving indoor ambient untouched")
    m("done")
    sys.exit(0)

world = ue.load_map(PKG)
eas = ue.actors()

# idempotent: remove prior sky actors we manage + lights_fix's generic fill
for a in list(eas.get_all_level_actors()):
    cn = a.get_class().get_name()
    lbl = a.get_actor_label()
    if cn in ("SkyAtmosphere", "AtmosphericFog", "ExponentialHeightFog"):
        eas.destroy_actor(a)
    elif cn == "DirectionalLight" and lbl in ("FillKeyLight", "SkySun", "RestoredSun"):
        eas.destroy_actor(a)

def vf(d, k, dv=0.0):
    try: return float((d or {}).get(k, dv))
    except Exception: return dv

# ---- 1. SkyAtmosphere -------------------------------------------------------
atmo = eas.spawn_actor_from_class(unreal.SkyAtmosphere, unreal.Vector(0, 0, 0),
                                  unreal.Rotator(0, 0, 0))
atmo.set_actor_label("SkyAtmosphere")
m("spawned SkyAtmosphere")

# ---- 2. sun DirectionalLight (atmosphere sun) -------------------------------
rot = (sun or {}).get("RelativeRotation") or {}
pitch = vf(rot, "Pitch", -55.0); yaw = vf(rot, "Yaw", 45.0); roll = vf(rot, "Roll", 0.0)
sun_actor = eas.spawn_actor_from_class(
    unreal.DirectionalLight, unreal.Vector(0, 0, 3000),
    unreal.Rotator(roll=roll, pitch=pitch, yaw=yaw))
sun_actor.set_actor_label("RestoredSun")
dc = sun_actor.get_editor_property("light_component")
sset(dc, "mobility", unreal.ComponentMobility.MOVABLE)
# dump-driven 4.15->5.8 unit conversion so the sun reads as real daylight
raw = vf(sun, "Intensity", 3.14)
intensity = min(max(raw * SUN_LUX_SCALE, 6.0), SUN_MAX)
sset(dc, "intensity", intensity)
sset(dc, "atmosphere_sun_light", True)
sset(dc, "cast_shadows", True)          # dynamic sun shadows = the non-flat look
sset(dc, "dynamic_shadow_distance_movable_light", 20000.0)
col = (sun or {}).get("LightColor")
if col:
    sset(dc, "light_color", unreal.Color(r=int(col.get("R", 255)), g=int(col.get("G", 255)),
                                         b=int(col.get("B", 255)), a=255))
if (sun or {}).get("bUseTemperature"):
    sset(dc, "use_temperature", True)
    sset(dc, "temperature", vf(sun, "Temperature", 5500.0))
ili = (sun or {}).get("IndirectLightingIntensity")
if ili is not None:
    sset(dc, "indirect_lighting_intensity", float(ili))
m("sun: intensity=%.2f rot(P%.1f Y%.1f R%.1f) color=%s temp=%s"
  % (intensity, pitch, yaw, roll, col, (sun or {}).get("Temperature")))

# ---- 3. SkyLight -> real-time capture of the sky ----------------------------
skys = [a for a in eas.get_all_level_actors() if a.get_class().get_name() == "SkyLight"]
if not skys:
    s = eas.spawn_actor_from_class(unreal.SkyLight, unreal.Vector(0, 0, 2000),
                                   unreal.Rotator(0, 0, 0))
    s.set_actor_label("SkyLight")
    skys = [s]
for s in skys:
    sc = s.get_editor_property("light_component")
    sset(sc, "mobility", unreal.ComponentMobility.MOVABLE)
    # real-time capture reads the SkyAtmosphere; fall back to captured-scene
    if not sset(sc, "real_time_capture", True):
        sset(sc, "source_type", unreal.SkyLightSourceType.SLS_CAPTURED_SCENE)
    else:
        sset(sc, "source_type", unreal.SkyLightSourceType.SLS_CAPTURED_SCENE)
    sset(sc, "intensity", SKY_CAP)
    sset(sc, "cast_shadows", False)
    sset(sc, "lower_hemisphere_is_black", False)
    try:
        sc.recapture_sky()
    except Exception:
        pass
m("skylight -> real-time captured scene, intensity=%.2f (x%d)" % (SKY_CAP, len(skys)))

# ---- 4a. damp reconstructed interior point/spot lights (accents under a sky) --
if PL_CAP > 0:
    damped = 0
    for a in eas.get_all_level_actors():
        if a.get_class().get_name().endswith("_C"):
            continue  # BP-instance lights (pickups/decos) keep their designed values
        for ctype in (unreal.PointLightComponent, unreal.SpotLightComponent):
            for c in a.get_components_by_class(ctype):
                try:
                    cur = float(c.get_editor_property("intensity"))
                except Exception:
                    continue
                if cur > PL_CAP:
                    if sset(c, "intensity", PL_CAP):
                        damped += 1
    m("damped %d interior point/spot lights to <=%.0f (sky present)" % (damped, PL_CAP))

# ---- 4b. exposure compensation on the map's PostProcessVolume ----------------
for a in eas.get_all_level_actors():
    # only the converter's own base volume: an authored volume's exposure (and every other authored setting) is never overwritten
    # (FR-Serenity_UT4: the author fixed exposure at 2.0 and set the indirect lighting; ppv_fidelity.py / restore_ppv.py keep those)
    if a.get_class().get_name() == "PostProcessVolume" and a.get_actor_label() == "PPV_Restored":
        st = a.get_editor_property("settings")
        try:
            st.set_editor_property("auto_exposure_bias", EXPO_BIAS)
            st.set_editor_property("override_auto_exposure_bias", True)
            st.set_editor_property("auto_exposure_min_brightness", EXPO_MIN)
            st.set_editor_property("override_auto_exposure_min_brightness", True)
            st.set_editor_property("auto_exposure_max_brightness", EXPO_MAX)
            st.set_editor_property("override_auto_exposure_max_brightness", True)
            a.set_editor_property("settings", st)
            m("PPV %s: exposure bias=%.1f min=%.2f max=%.2f"
              % (a.get_actor_label(), EXPO_BIAS, EXPO_MIN, EXPO_MAX))
        except Exception as ex:
            m("  PPV exposure set failed: %r" % ex)

# ---- 4. subtle height fog ---------------------------------------------------
fog = eas.spawn_actor_from_class(unreal.ExponentialHeightFog, unreal.Vector(0, 0, 0),
                                 unreal.Rotator(0, 0, 0))
fog.set_actor_label("HeightFog")
fc = fog.get_editor_property("component")
sset(fc, "fog_density", 0.0025)
sset(fc, "fog_height_falloff", 0.2)
m("spawned ExponentialHeightFog (subtle)")

ok = ue.save_map(world, PKG)
m("save_map ok=%s" % ok)
m("done")
