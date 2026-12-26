"""Runtime-navgen leg for the UT4 map-reconstruction batch (UE5.8 UT editor, headless).

Headless tile generation is impossible (no editor tick; direct RecastNavMesh spawn
SIGSEGVs under null-RHI). Fallback that scales to the batch: mark the map's nav data
RuntimeGeneration = Dynamic so the GAME builds tiles at map load on the player's
machine (no bake, no GPU). The nav system auto-instantiates a UTRecastNavMesh when
a NavMeshBoundsVolume is present (build_navmesh.py leg); this pass flips it (and
any RecastNavMesh) to Dynamic + rebuild-at-runtime and re-saves the umap.
"""
import unreal, os
import sys as _sys, os as _os
_f = globals().get('__file__') or ''
for _p in (_os.environ.get('MAPPORT_SCRIPTS') or _os.environ.get('MAPPORT_WORK', ''), _os.path.dirname(_os.path.abspath(_f)) if _f else '', _os.path.dirname(_os.path.dirname(_os.path.abspath(_f))) if _f else ''):
    if _p and _p not in _sys.path: _sys.path.insert(0, _p)
import ue_compat as ue
PKG = os.environ.get("MAPPORT_OUTPKG", "/Game/RecoveredMaps/FR-Morbias")
SF = os.environ.get("MAPPORT_STATUS", (__import__("os").environ.get("MAPPORT_WORK") or "/path/to/work-mapport") + "/runtime_nav_status.txt")
open(SF, "w").close()
def m(s):
    with open(SF, "a") as f:
        f.write(str(s) + "\n"); f.flush()
    unreal.log("RTNAV: " + str(s))

world = ue.load_map(PKG)
eas = ue.actors()
actors = eas.get_all_level_actors()
m("loaded %s actors=%d" % (PKG, len(actors)))

nav = [a for a in actors if "RecastNavMesh" in a.get_class().get_name()]
m("nav data actors: %s" % [a.get_class().get_name() + ":" + a.get_actor_label() for a in nav])

changed = 0
for a in nav:
    props_set = []
    for prop, val in (("runtime_generation", unreal.RuntimeGenerationType.DYNAMIC),
                      ("force_rebuild_on_load", True),
                      ("auto_destroy_when_no_navigation", False)):
        try:
            a.set_editor_property(prop, val)
            props_set.append(prop)
        except Exception as ex:
            m("  %s: set %s failed: %r" % (a.get_actor_label(), prop, ex))
    if props_set:
        changed += 1
        m("  %s: set %s" % (a.get_actor_label(), props_set))

if not nav:
    m("NO nav data actor present - nothing to flip (need build_navmesh.py leg first)")

ok = ue.save_map(world, PKG)
m("save_map ok=%s changed=%d" % (ok, changed))

# verify: reload and re-read
world = ue.load_map(PKG)
actors = ue.actors().get_all_level_actors()
for a in actors:
    if "RecastNavMesh" in a.get_class().get_name():
        try:
            rg = a.get_editor_property("runtime_generation")
            fr = a.get_editor_property("force_rebuild_on_load")
            m("verify %s runtime_generation=%s force_rebuild_on_load=%s" % (a.get_actor_label(), rg, fr))
        except Exception as ex:
            m("verify read failed %r" % ex)
m("done")
