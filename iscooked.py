import unreal, os
import sys as _sys, os as _os
_f = globals().get('__file__') or ''
for _p in (_os.environ.get('MAPPORT_SCRIPTS') or _os.environ.get('MAPPORT_WORK', ''), _os.path.dirname(_os.path.abspath(_f)) if _f else '', _os.path.dirname(_os.path.dirname(_os.path.abspath(_f))) if _f else ''):
    if _p and _p not in _sys.path: _sys.path.insert(0, _p)
import ue_compat as ue
SF = os.environ.get("MAPPORT_STATUS", (__import__("os").environ.get("MAPPORT_WORK") or "/path/to/work-mapport") + "/iscooked_status.txt")
def mark(s):
    with open(SF,"a") as f: f.write(str(s)+"\n"); f.flush()
open(SF,"w").close()
ar = unreal.AssetRegistryHelpers.get_asset_registry()
ar.scan_paths_synchronous(["/Game/RecoveredMaps"], force_rescan=True)
ad = ar.get_asset_by_object_path("/Game/RecoveredMaps/FR-Morbias.FR-Morbias")
v = ad.is_cooked
mark("recovered FR-Morbias  is_cooked = %s" % (v() if callable(v) else v))
# sanity: a known-uncooked stock map from project content
ar.scan_paths_synchronous(["/Game/StarterContent/Maps"], force_rescan=True)
sd = ar.get_asset_by_object_path("/Game/StarterContent/Maps/StarterMap.StarterMap")
if sd and sd.is_valid():
    sv = sd.is_cooked
    mark("stock StarterMap        is_cooked = %s" % (sv() if callable(sv) else sv))
mark("done")
