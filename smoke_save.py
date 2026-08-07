import unreal, os

log = unreal.log

log("SMOKE: start")

# New blank map (in-memory), don't prompt to save existing
world = unreal.EditorLoadingAndSavingUtils.new_blank_map(False)
log("SMOKE: new_blank_map -> %s" % world)

# spawn an engine cube so the map is non-empty
cube = unreal.EditorAssetLibrary.load_asset("/Engine/BasicShapes/Cube.Cube")
log("SMOKE: loaded cube -> %s" % cube)
eas = unreal.get_editor_subsystem(unreal.EditorActorSubsystem)
actor = eas.spawn_actor_from_object(cube, unreal.Vector(0,0,0))
log("SMOKE: spawned actor -> %s" % actor)

pkg = "/Game/RecoveredMaps/_pytest"
ok = unreal.EditorLoadingAndSavingUtils.save_map(world, pkg)
log("SMOKE: save_map ok=%s pkg=%s" % (ok, pkg))
log("SMOKE: done")
