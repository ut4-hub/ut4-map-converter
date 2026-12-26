import unreal, collections
import sys as _sys, os as _os
_f = globals().get('__file__') or ''
for _p in (_os.environ.get('MAPPORT_SCRIPTS') or _os.environ.get('MAPPORT_WORK', ''), _os.path.dirname(_os.path.abspath(_f)) if _f else '', _os.path.dirname(_os.path.dirname(_os.path.abspath(_f))) if _f else ''):
    if _p and _p not in _sys.path: _sys.path.insert(0, _p)
import ue_compat as ue
SF = (__import__("os").environ.get("MAPPORT_WORK") or "/path/to/work-mapport") + "/finalverify.txt"
open(SF, "w").close()
def m(s):
    with open(SF, "a") as f:
        f.write(str(s) + "\n"); f.flush()
    unreal.log("FINAL: " + str(s))

ar = unreal.AssetRegistryHelpers.get_asset_registry()
ar.scan_paths_synchronous(["/Game/RecoveredMaps"], force_rescan=True)
for obj in ["/Game/RecoveredMaps/FR-Morbias.FR-Morbias",
            "/Game/RecoveredMaps/SM_FR_Morbias_Collision.SM_FR_Morbias_Collision",
            "/Game/RecoveredMaps/SM_FR_Morbias_BlockingVols.SM_FR_Morbias_BlockingVols"]:
    ad = ar.get_asset_by_object_path(obj)
    if ad and ad.is_valid():
        v = ad.is_cooked
        m("%s  exists=True is_cooked=%s class=%s" % (obj.split('.')[-1], (v() if callable(v) else v), ad.asset_class_path.asset_name))
    else:
        m("%s  MISSING" % obj)

ue.load_map("/Game/RecoveredMaps/FR-Morbias")
actors = ue.actors().get_all_level_actors()
byc = collections.Counter(a.get_class().get_name() for a in actors)
m("total actors=%d  breakdown=%s" % (len(actors), dict(byc)))
coll = [a.get_actor_label() for a in actors if a.get_actor_label().startswith("COLLISION_")]
m("collision actors=%s" % coll)
m("done")
