import unreal, traceback
OUT="/mnt/vms/work-mapport/introspect3_out.txt"
open(OUT,"w").close()
def L(s):
    with open(OUT,"a") as f: f.write(str(s)+"\n"); f.flush()
NAMES=["MyTeam","bStartsGameLocked","OpenOnceOnly","bRallyPointControlled","AlwaysOpenFromInside","PermissionsEnabled"]
def go(umap):
    w=unreal.EditorLoadingAndSavingUtils.load_map(umap)
    eas=unreal.get_editor_subsystem(unreal.EditorActorSubsystem)
    L("### %s"%umap)
    for a in eas.get_all_level_actors():
        if a.get_class().get_name()!="BP_TeamDoor_C": continue
        d={}
        for n in NAMES:
            try: d[n]=a.get_editor_property(n)
            except Exception: pass
        loc=a.get_actor_location()
        L("  %s (%.0f,%.0f,%.0f) %s"%(a.get_actor_label(),loc.x,loc.y,loc.z,d))
try:
    go("/Game/RestrictedAssets/Maps/WIP/FR-Fort")
    go("/Game/RestrictedAssets/Maps/WIP/FR-MeltDown")
    go("/Game/RestrictedAssets/Maps/Community/FR-Fort5")
    L("DONE")
except Exception: L("EXC "+traceback.format_exc())
