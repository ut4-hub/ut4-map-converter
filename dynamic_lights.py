"""Lighting leg for the UT4 map-reconstruction batch.

The reconstructed maps have NO baked lighting (GPU Lightmass is a dead-end for this
headless/batch path), so STATIC/STATIONARY lights render black. Fix: set every
imported light to MOVABLE mobility so it lights in real time via Lumen with no bake.
Also adds one MOVABLE SkyLight for ambient fill so surfaces are never fully black.

Loads MAPPORT_OUTPKG, mutates lights in place, re-saves the same uncooked umap.
Verify: reload -> every light component mobility == Movable.
"""
import unreal, os
import sys as _sys, os as _os
_f = globals().get('__file__') or ''
for _p in (_os.environ.get('MAPPORT_SCRIPTS') or _os.environ.get('MAPPORT_WORK', ''), _os.path.dirname(_os.path.abspath(_f)) if _f else '', _os.path.dirname(_os.path.dirname(_os.path.abspath(_f))) if _f else ''):
    if _p and _p not in _sys.path: _sys.path.insert(0, _p)
import ue_compat as ue
PKG = os.environ.get("MAPPORT_OUTPKG", "/Game/RecoveredMaps/FR-Morbias")
SF = os.environ.get("MAPPORT_STATUS", (__import__("os").environ.get("MAPPORT_WORK") or "/path/to/work-mapport") + "/dynlights_status.txt")
open(SF, "w").close()
def m(s):
    with open(SF, "a") as f:
        f.write(str(s) + "\n"); f.flush()
    unreal.log("DYNLIGHT: " + str(s))

MOV = unreal.ComponentMobility.MOVABLE
world = ue.load_map(PKG)
eas = ue.actors()
actors = eas.get_all_level_actors()
m("loaded %s actors=%d" % (PKG, len(actors)))

def set_light_movable(actor):
    n = 0
    # actor-level (sets root component mobility)
    try:
        actor.set_mobility(MOV); n += 1
    except Exception:
        pass
    # every light component under the actor
    for comp in actor.get_components_by_class(unreal.LightComponentBase):
        try:
            comp.set_editor_property("mobility", MOV); n += 1
        except Exception:
            try:
                comp.set_mobility(MOV); n += 1
            except Exception:
                pass
    return n

light_actor_classes = ("Light",)  # matched loosely below
light_actors = []
for a in actors:
    comps = a.get_components_by_class(unreal.LightComponentBase)
    if comps:
        light_actors.append((a, comps))

m("light actors found=%d" % len(light_actors))
changed = 0
by_class = {}
for a, comps in light_actors:
    set_light_movable(a)
    cls = a.get_class().get_name()
    by_class[cls] = by_class.get(cls, 0) + 1
    changed += 1
m("set movable on %d light actors: %s" % (changed, by_class))

# add a MOVABLE SkyLight for ambient fill if none present
has_sky = any(a.get_class().get_name() == "SkyLight" for a, _ in light_actors)
if not has_sky:
    try:
        sky = eas.spawn_actor_from_class(unreal.SkyLight, unreal.Vector(0, 0, 2000), unreal.Rotator(0, 0, 0))
        skc = sky.get_editor_property("light_component")
        skc.set_editor_property("mobility", MOV)
        try: skc.set_editor_property("intensity", 1.0)
        except Exception: pass
        try: skc.set_editor_property("real_time_capture", True)
        except Exception: pass
        try:
            skc.set_editor_property("lower_hemisphere_is_black", False)
            skc.set_editor_property("lower_hemisphere_color", unreal.LinearColor(0.15, 0.15, 0.18, 1.0))
        except Exception: pass
        sky.set_actor_label("DynamicSkyLight")
        m("added MOVABLE SkyLight ambient fill")
    except Exception as ex:
        m("skylight add failed %r" % ex)
else:
    m("SkyLight already present; left in place (set movable)")

ok = ue.save_map(world, PKG)
m("save_map ok=%s" % ok)
m("done")
