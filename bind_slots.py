"""Bind materials to the rebuilt multi-section BSP mesh: build_from_static_mesh_descriptions
creates sections per polygon group but no material slots; construct static_materials
in group order (same order rebuild_bsp_textured.py used: descending poly count)."""
import unreal, os, json, re
PKG = os.environ.get("MAPPORT_OUTPKG", "/Game/RecoveredMaps/FR-Morbias")
SF = os.environ.get("MAPPORT_STATUS", "/mnt/vms/work-mapport/bind_slots_status.txt")
ORDER = json.loads(os.environ["MAPPORT_SLOT_ORDER"])  # ["path0", "path1", ...]
MESH = PKG.rsplit("/", 1)[0] + "/SM_%s_Collision" % PKG.rsplit("/", 1)[1].replace("-", "_")
open(SF, "w").close()
def m(s):
    with open(SF, "a") as f: f.write(str(s)+"\n"); f.flush()
    unreal.log("BIND: " + str(s))
sm = unreal.load_asset(MESH)
m("mesh=%s sections=%d" % (sm is not None, sm.get_num_sections(0)))
mats = []
for i, path in enumerate(ORDER):
    a = unreal.load_asset(path)
    entry = unreal.StaticMaterial()
    entry.set_editor_property("material_interface", a)
    sn = "slot_%d" % i
    entry.set_editor_property("material_slot_name", sn)
    try:
        entry.set_editor_property("imported_material_slot_name", sn)
    except Exception:
        pass
    mats.append(entry)
    m("  slot %d -> %s (loaded=%s)" % (i, path, a is not None))
sm.set_editor_property("static_materials", mats)
unreal.EditorAssetLibrary.save_asset(MESH)
m("saved; slots now=%d" % len(sm.get_editor_property("static_materials")))
m("done")
