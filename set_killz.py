import unreal, os
import sys as _sys, os as _os
_f = globals().get('__file__') or ''
for _p in (_os.environ.get('MAPPORT_SCRIPTS') or _os.environ.get('MAPPORT_WORK', ''), _os.path.dirname(_os.path.abspath(_f)) if _f else '', _os.path.dirname(_os.path.dirname(_os.path.abspath(_f))) if _f else ''):
    if _p and _p not in _sys.path: _sys.path.insert(0, _p)
import ue_compat as ue
PKG=os.environ.get("MAPPORT_OUTPKG","/Game/RecoveredMaps/FR-Horus_WIP03")
KZ=float(os.environ.get("MAPPORT_KILL_Z","-3000"))
SF=os.environ.get("MAPPORT_STATUS",(__import__("os").environ.get("MAPPORT_WORK") or "/path/to/work-mapport") + "/setkillz.txt"); open(SF,"w").close()
def m(s): open(SF,"a").write(str(s)+"\n"); unreal.log("SETKILLZ: "+str(s))
world=ue.load_map(PKG)
ws=world.get_world_settings()
old=ws.get_editor_property("kill_z")
ws.set_editor_property("kill_z", KZ)
m("KillZ %s -> %s" % (old, ws.get_editor_property("kill_z")))
ue.save_map(world, PKG)
m("done")
