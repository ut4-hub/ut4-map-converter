import unreal, os
import sys as _sys, os as _os
_f = globals().get('__file__') or ''
for _p in (_os.environ.get('MAPPORT_SCRIPTS') or _os.environ.get('MAPPORT_WORK', ''), _os.path.dirname(_os.path.abspath(_f)) if _f else '', _os.path.dirname(_os.path.dirname(_os.path.abspath(_f))) if _f else ''):
    if _p and _p not in _sys.path: _sys.path.insert(0, _p)
import ue_compat as ue
PKG = "/Game/RecoveredMaps/FR-Morbias"
SF = (__import__("os").environ.get("MAPPORT_WORK") or "/path/to/work-mapport") + "/rmcam_status.txt"
open(SF, "w").close()
def m(s):
    with open(SF, "a") as f: f.write(str(s)+"\n"); f.flush()
world = ue.load_map(PKG)
eas = ue.actors()
n = 0
for a in list(eas.get_all_level_actors()):
    if a.get_class().get_name() == "UTSpectatorCamera":
        eas.destroy_actor(a); n += 1
try:
    ws = ue.editor_world().get_world_settings()
    ws.set_editor_property("loading_camera_location", unreal.Vector(0, 0, 0))
except Exception as ex:
    m("ws reset err %r" % ex)
m("removed bad cameras=%d" % n)
m("save_map ok=%s" % ue.save_map(world, PKG))
m("done")
