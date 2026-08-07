import unreal, traceback
SF = "/mnt/vms/work-mapport/save_status.txt"
def mark(s):
    with open(SF, "a") as f:
        f.write(s + "\n"); f.flush()
    unreal.log("STEP: " + s)
open(SF, "w").close()
mark("python-start")

# diagnostics: where does /Game map?
try:
    proj = unreal.Paths.project_content_dir()
    mark("project_content_dir=%s" % proj)
    mark("convert /Game/RecoveredMaps/X -> %s" % unreal.Paths.convert_relative_path_to_full(unreal.Paths.project_content_dir()))
except Exception as e:
    mark("paths EXC %r" % e)

# Canonical: create a World asset directly in /Game (project content)
try:
    factory = unreal.WorldFactory()
    at = unreal.AssetToolsHelpers.get_asset_tools()
    w = at.create_asset("_probe4", "/Game/RecoveredMaps", unreal.World, factory)
    mark("create_asset world=%s outer=%s" % (w.get_name() if w else None, w.get_outer().get_name() if w else None))
    saved = unreal.EditorAssetLibrary.save_asset("/Game/RecoveredMaps/_probe4", only_if_is_dirty=False)
    mark("save_asset ok=%s" % saved)
    mark("exists=%s" % unreal.EditorAssetLibrary.does_asset_exist("/Game/RecoveredMaps/_probe4"))
except Exception as e:
    mark("create/save EXC %r" % e); mark(traceback.format_exc())

mark("python-end")
