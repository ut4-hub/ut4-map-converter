import unreal
SF="/mnt/vms/work-mapport/save_ss.txt"; open(SF,"w").close()
def m(s): open(SF,"a").write(str(s)+"\n")
dst="/Game/RecoveredMaps/SS_FR_Horus_WIP03"
if not unreal.EditorAssetLibrary.does_asset_exist(dst):
    unreal.EditorAssetLibrary.duplicate_asset("/Game/Maps/FR-Horus/SSHorus",dst)
ok=unreal.EditorAssetLibrary.save_asset(dst)
m("saved=%s"%ok); m("done")
