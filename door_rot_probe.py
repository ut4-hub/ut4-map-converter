import unreal
SF="/mnt/vms/work-mapport/door_rot_probe.txt"; open(SF,"w").close()
def m(s): open(SF,"a").write(str(s)+"\n")
world=unreal.EditorLoadingAndSavingUtils.load_map("/Game/RecoveredMaps/FR-Horus_WIP03")
eas=unreal.get_editor_subsystem(unreal.EditorActorSubsystem)
for a in eas.get_all_level_actors():
    if "TeamDoor" not in a.get_class().get_name(): continue
    l=a.get_actor_location(); r=a.get_actor_rotation()
    m("%s loc=(%.0f,%.0f,%.0f) yaw=%.2f pitch=%.2f roll=%.2f"%(a.get_actor_label(),l.x,l.y,l.z,r.yaw,r.pitch,r.roll))
m("done")
