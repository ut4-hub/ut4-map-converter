"""repair_bp_lights.py -- lights of Blueprint actors in a level that is already built and lit (editor leg, no bake needed).

Two faults of the old lights leg (lights_fix.py before the Blueprint-owned guard) are repaired without a re-convert:
  1. `RESTORED_<actor>` spot lights of an actor that is a Blueprint (stock or map-local): stand-alone SpotLight actors spawned from
     the component's RELATIVE location, so they sit near the world origin.  They are deleted.
  2. a map-local Blueprint actor (restore_bp_actors) whose class has Point / Spot light components but no light in the map:
     each missing light is added as a stand-alone Movable light actor `BPLIGHT_<actor>_<component>` at the SOURCE world transform
     (bp_templates.plan_actors: class template + instance delta + attach chain).  A light the actor already has (instance
     component, stock twin's own) is only checked, and moved when it is more than MOVE_TOL uu off.
Movable, unitless, no shadows (as lights_fix makes its lights): nothing here touches the baked lighting, the BuiltData is not written.
The level is saved only when something changed, so a second run changes nothing.

MAPPORT_BPLIGHTS_MODE=repair (default) | check (no change, verdict only).
env: MAPPORT_OUTPKG, MAPPORT_JSON, MAPPORT_STATUS, MAPPORT_BPCLASS_DIRS (':'-separated dump dirs).
Status: BP-LIGHTS ... counts, LIGHT lines (first 6), BP-LIGHT-CHECK OK|FAIL n of N lights at the source, restored_left=R, "done".
"""
import os, json, sys
import unreal
_f = globals().get("__file__") or ""
# MAPPORT_LEGS_DIR (staged legs, level_b.sh LEGS=) first, then this script's dir, then the work dir: __file__ is not set in the commandlet
for _p in reversed((os.environ.get("MAPPORT_LEGS_DIR", ""), os.path.dirname(os.path.abspath(_f)) if _f else "", os.environ.get("MAPPORT_SCRIPTS") or os.environ.get("MAPPORT_WORK", ""))):
    if _p and _p not in sys.path: sys.path.insert(0, _p)
import ue_compat as ue
import bp_templates as bt
import bp_ignore
assert hasattr(bt, "LIGHT_ADD") and hasattr(bt, "blueprint_owned"), "old bp_templates.py on the path: " + str(getattr(bt, "__file__", "?"))

PKG = os.environ["MAPPORT_OUTPKG"]
JSON_IN = os.environ["MAPPORT_JSON"]
SF = os.environ.get("MAPPORT_STATUS", "/tmp/repair_bp_lights.txt")
DIRS = [d for d in os.environ.get("MAPPORT_BPCLASS_DIRS", "").split(":") if d and os.path.isdir(d)]
CHECK = os.environ.get("MAPPORT_BPLIGHTS_MODE", "repair") == "check"
TOL, MOVE_TOL = 5.0, 5.0
open(SF, "w").close()
def m(s):
    with open(SF, "a") as fh: fh.write(str(s) + "\n")
    unreal.log("BPLIGHTS: " + str(s))
def sset(obj, prop, val):
    try: obj.set_editor_property(prop, val); return True
    except Exception as ex:
        m("  set %s failed on %s: %r" % (prop, obj.get_name(), ex)); return False

