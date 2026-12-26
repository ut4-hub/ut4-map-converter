"""Import recovered PNG textures at their ORIGINAL package paths (from the
recover-mode manifest), so existing references resolve with no remapping."""
import unreal, os, json
import sys as _sys, os as _os
_f = globals().get('__file__') or ''
for _p in (_os.environ.get('MAPPORT_SCRIPTS') or _os.environ.get('MAPPORT_WORK', ''), _os.path.dirname(_os.path.abspath(_f)) if _f else '', _os.path.dirname(_os.path.dirname(_os.path.abspath(_f))) if _f else ''):
    if _p and _p not in _sys.path: _sys.path.insert(0, _p)
import ue_compat as ue
MANIFEST = os.environ.get("MAPPORT_RECOVER_MANIFEST",
                          (__import__("os").environ.get("MAPPORT_WORK") or "/path/to/work-mapport") + "/recovered-assets/FR-Morbias/manifest.json")
SF = os.environ.get("MAPPORT_STATUS", (__import__("os").environ.get("MAPPORT_WORK") or "/path/to/work-mapport") + "/import_textures_status.txt")
open(SF, "w").close()
def m(s):
    with open(SF, "a") as f: f.write(str(s)+"\n"); f.flush()
    unreal.log("TEXIMP: " + str(s))
root = os.path.dirname(MANIFEST)
entries = json.load(open(MANIFEST))
tools = unreal.AssetToolsHelpers.get_asset_tools()
done = 0
for e in entries:
    if e.get("kind") != "texture":
        continue
    target = e["path"]                      # /Game/maps/BloodK1nG/Screenshot_...
    pkg_dir, asset_name = target.rsplit("/", 1)
    if ue.asset_exists(target):
        m("exists %s" % target)
        continue
    task = unreal.AssetImportTask()
    task.filename = os.path.join(root, e["file"])
    task.destination_path = pkg_dir
    task.destination_name = asset_name
    task.automated = True
    task.save = True
    task.replace_existing = True
    tools.import_asset_tasks([task])
    ok = ue.asset_exists(target)
    m("import %s -> %s" % (target, ok))
    if ok:
        meta = json.load(open(os.path.join(root, e["file"]) + ".meta.json"))
        tex = unreal.load_asset(target)
        try:
            tex.set_editor_property("srgb", bool(meta.get("srgb", True)))
            ue.assets.save_asset(target)
        except Exception as ex:
            m("  srgb set failed %r" % ex)
        done += 1
m("imported=%d" % done)
m("done")
