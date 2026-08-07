import unreal
SF = "/mnt/vms/work-mapport/probe_enum2_status.txt"
open(SF, "w").close()
def m(s):
    with open(SF, "a") as f: f.write(str(s)+"\n"); f.flush()
world = unreal.EditorLoadingAndSavingUtils.load_map("/Game/RecoveredMaps/FR-Morbias")
eas = unreal.get_editor_subsystem(unreal.EditorActorSubsystem)
door = None
for a in eas.get_all_level_actors():
    if a.get_actor_label() == "RESTORED_BP_TeamDoor2":
        door = a
m("readback current MyTeam: %r" % (door.get_editor_property("MyTeam"),))
for val in ("NewEnumerator1", "E_TeamDeco::NewEnumerator1", b"\x01"):
    try:
        door.set_editor_property("MyTeam", val)
        m("SET OK with %r; readback=%r" % (val, door.get_editor_property("MyTeam")))
        break
    except Exception as ex:
        m("set %r failed: %r" % (val, str(ex)[:160]))
m("done")
