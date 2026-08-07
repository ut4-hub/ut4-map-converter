"""Set an override material on the world-BSP collision actor's mesh component
(the rebuilt mesh has no material slots, so asset-level set_material cannot bind;
a component override always renders). Generic: MAPPORT_OUTPKG + MAPPORT_BSP_MATERIAL."""
import unreal, os
PKG = os.environ.get("MAPPORT_OUTPKG", "/Game/RecoveredMaps/FR-Morbias")
MAT = os.environ.get("MAPPORT_BSP_MATERIAL",
                     "/Game/RestrictedAssets/Environments/Liandri/Materials/M_ConcreteWall_Medium")
SF = os.environ.get("MAPPORT_STATUS", "/mnt/vms/work-mapport/bsp_override_status.txt")
open(SF, "w").close()
def m(s):
    with open(SF, "a") as f: f.write(str(s)+"\n"); f.flush()
    unreal.log("BSPOVR: " + str(s))
mat = unreal.load_asset(MAT)
world = unreal.EditorLoadingAndSavingUtils.load_map(PKG)
eas = unreal.get_editor_subsystem(unreal.EditorActorSubsystem)
n = 0
for a in eas.get_all_level_actors():
    if a.get_actor_label() == "COLLISION_WorldBSP":
        for c in a.get_components_by_class(unreal.StaticMeshComponent):
            c.set_material(0, mat)
            n += 1
            m("override set on %s.%s" % (a.get_actor_label(), c.get_name()))
m("components overridden=%d" % n)
m("save_map ok=%s" % unreal.EditorLoadingAndSavingUtils.save_map(world, PKG))
m("done")
