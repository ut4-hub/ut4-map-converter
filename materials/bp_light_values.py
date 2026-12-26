"""bp_light_values.py -- the author's per-instance values of a stock Blueprint actor's OWN light components.

A level that holds a BP_WallTorch stores, in the dump, an export "PointLight" (Outer = the actor) with the values the
designer set on that one torch (Intensity 9000, AttenuationRadius 3000, CastShadows ...).  The gameplay leg spawns the Blueprint and
passes the actor-level properties only ("component refs skipped"), so the torch kept the class default (5500 / 375) and
the room it lit got none of its light (FR-Serenity_UT4: all 22 torches).  This module reads those exports and writes them
onto the same-named light component of the spawned actor, and compares them afterwards.  It touches only what the source sets.
No map logic of the batch other than that lives here; needs the editor (unreal).
"""
import unreal

# dump key -> (python property, kind)
LIGHT_PROPS = {
    "Intensity": ("intensity", "f"), "AttenuationRadius": ("attenuation_radius", "f"), "LightFalloffExponent": ("light_falloff_exponent", "f"),
    "SourceRadius": ("source_radius", "f"), "SourceLength": ("source_length", "f"), "SoftSourceRadius": ("soft_source_radius", "f"),
    "InnerConeAngle": ("inner_cone_angle", "f"), "OuterConeAngle": ("outer_cone_angle", "f"),
    "Temperature": ("temperature", "f"), "bUseTemperature": ("use_temperature", "b"),
    "bUseInverseSquaredFalloff": ("use_inverse_squared_falloff", "b"), "CastShadows": ("cast_shadows", "b"),
    "CastStaticShadows": ("cast_static_shadows", "b"), "CastDynamicShadows": ("cast_dynamic_shadows", "b"),
    "bAffectsWorld": ("affects_world", "b"), "bVisible": ("visible", "b"),
    "IndirectLightingIntensity": ("indirect_lighting_intensity", "f"), "VolumetricScatteringIntensity": ("volumetric_scattering_intensity", "f"),
    "SpecularScale": ("specular_scale", "f"), "LightColor": ("light_color", "c"), "Mobility": ("mobility", "m"),
}

def index(exports):
    """{actor name: [light-component export, ...]} for the point / spot / rect light components of BLUEPRINT actors (a level-placed actor whose
    class is a /Game/ asset) that carry a value the author set"""
    bp = {e.get("Name") for e in exports if e.get("Type") == "UObject" and e.get("Outer") == "PersistentLevel" and str(e.get("ClassPath") or "").startswith("/Game/")}
    out = {}
    for e in exports:
        if str(e.get("Type", "")) in ("PointLightComponent", "SpotLightComponent", "RectLightComponent") and e.get("Outer") in bp:
            if author_keys(e):
                out.setdefault(e["Outer"], []).append(e)
    return out

def author_keys(ce):
    """the dump keys of this light component the AUTHOR set: not the ones the Blueprint's construction script wrote itself
    (UCSModifiedProperties lists those; LightColor from a team colour, the radius from a scale: the script puts them back)"""
    cp = ce.get("Properties") or {}
    ucs = {str(x.get("MemberName")) for x in (cp.get("UCSModifiedProperties") or []) if isinstance(x, dict)}
    return [k for k in LIGHT_PROPS if k in cp and k not in ucs]

def _mob(v):
    return getattr(unreal.ComponentMobility, str(v).split("::")[-1].upper())

def _conv(kind, v):
    if kind == "c": return unreal.Color(r=int(v["R"]), g=int(v["G"]), b=int(v["B"]), a=int(v.get("A", 255)))
    if kind == "m": return _mob(v)
    if kind == "b": return bool(v)
    return float(v)

def _same(kind, want, got):
    if kind == "c": return (got.r, got.g, got.b) == (want.r, want.g, want.b)
    if kind == "m": return got == want
    if kind == "b": return bool(got) == bool(want)
    return abs(float(got) - float(want)) <= 1e-3 * max(1.0, abs(float(want)))

def component(actor, name):
    for c in actor.get_components_by_class(unreal.LightComponent):
        if c.get_name() == name: return c
    return None

def standalone_label(actor_name, comp_name):
    return "BPVAL_%s_%s" % (actor_name, comp_name)

def _find(eas, label):
    if eas is None: return None
    for a in eas.get_all_level_actors():
        if a.get_actor_label() == label: return a
    return None

def _diff_comp(comp, ce, who):
    cp = ce.get("Properties") or {}; bad = []
    for k in author_keys(ce):
        prop, kind = LIGHT_PROPS[k]
        try:
            want = _conv(kind, cp[k]); got = comp.get_editor_property(prop)
        except Exception as ex:
            bad.append((who, k, cp[k], "unreadable %r" % (ex,))); continue
        if not _same(kind, want, got): bad.append((who, k, cp[k] if kind != "c" else cp[k].get("Hex"), str(got)[:40]))
    return bad