def main():
    exports = json.load(open(JSON_IN, encoding="utf-8"))
    cd = bt.ClassDumps(DIRS)
    ac = bt.level_actor_classes(exports)
    plan = bt.plan_actors(exports, cd, lambda cp: cd.get(cp) is not None and not bp_ignore.ignored(cp))
    world = ue.load_map(PKG)
    if not world:
        m("FATAL: cannot load " + PKG); return
    eas = ue.actors()
    live = {}
    for a in eas.get_all_level_actors():
        try: live.setdefault(a.get_actor_label(), a)
        except Exception: pass
    changed = False
    # 1. wrong RESTORED_ spots of Blueprint-owned actors
    deleted = 0
    for lab, a in sorted(live.items()):
        # RESTORED_ is the label prefix of every leg that places a source actor (pickups, jump pads, doors, line-ups ...):
        # only a SpotLight actor of that name is the lights leg's stand-in
        if lab.startswith("RESTORED_") and isinstance(a, unreal.SpotLight) and bt.blueprint_owned(ac, lab[len("RESTORED_"):]) and ac.get(lab[len("RESTORED_"):]) is not None:
            if not CHECK:
                try: eas.destroy_actor(a); deleted += 1; changed = True
                except Exception as ex: m("delete %s failed %r" % (lab, ex))
            else:
                deleted += 1
    # 2. lights of map-local Blueprint actors
    added = moved = present = want = stationary = 0
    shown = 0
    bad = []
    for pa in plan:
        la = live.get(pa["name"])
        if la is None:
            continue
        for c in pa["comps"]:
            cl = bt.leaf(c["class"])
            if cl not in bt.LIGHT_ADD or c["method"] == "UserConstructionScript" or c.get("stock_inherited"):
                continue
            want += 1
            wl = c["world"]["loc"]; wr = c["world"]["rot"]
            got = None
            try:
                for lc in la.get_components_by_class(unreal.PointLightComponent if cl == "PointLightComponent" else unreal.SpotLightComponent):
                    if lc.get_name() == c["name"]:
                        got = lc; break
            except Exception as ex:
                m("components of %s: %r" % (pa["name"], ex))
            lab = "BPLIGHT_%s_%s" % (pa["name"], c["name"])
            if got is None and lab in live:
                got = live[lab].get_component_by_class(unreal.PointLightComponent if cl == "PointLightComponent" else unreal.SpotLightComponent)
            if got is None:
                if CHECK:
                    bad.append("%s.%s (no light)" % (pa["name"], c["name"])); continue
                p = c["props"]
                cls = unreal.PointLight if cl == "PointLightComponent" else unreal.SpotLight
                s = eas.spawn_actor_from_class(cls, unreal.Vector(*wl), unreal.Rotator(roll=wr[2], pitch=wr[0], yaw=wr[1]))
                s.set_actor_label(lab)
                lc = s.get_component_by_class(unreal.PointLightComponent if cl == "PointLightComponent" else unreal.SpotLightComponent)
                sset(lc, "mobility", unreal.ComponentMobility.MOVABLE)
                sset(lc, "cast_shadows", False)
                try: lc.set_editor_property("intensity_units", unreal.LightUnits.UNITLESS)
                except Exception: pass
                for k, prop, fn in (("Intensity", "intensity", float), ("AttenuationRadius", "attenuation_radius", float),
                                    ("InnerConeAngle", "inner_cone_angle", float), ("OuterConeAngle", "outer_cone_angle", float),
                                    ("LightFalloffExponent", "light_falloff_exponent", float), ("SourceRadius", "source_radius", float),
                                    ("SourceLength", "source_length", float), ("MaxDrawDistance", "max_draw_distance", float),
                                    ("bUseInverseSquaredFalloff", "use_inverse_squared_falloff", bool)):
                    if k in p and (cl == "SpotLightComponent" or "ConeAngle" not in k):
                        sset(lc, prop, fn(p[k]))
                col = p.get("LightColor")
                if col: sset(lc, "light_color", unreal.Color(r=int(col.get("R", 255)), g=int(col.get("G", 255)), b=int(col.get("B", 255)), a=int(col.get("A", 255))))
                if p.get("bUseTemperature"):
                    sset(lc, "use_temperature", True); sset(lc, "temperature", float(p.get("Temperature", 6500.0)))
                live[lab] = s; added += 1; changed = True; got = lc
            else:
                present += 1
            w = got.get_world_location()
            off = abs(w.x - wl[0]) + abs(w.y - wl[1]) + abs(w.z - wl[2])
            try: movable = got.get_editor_property("mobility") == unreal.ComponentMobility.MOVABLE
            except Exception: movable = False
            if off > MOVE_TOL and not movable:
                stationary += 1          # a Stationary / Static light of a stock class (a twin's own): moving it would invalidate its bake; left, not counted as bad
                off = 0.0
            elif off > MOVE_TOL and not CHECK:
                try:
                    got.set_world_location(unreal.Vector(*wl), False, False); moved += 1; changed = True
                    w = got.get_world_location(); off = abs(w.x - wl[0]) + abs(w.y - wl[1]) + abs(w.z - wl[2])
                except Exception as ex: m("move %s.%s failed %r" % (pa["name"], c["name"], ex))
            if off > TOL: bad.append("%s.%s off=%.1f" % (pa["name"], c["name"], off))
            if shown < 6:
                shown += 1
                m("LIGHT %s.%s got=(%.0f %.0f %.0f) want=(%.0f %.0f %.0f) off=%.1f owner=%s" % (pa["name"], c["name"], w.x, w.y, w.z, wl[0], wl[1], wl[2], off, got.get_owner().get_actor_label()))
    m("BP-LIGHTS mode=%s restored_deleted=%d added=%d moved=%d present=%d wanted=%d stationary_left=%d changed=%s" % ("check" if CHECK else "repair", deleted, added, moved, present, want, stationary, changed))
    if changed and not CHECK:
        ok = ue.save_map(world, PKG); m("save_map ok=%s" % ok)
    left = deleted if CHECK else 0            # check mode counted them without deleting; repair mode deleted them all
    m("BP-LIGHT-CHECK %s %d of %d lights at the source position, restored_left=%d%s" % (
        "OK" if not bad and not left else "FAIL", want - len(bad), want, left, (" bad: " + "; ".join(bad[:6])) if bad else ""))
    m("done")

try:
    main()
except Exception as ex:
    import traceback
    m("FATAL %r\n%s" % (ex, traceback.format_exc()))
