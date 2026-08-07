import unreal, os, json
SF="/mnt/vms/work-mapport/fix_summary_shot.txt"; open(SF,"w").close()
def m(s): open(SF,"a").write(str(s)+"\n"); unreal.log("SUMSHOT: "+str(s))
PKG="/Game/RecoveredMaps/FR-Horus_WIP03"
world=unreal.EditorLoadingAndSavingUtils.load_map(PKG)
obj=unreal.load_object(None,PKG+".LevelSummary")
m("summary=%s"%obj)
if obj:
    try: m("current screenshot=%s"%obj.get_editor_property("screenshot"))
    except Exception as e: m("get err %r"%e)
    tex=unreal.load_asset("/Game/Maps/FR-Horus/SSHorus")
    m("SSHorus loaded=%s"%(tex is not None))
    if tex:
        obj.set_editor_property("screenshot",tex)
        try: obj.set_editor_property("description","WIP")
        except Exception: pass
        ok=unreal.EditorLoadingAndSavingUtils.save_map(world,PKG)
        m("set + save_map=%s"%ok)
m("done")
