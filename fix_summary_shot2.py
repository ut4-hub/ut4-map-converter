import unreal
SF="/mnt/vms/work-mapport/fix_summary_shot2.txt"; open(SF,"w").close()
def m(s): open(SF,"a").write(str(s)+"\n")
PKG="/Game/RecoveredMaps/FR-Horus_WIP03"
world=unreal.EditorLoadingAndSavingUtils.load_map(PKG)
dst="/Game/RecoveredMaps/SS_FR_Horus_WIP03"
if not unreal.EditorAssetLibrary.does_asset_exist(dst):
    unreal.EditorAssetLibrary.duplicate_asset("/Game/Maps/FR-Horus/SSHorus",dst)
tex=unreal.load_asset(dst)
m("dup=%s"%(tex is not None))
obj=unreal.load_object(None,PKG+".LevelSummary")
obj.set_editor_property("screenshot",tex)
ok=unreal.EditorLoadingAndSavingUtils.save_map(world,PKG)
m("save=%s"%ok); m("done")
