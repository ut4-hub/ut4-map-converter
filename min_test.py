import unreal
unreal.log("SMOKE: hello from python")
unreal.log("SMOKE: has EditorActorSubsystem=%s" % (unreal.get_editor_subsystem(unreal.EditorActorSubsystem) is not None))
unreal.log("SMOKE: has LevelEditorSubsystem=%s" % (unreal.get_editor_subsystem(unreal.LevelEditorSubsystem) is not None))
unreal.log("SMOKE: end")
