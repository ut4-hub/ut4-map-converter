import unreal
import sys as _sys, os as _os
_f = globals().get('__file__') or ''
for _p in (_os.environ.get('MAPPORT_SCRIPTS') or _os.environ.get('MAPPORT_WORK', ''), _os.path.dirname(_os.path.abspath(_f)) if _f else '', _os.path.dirname(_os.path.dirname(_os.path.abspath(_f))) if _f else ''):
    if _p and _p not in _sys.path: _sys.path.insert(0, _p)
import ue_compat as ue
SF=(__import__("os").environ.get("MAPPORT_WORK") or "/path/to/work-mapport") + "/probe_fixed.txt"; open(SF,"w").close()
def m(s):
    with open(SF,"a") as f: f.write(str(s)+"\n")
world = ue.load_map("/Game/RecoveredMaps/FR-Horus_WIP03")
eas = ue.actors()
import re
want=re.compile(r"HorusObelisk|HorusBuilding|Horus_Pillar|HorusFountain|HorusStall|HorusEye")
for a in eas.get_all_level_actors():
    if not want.search(a.get_actor_label()): continue
    for c in a.get_components_by_class(unreal.StaticMeshComponent):
        mats=[(c.get_material(i).get_path_name().split(".")[0].rsplit("/",1)[-1] if c.get_material(i) else "None") for i in range(c.get_num_materials())]
        m("%-24s %s" % (a.get_actor_label()[:24], ",".join(mats)))
m("done")
