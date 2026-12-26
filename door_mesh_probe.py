import unreal
import sys as _sys, os as _os
_f = globals().get('__file__') or ''
for _p in (_os.environ.get('MAPPORT_SCRIPTS') or _os.environ.get('MAPPORT_WORK', ''), _os.path.dirname(_os.path.abspath(_f)) if _f else '', _os.path.dirname(_os.path.dirname(_os.path.abspath(_f))) if _f else ''):
    if _p and _p not in _sys.path: _sys.path.insert(0, _p)
import ue_compat as ue
SF=(__import__("os").environ.get("MAPPORT_WORK") or "/path/to/work-mapport") + "/door_mesh_probe.txt"; open(SF,"w").close()
def m(s): open(SF,"a").write(str(s)+"\n")
world=ue.load_map("/Game/RecoveredMaps/FR-Horus_WIP03")
eas=ue.actors()
for a in eas.get_all_level_actors():
    if "TeamDoor17" not in a.get_actor_label(): continue
    for c in a.get_components_by_class(unreal.ActorComponent):
        n=c.get_name()
        row="comp %s (%s)"%(n,c.get_class().get_name())
        try:
            sm=c.get_editor_property("static_mesh")
            row+=" mesh=%s"%(sm.get_path_name().split(".")[0] if sm else None)
        except Exception: pass
        try:
            rl=c.get_editor_property("relative_location"); row+=" rloc=(%.0f,%.0f,%.0f)"%(rl.x,rl.y,rl.z)
        except Exception: pass
        m(row)
m("done")
