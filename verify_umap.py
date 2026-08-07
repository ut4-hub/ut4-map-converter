import unreal
OUT="/mnt/vms/work-mapport/verify_umap_out.txt"; open(OUT,"w").close()
def L(s):
    with open(OUT,"a") as f: f.write(str(s)+"\n")
w=unreal.EditorLoadingAndSavingUtils.load_map("/Game/RecoveredMaps/FR-Morbias")
eas=unreal.get_editor_subsystem(unreal.EditorActorSubsystem)
for a in eas.get_all_level_actors():
    cn=a.get_class().get_name(); lbl=a.get_actor_label()
    if cn=="BP_RallyPoint_C":
        try:
            ca=a.get_editor_property("ControlledActors")
            if ca: L("RALLY %s ControlledActors=%s"%(lbl,[x.get_actor_label() for x in ca]))
        except Exception as e: L("rally err %r"%e)
    if lbl in ("RESTORED_BP_TeamDeco_Chevrons10","RESTORED_PowerupBase_86"):
        for c in a.get_components_by_class(unreal.PointLightComponent):
            L("LIGHT %s I=%s"%(lbl,c.get_editor_property("intensity")))
L("DONE")
