import unreal, os
import sys as _sys, os as _os
_f = globals().get('__file__') or ''
for _p in (_os.environ.get('MAPPORT_SCRIPTS') or _os.environ.get('MAPPORT_WORK', ''), _os.path.dirname(_os.path.abspath(_f)) if _f else '', _os.path.dirname(_os.path.dirname(_os.path.abspath(_f))) if _f else ''):
    if _p and _p not in _sys.path: _sys.path.insert(0, _p)
import ue_compat as ue
SF=(__import__("os").environ.get("MAPPORT_WORK") or "/path/to/work-mapport") + "/probe_applied.txt"
open(SF,"w").close()
def m(s):
    with open(SF,"a") as f: f.write(str(s)+"\n"); f.flush()
# recovered mesh slot materials
for mp in ["/Game/CustomContent/HORUS/Meshes/HorusObelisk",
           "/Game/RestrictedAssets/Sand/Meshes/Front_tower01",
           "/Game/CustomContent/HORUS/Meshes/HorusBuilding01",
           "/Game/Substance/Anubis/Wall",
           "/Game/RestrictedAssets/Sand/Meshes/Stone_trim1",
           "/Game/RestrictedAssets/Sand/Meshes/Stone_trim2",
           "/Game/RestrictedAssets/Environments/Temple/Temple_Pillar_1_Base"]:
    a=unreal.load_asset(mp)
    if a is None: m("MESH NONE "+mp); continue
    mats=a.get_editor_property("static_materials")
    m("MESH %s slots=%d" % (mp,len(mats)))
    for sm in mats:
        mi=sm.get_editor_property("material_interface")
        m("   slot %s -> %s" % (sm.get_editor_property("material_slot_name"), mi.get_path_name() if mi else None))
world = ue.load_map("/Game/RecoveredMaps/FR-Horus_WIP03")
eas = ue.actors()
import re
want=re.compile(r"Front_tower|HorusObelisk|HorusBuilding|^Wall\d|SM_Temple_InsetWall|BSP|Stone_trim1|Temple_Pillar_1_Base")
n=0
for a in eas.get_all_level_actors():
    lbl=a.get_actor_label()
    if not want.search(lbl): continue
    for c in a.get_components_by_class(unreal.StaticMeshComponent):
        sm=c.get_editor_property("static_mesh")
        mats=[]
        for i in range(c.get_num_materials()):
            mi=c.get_material(i)
            mats.append(mi.get_path_name().split(".")[0].rsplit("/",1)[-1] if mi else "None")
        loc=a.get_actor_location()
        m("ACT %-28s y=%7.0f mesh=%-22s mats=%s" % (lbl[:28], loc.y, sm.get_name() if sm else None, ",".join(mats)))
        n+=1
        if n>90: break
m("done")
