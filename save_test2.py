import unreal, traceback

SF = "/mnt/vms/work-mapport/save_status.txt"
def mark(s):
    with open(SF, "a") as f:
        f.write(s + "\n"); f.flush()
    unreal.log("STEP: " + s)

open(SF, "w").close()
mark("python-start")

pkg = "/Game/RecoveredMaps/_savetest"

# new_blank_map: in-memory world, no level-editor UI needed
try:
    world = unreal.EditorLoadingAndSavingUtils.new_blank_map(False)
    mark("new_blank_map world=%s" % (world.get_name() if world else None))
except Exception as e:
    mark("new_blank_map EXC: %r" % e); mark(traceback.format_exc()); raise

eas = unreal.get_editor_subsystem(unreal.EditorActorSubsystem)
try:
    cube = unreal.EditorAssetLibrary.load_asset("/Engine/BasicShapes/Cube.Cube")
    mark("loaded cube=%s" % (cube is not None))
    a = eas.spawn_actor_from_object(cube, unreal.Vector(0,0,100))
    mark("spawned via eas actor=%s" % (a.get_name() if a else None))
except Exception as e:
    mark("spawn eas EXC: %r" % e); mark(traceback.format_exc())

# save_map(world, package)
try:
    ok = unreal.EditorLoadingAndSavingUtils.save_map(world, pkg)
    mark("save_map ok=%s" % ok)
except Exception as e:
    mark("save_map EXC: %r" % e); mark(traceback.format_exc())

try:
    mark("does_asset_exist=%s" % unreal.EditorAssetLibrary.does_asset_exist(pkg))
except Exception as e:
    mark("exist EXC: %r" % e)

mark("python-end")
