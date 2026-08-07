import unreal
SF="/mnt/vms/work-mapport/door_comp_probe.txt"; open(SF,"w").close()
def m(s): open(SF,"a").write(str(s)+"\n")
world=unreal.EditorLoadingAndSavingUtils.load_map("/Game/RecoveredMaps/FR-Horus_WIP03")
eas=unreal.get_editor_subsystem(unreal.EditorActorSubsystem)
for a in eas.get_all_level_actors():
    if "TeamDoor" not in a.get_class().get_name(): continue
    for c in a.get_components_by_class(unreal.StaticMeshComponent):
        sm=c.get_editor_property("static_mesh")
        prof="?"
        try: prof=str(c.get_collision_profile_name())
        except Exception: pass
        ce="?"
        try: ce=str(c.get_editor_property("collision_enabled"))
        except Exception: pass
        m("%s %s mesh=%s profile=%s enabled=%s"%(a.get_actor_label(),c.get_name(),
            sm.get_path_name().split(".")[0] if sm else None,prof,ce))
    break
m("done")
