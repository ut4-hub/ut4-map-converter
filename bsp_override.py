"""Set an override material on the world-BSP collision actor's mesh component
(the rebuilt mesh has no material slots, so asset-level set_material cannot bind;
a component override always renders). Generic: MAPPORT_OUTPKG + MAPPORT_BSP_MATERIAL."""
import unreal, os
import sys as _sys, os as _os
_f = globals().get('__file__') or ''
for _p in (_os.environ.get('MAPPORT_SCRIPTS') or _os.environ.get('MAPPORT_WORK', ''), _os.path.dirname(_os.path.abspath(_f)) if _f else '', _os.path.dirname(_os.path.dirname(_os.path.abspath(_f))) if _f else ''):
    if _p and _p not in _sys.path: _sys.path.insert(0, _p)
import ue_compat as ue
PKG = os.environ.get("MAPPORT_OUTPKG", "/Game/RecoveredMaps/FR-Morbias")
MAT = os.environ.get("MAPPORT_BSP_MATERIAL",
                     "/Game/RestrictedAssets/Environments/Liandri/Materials/M_ConcreteWall_Medium")
SF = os.environ.get("MAPPORT_STATUS", (__import__("os").environ.get("MAPPORT_WORK") or "/path/to/work-mapport") + "/bsp_override_status.txt")
open(SF, "w").close()
def m(s):
    with open(SF, "a") as f: f.write(str(s)+"\n"); f.flush()
    unreal.log("BSPOVR: " + str(s))
mat = unreal.load_asset(MAT)
world = ue.load_map(PKG)
eas = ue.actors()
n = 0
for a in eas.get_all_level_actors():
    if a.get_actor_label() == "COLLISION_WorldBSP":
        for c in a.get_components_by_class(unreal.StaticMeshComponent):
            c.set_material(0, mat)
            n += 1
            m("override set on %s.%s" % (a.get_actor_label(), c.get_name()))
m("components overridden=%d" % n)
m("save_map ok=%s" % ue.save_map(world, PKG))
m("done")
