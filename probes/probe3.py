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

world = ue.new_blank_map(False)
mark("new_blank_map world=%s" % (world.get_name() if world else None))
eas = ue.actors()

def try_spawn(label, cls, loc=(0,0,0)):
    try:
        a = eas.spawn_actor_from_class(cls, unreal.Vector(*loc), unreal.Rotator(0,0,0))
        mark("SPAWN_OK %s -> %s" % (label, a.get_name() if a else None))
        return a
    except Exception as e:
        mark("SPAWN_EXC %s: %r" % (label, e)); mark(traceback.format_exc()); return None

mark("about to spawn empty Actor")
try_spawn("Actor", unreal.Actor, (0,0,0))
mark("about to spawn PointLight")
try_spawn("PointLight", unreal.PointLight, (0,0,50))
mark("about to spawn empty StaticMeshActor")
sma = try_spawn("StaticMeshActor", unreal.StaticMeshActor, (0,0,100))
mark("about to spawn PlayerStart")
try_spawn("PlayerStart", unreal.PlayerStart, (0,0,150))

# now try to set a mesh on the static mesh actor (deferred component)
if sma:
    try:
        mesh = ue.assets.load_asset("/Engine/BasicShapes/Cube.Cube")
        comp = sma.static_mesh_component
        mark("got comp=%s" % (comp is not None))
        comp.set_static_mesh(mesh)
        mark("SET_MESH_OK")
    except Exception as e:
        mark("SET_MESH_EXC: %r" % e); mark(traceback.format_exc())

mark("about to save")
pkg = "/Game/RecoveredMaps/_probe"
try:
    ok = ue.save_map(world, pkg)
    mark("save_map ok=%s" % ok)
    mark("exists=%s" % ue.assets.does_asset_exist(pkg))
except Exception as e:
    mark("save EXC: %r" % e); mark(traceback.format_exc())
mark("python-end")
