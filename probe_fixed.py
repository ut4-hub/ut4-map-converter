import unreal
SF="/mnt/vms/work-mapport/probe_fixed.txt"; open(SF,"w").close()
def m(s):
    with open(SF,"a") as f: f.write(str(s)+"\n")
world = unreal.EditorLoadingAndSavingUtils.load_map("/Game/RecoveredMaps/FR-Horus_WIP03")
eas = unreal.get_editor_subsystem(unreal.EditorActorSubsystem)
import re
want=re.compile(r"HorusObelisk|HorusBuilding|Horus_Pillar|HorusFountain|HorusStall|HorusEye")
for a in eas.get_all_level_actors():
    if not want.search(a.get_actor_label()): continue
    for c in a.get_components_by_class(unreal.StaticMeshComponent):
        mats=[(c.get_material(i).get_path_name().split(".")[0].rsplit("/",1)[-1] if c.get_material(i) else "None") for i in range(c.get_num_materials())]
        m("%-24s %s" % (a.get_actor_label()[:24], ",".join(mats)))
m("done")
