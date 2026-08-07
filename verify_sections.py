"""Verify section->material mapping of the rebuilt textured BSP mesh:
per-section triangle counts must match the per-material poly buckets."""
import unreal, os
PKG = os.environ.get("MAPPORT_OUTPKG", "/Game/RecoveredMaps/FR-Morbias")
SF = os.environ.get("MAPPORT_STATUS", "/mnt/vms/work-mapport/verify_sections_status.txt")
MESH = PKG.rsplit("/", 1)[0] + "/SM_%s_Collision" % PKG.rsplit("/", 1)[1].replace("-", "_")
open(SF, "w").close()
def m(s):
    with open(SF, "a") as f: f.write(str(s)+"\n"); f.flush()
sm = unreal.load_asset(MESH)
n = sm.get_num_sections(0)
mats = sm.get_editor_property("static_materials")
m("sections=%d slots=%d" % (n, len(mats)))
for i in range(n):
    try:
        verts, tris, normals, uvs, tangents = unreal.ProceduralMeshLibrary.get_section_from_static_mesh(sm, 0, i)
        mi = mats[i].get_editor_property("material_interface") if i < len(mats) else None
        # sample a UV to confirm real texcoords flowed through
        uv0 = uvs[0] if uvs else None
        m("section %d: tris=%d verts=%d mat=%s uv0=%s" % (
            i, len(tris)//3, len(verts), mi.get_name() if mi else None, uv0))
    except Exception as ex:
        m("section %d: read err %r" % (i, ex))
m("done")
