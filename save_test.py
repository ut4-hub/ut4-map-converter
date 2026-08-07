import unreal, traceback

SF = "/mnt/vms/work-mapport/save_status.txt"
def mark(s):
    with open(SF, "a") as f:
        f.write(s + "\n")
        f.flush()
    unreal.log("STEP: " + s)

open(SF, "w").close()
mark("python-start")

les = unreal.get_editor_subsystem(unreal.LevelEditorSubsystem)
eas = unreal.get_editor_subsystem(unreal.EditorActorSubsystem)
mark("subsystems les=%s eas=%s" % (les is not None, eas is not None))

pkg = "/Game/RecoveredMaps/_savetest"

# Approach A: LevelEditorSubsystem.new_level (creates + opens a new empty level asset)
try:
    ok = les.new_level(pkg)
    mark("new_level ok=%s" % ok)
except Exception as e:
    mark("new_level EXC: %r" % e)
    mark(traceback.format_exc())

# spawn an engine cube
try:
    cube = unreal.EditorAssetLibrary.load_asset("/Engine/BasicShapes/Cube.Cube")
    mark("loaded cube=%s" % (cube is not None))
    a = eas.spawn_actor_from_object(cube, unreal.Vector(0,0,100))
    mark("spawned actor=%s" % (a is not None))
except Exception as e:
    mark("spawn EXC: %r" % e)
    mark(traceback.format_exc())

# save via LevelEditorSubsystem
try:
    ok = les.save_current_level()
    mark("save_current_level ok=%s" % ok)
except Exception as e:
    mark("save EXC: %r" % e)
    mark(traceback.format_exc())

# confirm the package exists on disk
try:
    exists = unreal.EditorAssetLibrary.does_asset_exist(pkg)
    mark("does_asset_exist(%s)=%s" % (pkg, exists))
except Exception as e:
    mark("exist EXC: %r" % e)

mark("python-end")
