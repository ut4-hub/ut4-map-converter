import unreal
import sys as _sys, os as _os
_f = globals().get('__file__') or ''
for _p in (_os.environ.get('MAPPORT_SCRIPTS') or _os.environ.get('MAPPORT_WORK', ''), _os.path.dirname(_os.path.abspath(_f)) if _f else '', _os.path.dirname(_os.path.dirname(_os.path.abspath(_f))) if _f else ''):
    if _p and _p not in _sys.path: _sys.path.insert(0, _p)
import ue_compat as ue
SF=(__import__("os").environ.get("MAPPORT_WORK") or "/path/to/work-mapport") + "/count_actors.txt"; open(SF,"w").close()
def m(s): open(SF,"a").write(str(s)+"\n")
world=ue.load_map("/Game/RecoveredMaps/FR-Horus_WIP03")
actors=ue.actors().get_all_level_actors()
m("actors=%d"%len(actors))
from collections import Counter
c=Counter(a.get_class().get_name() for a in actors)
for k,n in sorted(c.items()):
    if any(s in k for s in ("TeamDoor","LineUp","Landscape","FlagSpawner","Delivery","RallyPoint","StaticMeshActor","BlockingVolume","PlayerStart","UTPickup","WeaponBase","JumpPad","SupplyChest","NavMesh")):
        m("  %s=%d"%(k,n))
sm=unreal.load_object(None,"/Game/RecoveredMaps/FR-Horus_WIP03.LevelSummary")
m("summary screenshot=%s"%(sm.get_editor_property("screenshot") if sm else None))
m("done")
