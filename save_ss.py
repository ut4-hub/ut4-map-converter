import unreal
import sys as _sys, os as _os
_f = globals().get('__file__') or ''
for _p in (_os.environ.get('MAPPORT_SCRIPTS') or _os.environ.get('MAPPORT_WORK', ''), _os.path.dirname(_os.path.abspath(_f)) if _f else '', _os.path.dirname(_os.path.dirname(_os.path.abspath(_f))) if _f else ''):
    if _p and _p not in _sys.path: _sys.path.insert(0, _p)
import ue_compat as ue
SF=(__import__("os").environ.get("MAPPORT_WORK") or "/path/to/work-mapport") + "/save_ss.txt"; open(SF,"w").close()
def m(s): open(SF,"a").write(str(s)+"\n")
dst="/Game/RecoveredMaps/SS_FR_Horus_WIP03"
if not ue.assets.does_asset_exist(dst):
    ue.assets.duplicate_asset("/Game/Maps/FR-Horus/SSHorus",dst)
ok=ue.assets.save_asset(dst)
m("saved=%s"%ok); m("done")
