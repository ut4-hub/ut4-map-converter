import unreal, os
PKG = os.environ.get("MAPPORT_OUTPKG", "/Game/RecoveredMaps/FR-Morbias")
SF = os.environ.get("MAPPORT_STATUS", "/mnt/vms/work-mapport/destroy_status.txt")
open(SF, "w").close()
def m(s):
    with open(SF, "a") as f: f.write(str(s)+"\n"); f.flush()
world = unreal.EditorLoadingAndSavingUtils.load_map(PKG)
eas = unreal.get_editor_subsystem(unreal.EditorActorSubsystem)
n = 0
for a in list(eas.get_all_level_actors()):
    if a.get_actor_label().startswith("RESTORED_"):
        eas.destroy_actor(a); n += 1
m("destroyed %d RESTORED_ actors" % n)
m("save_map ok=%s" % unreal.EditorLoadingAndSavingUtils.save_map(world, PKG))
m("done")
