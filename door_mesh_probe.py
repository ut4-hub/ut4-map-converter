import unreal
SF="/mnt/vms/work-mapport/door_mesh_probe.txt"; open(SF,"w").close()
def m(s): open(SF,"a").write(str(s)+"\n")
world=unreal.EditorLoadingAndSavingUtils.load_map("/Game/RecoveredMaps/FR-Horus_WIP03")
eas=unreal.get_editor_subsystem(unreal.EditorActorSubsystem)
for a in eas.get_all_level_actors():
    if "TeamDoor17" not in a.get_actor_label(): continue
    for c in a.get_components_by_class(unreal.ActorComponent):
        n=c.get_name()
        row="comp %s (%s)"%(n,c.get_class().get_name())
        try:
            sm=c.get_editor_property("static_mesh")
            row+=" mesh=%s"%(sm.get_path_name().split(".")[0] if sm else None)
        except Exception: pass
        try:
            rl=c.get_editor_property("relative_location"); row+=" rloc=(%.0f,%.0f,%.0f)"%(rl.x,rl.y,rl.z)
        except Exception: pass
        m(row)
m("done")