def diffs(actor, comp_exports, eas=None):
    """[(component, dump key, wanted, got)] where the live light differs from the source.  A component the construction script keeps
    resetting is carried by a stand-alone light BPVAL_<actor>_<component> (see apply); then that light is compared and the
    Blueprint's own component must be dark."""
    bad = []; name = actor.get_actor_label()
    for ce in comp_exports:
        comp = component(actor, ce.get("Name"))
        if comp is None:
            bad.append((ce.get("Name"), "<component>", "present", "missing")); continue
        sa = _find(eas, standalone_label(name, ce.get("Name"))) if eas is not None else None
        if sa is not None:
            sc = sa.get_component_by_class(unreal.LightComponent)
            bad += _diff_comp(sc, ce, ce.get("Name") + "(BPVAL)")
            try:
                if comp.get_editor_property("intensity") != 0.0 and comp.get_editor_property("affects_world"): bad.append((ce.get("Name"), "own light still lit", "dark", "lit"))
            except Exception: pass
        else:
            bad += _diff_comp(comp, ce, ce.get("Name"))
    return bad

def _write(comp, ce, log, who):
    cp = ce.get("Properties") or {}; done = {}
    for k in sorted(author_keys(ce), key=lambda x: x != "Mobility"):
        prop, kind = LIGHT_PROPS[k]
        try:
            if k == "Intensity":
                try:
                    if comp.get_editor_property("intensity_units") != unreal.LightUnits.UNITLESS:
                        comp.set_editor_property("intensity_units", unreal.LightUnits.UNITLESS)
                except Exception: pass
            comp.set_editor_property(prop, _conv(kind, cp[k])); done[k] = done.get(k, 0) + 1
        except Exception as ex:
            if log: log("LIGHT-OVERRIDE %s %s failed %r" % (who, k, ex))
    return done

_COPY = ("intensity", "attenuation_radius", "light_color", "light_falloff_exponent", "use_inverse_squared_falloff", "cast_shadows",
         "source_radius", "use_temperature", "temperature", "mobility", "inner_cone_angle", "outer_cone_angle")

def apply(actor, comp_exports, log=None, eas=None):
    """Write the author's values onto the Blueprint's own light component, run the construction script again and look.  What the script
    puts back (FR-Serenity_UT4 torch: AttenuationRadius, CastShadows, Temperature, LightColor; its Intensity stays) is carried by a
    stand-alone light at the component's place with the author's values, and the component itself is made dark: a bake and a
    cook load the level with the script run, so only that survives.  Returns {dump key or 'standalone': count}."""
    done = {}; name = actor.get_actor_label()
    for ce in comp_exports:
        comp = component(actor, ce.get("Name"))
        if comp is None or _find(eas, standalone_label(name, ce.get("Name"))) is not None: continue
        for k, v in _write(comp, ce, log, name + "." + ce.get("Name")).items(): done[k] = done.get(k, 0) + v
    try: actor.rerun_construction_scripts()
    except Exception as ex:
        if log: log("rerun_construction_scripts on %s: %r" % (name, ex))
    if eas is None: return done
    for ce in comp_exports:
        comp = component(actor, ce.get("Name"))
        if comp is None or _find(eas, standalone_label(name, ce.get("Name"))) is not None: continue
        if not _diff_comp(comp, ce, ce.get("Name")): continue
        cls = unreal.SpotLight if ce.get("Type", "").startswith("Spot") else unreal.PointLight
        loc = comp.get_world_location(); rot = unreal.Rotator()
        for fn in ("get_world_rotation", "get_component_rotation"):
            try: rot = getattr(comp, fn)(); break
            except Exception: pass
        sa = eas.spawn_actor_from_class(cls, loc, rot)
        sa.set_actor_label(standalone_label(name, ce.get("Name")))
        sc = sa.get_component_by_class(unreal.LightComponent)
        try: sc.set_editor_property("intensity_units", unreal.LightUnits.UNITLESS)
        except Exception: pass
        sc.set_editor_property("mobility", comp.get_editor_property("mobility"))
        for pn in _COPY:
            try:
                if pn != "mobility": sc.set_editor_property(pn, comp.get_editor_property(pn))
            except Exception: pass
        _write(sc, ce, log, standalone_label(name, ce.get("Name")))
        for pn, v in (("intensity", 0.0), ("affects_world", False), ("visible", False)):
            try: comp.set_editor_property(pn, v)
            except Exception as ex:
                if log: log("dark %s.%s %s failed %r" % (name, ce.get("Name"), pn, ex))
        done["standalone"] = done.get("standalone", 0) + 1
    return done
