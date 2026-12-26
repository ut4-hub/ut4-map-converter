import unreal, os
import sys as _sys, os as _os
_f = globals().get('__file__') or ''
for _p in (_os.environ.get('MAPPORT_SCRIPTS') or _os.environ.get('MAPPORT_WORK', ''), _os.path.dirname(_os.path.abspath(_f)) if _f else '', _os.path.dirname(_os.path.dirname(_os.path.abspath(_f))) if _f else ''):
    if _p and _p not in _sys.path: _sys.path.insert(0, _p)
import ue_compat as ue
SF = os.environ.get("MAPPORT_STATUS", (__import__("os").environ.get("MAPPORT_WORK") or "/path/to/work-mapport") + "/loadtest_status.txt")
def mark(s):
    with open(SF,"a") as f: f.write(str(s)+"\n"); f.flush()
    unreal.log("LOADTEST: "+str(s))
open(SF,"w").close()
pkg = "/Game/RecoveredMaps/FR-Morbias"
mark("exists=%s" % ue.assets.does_asset_exist(pkg))
world = ue.load_map(pkg)
mark("load_map world=%s" % (world.get_name() if world else None))
eas = ue.actors()
actors = eas.get_all_level_actors()
mark("total_actors=%d" % len(actors))
import collections
c = collections.Counter(a.get_class().get_name() for a in actors)
for k,v in c.most_common():
    mark("  %d %s" % (v,k))
# count static mesh actors that actually have a mesh set
sm_with_mesh = 0
for a in actors:
    if isinstance(a, unreal.StaticMeshActor):
        m = a.static_mesh_component.static_mesh
        if m: sm_with_mesh += 1
mark("static_mesh_actors_with_mesh=%d" % sm_with_mesh)
mark("done")
