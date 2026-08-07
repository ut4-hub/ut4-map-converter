import unreal, os
PKG = "/Game/RecoveredMaps/FR-Morbias"
SF = "/mnt/vms/work-mapport/rmcam_status.txt"
open(SF, "w").close()
def m(s):
    with open(SF, "a") as f: f.write(str(s)+"\n"); f.flush()
world = unreal.EditorLoadingAndSavingUtils.load_map(PKG)
eas = unreal.get_editor_subsystem(unreal.EditorActorSubsystem)
n = 0
for a in list(eas.get_all_level_actors()):
    if a.get_class().get_name() == "UTSpectatorCamera":
        eas.destroy_actor(a); n += 1
try:
    ws = unreal.EditorLevelLibrary.get_editor_world().get_world_settings()
    ws.set_editor_property("loading_camera_location", unreal.Vector(0, 0, 0))
except Exception as ex:
    m("ws reset err %r" % ex)
m("removed bad cameras=%d" % n)
m("save_map ok=%s" % unreal.EditorLoadingAndSavingUtils.save_map(world, PKG))
m("done")
