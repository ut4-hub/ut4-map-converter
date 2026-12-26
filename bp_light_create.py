"""bp_light_create.py -- the lights of map-local Blueprint actors that exist in the level without them.

A level actor of a map-local Blueprint class (WindyLightBP, BP_RallyPointPH, lighthouse_beam_Blueprint ...) can already be in the
map as a plain Actor, a stock twin or a StaticMeshActor (an earlier leg placed it): restore_bp_actors.py then builds nothing for it, and
the light components of the Blueprint (SCS point / spot lights) were never created (FR-Poundhouse01: 12 lamp spots, 8 rally pad lights,
2 lighthouse spots).  Every source light component without a live light within TOL uu is created here as a stand-alone Movable
light actor `BPLIGHT_<actor>_<component>` at the SOURCE world transform with the class template + instance values (bt.plan_actors),
the same actor repair_bp_lights.py places in a built level, so the two legs agree and never double a light.

missing(): pure python (tested without the engine).  create(): needs the editor.
"""
TOL = 5.0
LIGHT_NAMES = ("PointLightComponent", "SpotLightComponent")

def label_of(actor, comp):
    return "BPLIGHT_%s_%s" % (actor, comp)

def source_lights(pa, leaf):
    """the light components of a planned actor that the Blueprint itself owns (not the construction script's, not a stock parent's)"""
    return [c for c in pa["comps"] if leaf(c["class"]) in LIGHT_NAMES and c["method"] != "UserConstructionScript" and not c.get("stock_inherited")]

def missing(pa, own_points, labels, leaf):
    """(present, to_create): each source light is present when a stand-alone BPLIGHT_ light of that name is in the level, or one live light
    of the actor is within TOL uu of its source world position (a stock twin names its own light differently); the rest are to create.
    own_points = [(x, y, z)] world positions of the actor's own light components."""
    pool = list(own_points); present, todo = [], []
    for c in source_lights(pa, leaf):
        if label_of(pa["name"], c["name"]) in labels:
            present.append(c); continue
        wl = c["world"]["loc"]
        best = min(pool, key=lambda t: abs(t[0] - wl[0]) + abs(t[1] - wl[1]) + abs(t[2] - wl[2]), default=None)
        if best is not None and abs(best[0] - wl[0]) + abs(best[1] - wl[1]) + abs(best[2] - wl[2]) <= TOL:
            pool.remove(best); present.append(c)
        else:
            todo.append(c)
    return present, todo

def create(unreal, eas, pa, c, leaf, log=None):
    """spawn the stand-alone light for source component c of planned actor pa; returns (actor, light component)"""
    cl = leaf(c["class"]); wl = c["world"]["loc"]; wr = c["world"]["rot"]; p = c["props"]
    point = cl == "PointLightComponent"
    lcls = unreal.PointLightComponent if point else unreal.SpotLightComponent
    def sset(obj, prop, val):
        try: obj.set_editor_property(prop, val); return True
        except Exception as ex:
            if log: log("  set %s failed on %s: %r" % (prop, obj.get_name(), ex))
            return False
    s = eas.spawn_actor_from_class(unreal.PointLight if point else unreal.SpotLight, unreal.Vector(*wl), unreal.Rotator(roll=wr[2], pitch=wr[0], yaw=wr[1]))
    s.set_actor_label(label_of(pa["name"], c["name"]))
    lc = s.get_component_by_class(lcls)
    sset(lc, "mobility", unreal.ComponentMobility.MOVABLE)
    sset(lc, "cast_shadows", False)
    try: lc.set_editor_property("intensity_units", unreal.LightUnits.UNITLESS)
    except Exception: pass
    for k, prop in (("Intensity", "intensity"), ("AttenuationRadius", "attenuation_radius"), ("InnerConeAngle", "inner_cone_angle"),
                    ("OuterConeAngle", "outer_cone_angle"), ("LightFalloffExponent", "light_falloff_exponent"), ("SourceRadius", "source_radius"),
                    ("SourceLength", "source_length"), ("MaxDrawDistance", "max_draw_distance"), ("bUseInverseSquaredFalloff", "use_inverse_squared_falloff")):
        if k in p and (not point or "ConeAngle" not in k):
            sset(lc, prop, bool(p[k]) if k.startswith("b") else float(p[k]))
    col = p.get("LightColor")
    if col: sset(lc, "light_color", unreal.Color(r=int(col.get("R", 255)), g=int(col.get("G", 255)), b=int(col.get("B", 255)), a=int(col.get("A", 255))))
    if p.get("bUseTemperature"):
        sset(lc, "use_temperature", True); sset(lc, "temperature", float(p.get("Temperature", 6500.0)))
    return s, lc
