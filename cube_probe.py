"""cube_probe.py -- read a TextureCube back out of the editor (face order / pixel proof).  env: MAPPORT_PROBE_TARGET (object path), MAPPORT_PROBE_EXT (hdr|exr|dds|png|tga|bmp),
MAPPORT_PROBE_OUT (file), MAPPORT_STATUS.  One export per editor start: an exporter that cannot take a cube asserts and kills the editor."""
import os, sys
_f = globals().get("__file__") or ""
for _p in reversed((os.environ.get("MAPPORT_LEGS_DIR", ""), os.path.dirname(os.path.abspath(_f)) if _f else "", os.environ.get("MAPPORT_WORK", ""))):
    if _p and _p not in sys.path: sys.path.insert(0, _p)
import unreal
SF = os.environ.get("MAPPORT_STATUS", "/tmp/cube_probe.txt")
def m(s):
    with open(SF, "a") as fh: fh.write(str(s) + "\n")
    unreal.log("CUBEPROBE: " + str(s))
T = os.environ["MAPPORT_PROBE_TARGET"]; EXT = os.environ.get("MAPPORT_PROBE_EXT", "hdr"); OUT = os.environ["MAPPORT_PROBE_OUT"]
tex = unreal.load_asset(T)
m("loaded %s %s" % (T, type(tex).__name__))
for a in ("blueprint_get_size_x", "blueprint_get_size_y", "blueprint_get_built_texture_size"):
    try: m("%s = %s" % (a, getattr(tex, a)()))
    except Exception as ex: m("%s failed %r" % (a, ex))
try: m("source size x=%s y=%s" % (tex.get_editor_property("source_size_x") if False else "?", "?"))
except Exception: pass
if os.environ.get("MAPPORT_PROBE_UPDATE", "1") == "1":
    try: tex.update_resource(); m("update_resource ok")
    except Exception as ex: m("update_resource failed %r" % ex)
if EXT == "minmax":
    try: m("source channel min/max = %s" % (tex.compute_texture_source_channel_min_max(),))
    except Exception as ex: m("compute_texture_source_channel_min_max failed %r" % ex)
    try: m("source disk/memory size = %s" % (tex.blueprint_get_texture_source_disk_and_memory_size(),))
    except Exception as ex: m("disk_and_memory_size failed %r" % ex)
    try: m("source id = %s" % tex.blueprint_get_texture_source_id_string())
    except Exception as ex: m("source id failed %r" % ex)
    for k in ("srgb", "compression_settings", "lod_group", "mip_gen_settings", "compression_no_alpha", "never_stream"):
        try: m("%s = %s" % (k, tex.get_editor_property(k)))
        except Exception as ex: m("%s failed %r" % (k, ex))
    m("done"); raise SystemExit
et = unreal.AssetExportTask()
et.set_editor_property("object", tex); et.set_editor_property("automated", True); et.set_editor_property("replace_identical", True)
et.set_editor_property("filename", OUT)
m("exporting .%s" % EXT)
ok = unreal.Exporter.run_asset_export_task(et)
m("export -> %s exists=%s size=%s" % (ok, os.path.exists(OUT), os.path.getsize(OUT) if os.path.exists(OUT) else 0))
m("done")
