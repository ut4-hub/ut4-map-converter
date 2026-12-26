import unreal
import sys as _sys, os as _os
_f = globals().get('__file__') or ''
for _p in (_os.environ.get('MAPPORT_SCRIPTS') or _os.environ.get('MAPPORT_WORK', ''), _os.path.dirname(_os.path.abspath(_f)) if _f else '', _os.path.dirname(_os.path.dirname(_os.path.abspath(_f))) if _f else ''):
    if _p and _p not in _sys.path: _sys.path.insert(0, _p)
import ue_compat as ue
SF=(__import__("os").environ.get("MAPPORT_WORK") or "/path/to/work-mapport") + "/door_rot_probe.txt"; open(SF,"w").close()
def m(s): open(SF,"a").write(str(s)+"\n")
world=ue.load_map("/Game/RecoveredMaps/FR-Horus_WIP03")
eas=ue.actors()
for a in eas.get_all_level_actors():
    if "TeamDoor" not in a.get_class().get_name(): continue
    l=a.get_actor_location(); r=a.get_actor_rotation()
    m("%s loc=(%.0f,%.0f,%.0f) yaw=%.2f pitch=%.2f roll=%.2f"%(a.get_actor_label(),l.x,l.y,l.z,r.yaw,r.pitch,r.roll))
m("done")
