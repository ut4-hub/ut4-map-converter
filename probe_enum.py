import unreal, os
SF = "/mnt/vms/work-mapport/probe_enum_status.txt"
open(SF, "w").close()
def m(s):
    with open(SF, "a") as f: f.write(str(s)+"\n"); f.flush()
et = getattr(unreal, "E_TeamDeco", None)
m("E_TeamDeco exposed: %s" % (et is not None))
if et:
    m("members: %s" % [x for x in dir(et) if not x.startswith("_")])
    try:
        m("call with 1: %r" % et(1))
    except Exception as ex:
        m("call err %r" % ex)
# also test setting on a spawned door
world = unreal.EditorLoadingAndSavingUtils.load_map("/Game/RecoveredMaps/FR-Morbias")
eas = unreal.get_editor_subsystem(unreal.EditorActorSubsystem)
for a in eas.get_all_level_actors():
    if a.get_actor_label() == "RESTORED_BP_TeamDoor2":
        for name in ("MyTeam", "my_team"):
            for val in ([et(1)] if et else []) + [1]:
                try:
                    a.set_editor_property(name, val)
                    m("SET OK %s = %r; readback=%r" % (name, val, a.get_editor_property(name)))
                    raise SystemExit
                except SystemExit:
                    raise
                except Exception as ex:
                    m("set %s %r failed: %r" % (name, val, ex))
m("done")
