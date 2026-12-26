"""Assign a real stock material to the rebuilt world-BSP StaticMesh (default
material renders sterile white and kills the map's look). Generic leg: set
MAPPORT_BSP_MESH (asset path) + MAPPORT_BSP_MATERIAL (stock material present in
the shipped base pak)."""
import unreal, os
import sys as _sys, os as _os
_f = globals().get('__file__') or ''
for _p in (_os.environ.get('MAPPORT_SCRIPTS') or _os.environ.get('MAPPORT_WORK', ''), _os.path.dirname(_os.path.abspath(_f)) if _f else '', _os.path.dirname(_os.path.dirname(_os.path.abspath(_f))) if _f else ''):
    if _p and _p not in _sys.path: _sys.path.insert(0, _p)
import ue_compat as ue
MESH = os.environ.get("MAPPORT_BSP_MESH", "/Game/RecoveredMaps/SM_FR_Morbias_Collision")
MAT = os.environ.get("MAPPORT_BSP_MATERIAL",
                     "/Game/RestrictedAssets/Environments/Liandri/Materials/M_ConcreteWall_Medium")
SF = os.environ.get("MAPPORT_STATUS", (__import__("os").environ.get("MAPPORT_WORK") or "/path/to/work-mapport") + "/bsp_material_status.txt")
open(SF, "w").close()
def m(s):
    with open(SF, "a") as f: f.write(str(s)+"\n"); f.flush()
    unreal.log("BSPMAT: " + str(s))
mesh = unreal.load_asset(MESH)
mat = unreal.load_asset(MAT)
m("mesh=%s mat=%s" % (mesh is not None, mat is not None))
if mesh and mat:
    n = mesh.get_num_sections(0)
    mats = mesh.get_editor_property("static_materials")
    m("sections=%d material_slots=%d" % (n, len(mats)))
    for i in range(max(1, len(mats))):
        mesh.set_material(i, mat)
    ok = ue.assets.save_asset(MESH)
    m("save_asset ok=%s" % ok)
m("done")
