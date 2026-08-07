import unreal, traceback
SF = "/mnt/vms/work-mapport/save_status.txt"
def mark(s):
    with open(SF, "a") as f:
        f.write(s + "\n"); f.flush()
    unreal.log("STEP: " + s)
open(SF, "w").close()
mark("python-start")

world = unreal.EditorLoadingAndSavingUtils.new_blank_map(False)
mark("new_blank_map world=%s" % (world.get_name() if world else None))
eas = unreal.get_editor_subsystem(unreal.EditorActorSubsystem)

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
        mesh = unreal.EditorAssetLibrary.load_asset("/Engine/BasicShapes/Cube.Cube")
        comp = sma.static_mesh_component
        mark("got comp=%s" % (comp is not None))
        comp.set_static_mesh(mesh)
        mark("SET_MESH_OK")
    except Exception as e:
        mark("SET_MESH_EXC: %r" % e); mark(traceback.format_exc())

mark("about to save")
pkg = "/Game/RecoveredMaps/_probe"
try:
    ok = unreal.EditorLoadingAndSavingUtils.save_map(world, pkg)
    mark("save_map ok=%s" % ok)
    mark("exists=%s" % unreal.EditorAssetLibrary.does_asset_exist(pkg))
except Exception as e:
    mark("save EXC: %r" % e); mark(traceback.format_exc())
mark("python-end")
