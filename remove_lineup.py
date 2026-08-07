"""Remove LineUpZone actors: their camera/stage spots are per-instance-edited in
the source map, which the dump cannot restore; class-default spots put the intro
camera and staged pawns at/below floor level (below-map camera + spawn bounce)."""
import unreal, os
PKG = os.environ.get("MAPPORT_OUTPKG", "/Game/RecoveredMaps/FR-Morbias")
SF = os.environ.get("MAPPORT_STATUS", "/mnt/vms/work-mapport/remove_lineup_status.txt")
open(SF, "w").close()
def m(s):
    with open(SF, "a") as f: f.write(str(s)+"\n"); f.flush()
    unreal.log("LINEUP: " + str(s))
world = unreal.EditorLoadingAndSavingUtils.load_map(PKG)
eas = unreal.get_editor_subsystem(unreal.EditorActorSubsystem)
n = 0
for a in list(eas.get_all_level_actors()):
    if a.get_class().get_name().startswith("LineUpZone"):
        m("removing %s (%s)" % (a.get_actor_label(), a.get_class().get_name()))
        eas.destroy_actor(a); n += 1
m("removed=%d" % n)
m("save_map ok=%s" % unreal.EditorLoadingAndSavingUtils.save_map(world, PKG))
m("done")
