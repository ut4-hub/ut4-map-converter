import unreal
SF="/mnt/vms/work-mapport/count_actors.txt"; open(SF,"w").close()
def m(s): open(SF,"a").write(str(s)+"\n")
world=unreal.EditorLoadingAndSavingUtils.load_map("/Game/RecoveredMaps/FR-Horus_WIP03")
actors=unreal.get_editor_subsystem(unreal.EditorActorSubsystem).get_all_level_actors()
m("actors=%d"%len(actors))
from collections import Counter
c=Counter(a.get_class().get_name() for a in actors)
for k,n in sorted(c.items()):
    if any(s in k for s in ("TeamDoor","LineUp","Landscape","FlagSpawner","Delivery","RallyPoint","StaticMeshActor","BlockingVolume","PlayerStart","UTPickup","WeaponBase","JumpPad","SupplyChest","NavMesh")):
        m("  %s=%d"%(k,n))
sm=unreal.load_object(None,"/Game/RecoveredMaps/FR-Horus_WIP03.LevelSummary")
m("summary screenshot=%s"%(sm.get_editor_property("screenshot") if sm else None))
m("done")
