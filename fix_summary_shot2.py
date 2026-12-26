import unreal
import sys as _sys, os as _os
_f = globals().get('__file__') or ''
for _p in (_os.environ.get('MAPPORT_SCRIPTS') or _os.environ.get('MAPPORT_WORK', ''), _os.path.dirname(_os.path.abspath(_f)) if _f else '', _os.path.dirname(_os.path.dirname(_os.path.abspath(_f))) if _f else ''):
    if _p and _p not in _sys.path: _sys.path.insert(0, _p)
import ue_compat as ue
SF=(__import__("os").environ.get("MAPPORT_WORK") or "/path/to/work-mapport") + "/fix_summary_shot2.txt"; open(SF,"w").close()
def m(s): open(SF,"a").write(str(s)+"\n")
PKG="/Game/RecoveredMaps/FR-Horus_WIP03"
world=ue.load_map(PKG)
dst="/Game/RecoveredMaps/SS_FR_Horus_WIP03"
if not ue.assets.does_asset_exist(dst):
    ue.assets.duplicate_asset("/Game/Maps/FR-Horus/SSHorus",dst)
tex=unreal.load_asset(dst)
m("dup=%s"%(tex is not None))
obj=unreal.load_object(None,PKG+".LevelSummary")
obj.set_editor_property("screenshot",tex)
ok=ue.save_map(world,PKG)
m("save=%s"%ok); m("done")
