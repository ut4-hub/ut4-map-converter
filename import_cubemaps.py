"""import_cubemaps.py -- cube textures of a map (dumper cubemaps/<Name>.raw + .json) imported as TextureCube assets at their ORIGINAL object path,
so the material that names them finds them.  Idempotent: an existing TextureCube of the same size is kept.
Route: raw faces -> DDS cube file (cube_dds.py) -> the engine's texture factory.
As a leg (MAPPORT_CUBE_RUN_AS_LEG=1) or imported by import_recovered.py (import_all).
env: MAPPORT_CUBE_DIR (the bundle's cubemaps folder), MAPPORT_STATUS, MAPPORT_CUBE_VARIANT (dx10|legacy, default dx10),
     MAPPORT_CUBE_TMP (scratch dir for the DDS, default next to the status file), MAPPORT_CUBE_FORCE=1 (re-import), MAPPORT_CUBE_PROBE=1 (list the API)
Status lines: CUBE <name> imported|kept|FAIL ..., CUBEMAP-CHECK OK|FAIL n of m cube textures in the tree, done"""
import os, sys, json, glob
_f = globals().get("__file__") or ""
for _p in reversed((os.environ.get("MAPPORT_LEGS_DIR", ""), os.path.dirname(os.path.abspath(_f)) if _f else "", os.environ.get("MAPPORT_WORK", ""))):
    if _p and _p not in sys.path: sys.path.insert(0, _p)
import unreal
import ue_compat as ue
import cube_dds
VARIANT = os.environ.get("MAPPORT_CUBE_VARIANT", "dx10")
FORCE = os.environ.get("MAPPORT_CUBE_FORCE", "0") == "1"
def _m(s):
    unreal.log("CUBES: " + str(s))
TC = {"TC_HDR": "TC_HDR", "TC_DEFAULT": "TC_DEFAULT"}

def import_all(CD, m=_m, TMP="/tmp"):
    """-> (n in the tree, n wanted).  m(line) logs."""
    metas = sorted(glob.glob(os.path.join(CD, "*.json")))
    if os.environ.get("MAPPORT_CUBE_PROBE") == "1":
        m("PROBE TextureCube attrs: " + ",".join(a for a in dir(unreal.TextureCube) if not a.startswith("_"))[:1500])
    ok = 0
    for mp in metas:
        meta = json.load(open(mp))
        name, target = meta["name"], meta["target"]
        d = target.rsplit("/", 1)[0]
        raw = mp[:-5] + ".raw"
        if not os.path.exists(raw):
            m("CUBE %s FAIL no raw file" % name); continue
        if meta.get("format") not in cube_dds.FORMATS:
            m("CUBE %s FAIL pixel format %s not handled" % (name, meta.get("format"))); continue
        cur = unreal.load_asset(target) if ue.asset_exists(target) else None
        if cur is not None and isinstance(cur, unreal.TextureCube) and not FORCE:
            m("CUBE %s kept (already a TextureCube)" % name); ok += 1; continue
        dds = os.path.join(TMP, name + ".dds")
        cube_dds.write_dds(raw, meta, dds, VARIANT)
        task = unreal.AssetImportTask()
        task.set_editor_property("filename", dds)
        task.set_editor_property("destination_path", d)
        task.set_editor_property("destination_name", name)
        task.set_editor_property("replace_existing", True)
        task.set_editor_property("automated", True)
        task.set_editor_property("save", False)
        unreal.AssetToolsHelpers.get_asset_tools().import_asset_tasks([task])
        tex = unreal.load_asset(target)
        if tex is None or not isinstance(tex, unreal.TextureCube):
            m("CUBE %s FAIL import gave %s" % (name, type(tex).__name__ if tex is not None else None)); continue
        try:
            tex.set_editor_property("srgb", bool(meta.get("srgb", False)))
            tex.set_editor_property("compression_settings", getattr(unreal.TextureCompressionSettings, TC.get(meta.get("compression", "TC_HDR"), "TC_HDR")))
            tex.set_editor_property("lod_group", unreal.TextureGroup.TEXTUREGROUP_SKYBOX)
            tex.set_editor_property("mip_gen_settings", unreal.TextureMipGenSettings.TMGS_FROM_TEXTURE_GROUP)
        except Exception as ex:
            m("CUBE %s property set: %r" % (name, ex))
        ue.assets.save_asset(target)
        if os.environ.get("MAPPORT_CUBE_PROBE") == "1":
            for ext in ("hdr", "exr", "dds", "png", "tga"):
                try:
                    et = unreal.AssetExportTask()
                    et.set_editor_property("object", tex); et.set_editor_property("automated", True); et.set_editor_property("replace_identical", True)
                    et.set_editor_property("filename", os.path.join(TMP, "probe_%s.%s" % (name, ext)))
                    ok_ = unreal.Exporter.run_asset_export_task(et)
                    m("PROBE export .%s -> %s exists=%s" % (ext, ok_, os.path.exists(et.get_editor_property("filename"))))
                except Exception as ex:
                    m("PROBE export .%s failed %r" % (ext, ex))
        m("CUBE %s imported %s via %s: %s %dx%d" % (name, target, VARIANT, type(tex).__name__, int(tex.blueprint_get_size_x()) if hasattr(tex, "blueprint_get_size_x") else -1,
                                                  int(tex.blueprint_get_size_y()) if hasattr(tex, "blueprint_get_size_y") else -1))
        ok += 1
    n_ok = sum(1 for mp in metas if ue.asset_exists(json.load(open(mp))["target"]))
    m("CUBEMAP-CHECK %s %d of %d cube textures in the tree" % ("OK" if n_ok == len(metas) else "FAIL", n_ok, len(metas)))
    return n_ok, len(metas)

if os.environ.get("MAPPORT_CUBE_RUN_AS_LEG") == "1":
    SF = os.environ.get("MAPPORT_STATUS", "/tmp/import_cubemaps.txt")
    def _log(s):
        with open(SF, "a") as fh: fh.write(str(s) + "\n")
        unreal.log("CUBES: " + str(s))
    try:
        import_all(os.environ["MAPPORT_CUBE_DIR"], _log, os.environ.get("MAPPORT_CUBE_TMP", os.path.dirname(SF) or "/tmp"))
        _log("done")
    except Exception as ex:
        import traceback
        _log("FATAL %r\n%s" % (ex, traceback.format_exc()))
