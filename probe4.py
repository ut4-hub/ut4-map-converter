import unreal, traceback
import sys as _sys, os as _os
_f = globals().get('__file__') or ''
for _p in (_os.environ.get('MAPPORT_SCRIPTS') or _os.environ.get('MAPPORT_WORK', ''), _os.path.dirname(_os.path.abspath(_f)) if _f else '', _os.path.dirname(_os.path.dirname(_os.path.abspath(_f))) if _f else ''):
    if _p and _p not in _sys.path: _sys.path.insert(0, _p)
import ue_compat as ue
SF = (__import__("os").environ.get("MAPPORT_WORK") or "/path/to/work-mapport") + "/save_status.txt"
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
    saved = ue.assets.save_asset("/Game/RecoveredMaps/_probe4", only_if_is_dirty=False)
    mark("save_asset ok=%s" % saved)
    mark("exists=%s" % ue.assets.does_asset_exist("/Game/RecoveredMaps/_probe4"))
except Exception as e:
    mark("create/save EXC %r" % e); mark(traceback.format_exc())

mark("python-end")
