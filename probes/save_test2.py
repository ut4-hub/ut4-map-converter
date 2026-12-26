import unreal, traceback
import sys as _sys, os as _os
_f = globals().get('__file__') or ''
for _p in (_os.environ.get('MAPPORT_SCRIPTS') or _os.environ.get('MAPPORT_WORK', ''), _os.path.dirname(_os.path.abspath(_f)) if _f else '', _os.path.dirname(_os.path.dirname(_os.path.abspath(_f))) if _f else ''):
    if _p and _p not in _sys.path: _sys.path.insert(0, _p)
import ue_compat as ue

SF = (__import__("os").environ.get("MAPPORT_WORK") or "/path/to/work-mapport") + "/save_status.txt"
def mark(s):
    with open(SF, "a") as f:
        f.write(s + "\n"); f.flush()
    unreal.log("STEP: " + s)

open(SF, "w").close()
mark("python-start")

pkg = "/Game/RecoveredMaps/_savetest"

# new_blank_map: in-memory world, no level-editor UI needed
try:
    world = ue.new_blank_map(False)
    mark("new_blank_map world=%s" % (world.get_name() if world else None))
except Exception as e:
    mark("new_blank_map EXC: %r" % e); mark(traceback.format_exc()); raise

eas = ue.actors()
try:
    cube = ue.assets.load_asset("/Engine/BasicShapes/Cube.Cube")
    mark("loaded cube=%s" % (cube is not None))
    a = eas.spawn_actor_from_object(cube, unreal.Vector(0,0,100))
    mark("spawned via eas actor=%s" % (a.get_name() if a else None))
except Exception as e:
    mark("spawn eas EXC: %r" % e); mark(traceback.format_exc())

# save_map(world, package)
try:
    ok = ue.save_map(world, pkg)
    mark("save_map ok=%s" % ok)
except Exception as e:
    mark("save_map EXC: %r" % e); mark(traceback.format_exc())

try:
    mark("does_asset_exist=%s" % ue.assets.does_asset_exist(pkg))
except Exception as e:
    mark("exist EXC: %r" % e)

mark("python-end")
