"""Apply the proven collision config (BlockAll + QUERY_AND_PHYSICS, exactly as the
original working COLLISION_WorldBSP actor had) to the split per-material shell
actors, and verify each mesh's body setup + collision flags."""
import unreal, os
import sys as _sys, os as _os
_f = globals().get('__file__') or ''
for _p in (_os.environ.get('MAPPORT_SCRIPTS') or _os.environ.get('MAPPORT_WORK', ''), _os.path.dirname(_os.path.abspath(_f)) if _f else '', _os.path.dirname(_os.path.dirname(_os.path.abspath(_f))) if _f else ''):
    if _p and _p not in _sys.path: _sys.path.insert(0, _p)
import ue_compat as ue
PKG = os.environ.get("MAPPORT_OUTPKG", "/Game/RecoveredMaps/FR-Morbias")
SF = os.environ.get("MAPPORT_STATUS", (__import__("os").environ.get("MAPPORT_WORK") or "/path/to/work-mapport") + "/fix_bcoll_status.txt")
open(SF, "w").close()
def m(s):
    with open(SF, "a") as f: f.write(str(s)+"\n"); f.flush()
    unreal.log("BCOLL: " + str(s))
world = ue.load_map(PKG)
eas = ue.actors()
n = 0
for a in eas.get_all_level_actors():
    lab = a.get_actor_label()
    if not (lab.startswith("COLLISION_BSP_") or lab == "COLLISION_BlockingVolumes"):
        continue
    for c in a.get_components_by_class(unreal.StaticMeshComponent):
        before = c.get_collision_profile_name()
        c.set_collision_profile_name("BlockAll")
        c.set_collision_enabled(unreal.CollisionEnabled.QUERY_AND_PHYSICS)
        sm = c.get_editor_property("static_mesh")
        bs = sm.get_editor_property("body_setup") if sm else None
        flag = bs.get_editor_property("collision_trace_flag") if bs else None
        m("%s: profile %s -> BlockAll, trace_flag=%s" % (lab, before, flag))
        n += 1
m("configured=%d" % n)
m("save_map ok=%s" % ue.save_map(world, PKG))
m("done")
