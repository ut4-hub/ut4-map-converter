import unreal, traceback
OUT="/mnt/vms/work-mapport/fort_rally_out.txt"; open(OUT,"w").close()
def L(s):
    with open(OUT,"a") as f: f.write(str(s)+"\n")
try:
    for umap in ["/Game/RestrictedAssets/Maps/WIP/FR-Fort","/Game/RestrictedAssets/Maps/WIP/FR-MeltDown"]:
        unreal.EditorLoadingAndSavingUtils.load_map(umap)
        eas=unreal.get_editor_subsystem(unreal.EditorActorSubsystem)
        L("### %s"%umap)
        for a in eas.get_all_level_actors():
            if a.get_class().get_name()=="BP_RallyPoint_C":
                ca=a.get_editor_property("ControlledActors")
                if ca: L("  %s ControlledActors=%s"%(a.get_actor_label(),[(x.get_actor_label(),x.get_class().get_name()) for x in ca]))
    L("DONE")
except Exception: L("EXC "+traceback.format_exc())
