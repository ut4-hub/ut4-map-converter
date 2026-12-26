import unreal, os, json
import sys as _sys, os as _os
_f = globals().get('__file__') or ''
for _p in (_os.environ.get('MAPPORT_SCRIPTS') or _os.environ.get('MAPPORT_WORK', ''), _os.path.dirname(_os.path.abspath(_f)) if _f else '', _os.path.dirname(_os.path.dirname(_os.path.abspath(_f))) if _f else ''):
    if _p and _p not in _sys.path: _sys.path.insert(0, _p)
import ue_compat as ue
SF=(__import__("os").environ.get("MAPPORT_WORK") or "/path/to/work-mapport") + "/fix_summary_shot.txt"; open(SF,"w").close()
def m(s): open(SF,"a").write(str(s)+"\n"); unreal.log("SUMSHOT: "+str(s))
PKG="/Game/RecoveredMaps/FR-Horus_WIP03"
world=ue.load_map(PKG)
obj=unreal.load_object(None,PKG+".LevelSummary")
m("summary=%s"%obj)
if obj:
    try: m("current screenshot=%s"%obj.get_editor_property("screenshot"))
    except Exception as e: m("get err %r"%e)
    tex=unreal.load_asset("/Game/Maps/FR-Horus/SSHorus")
    m("SSHorus loaded=%s"%(tex is not None))
    if tex:
        obj.set_editor_property("screenshot",tex)
        try: obj.set_editor_property("description","WIP")
        except Exception: pass
        ok=ue.save_map(world,PKG)
        m("set + save_map=%s"%ok)
m("done")
