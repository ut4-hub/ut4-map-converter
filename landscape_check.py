"""landscape_check.py - read-only look at the terrain actors (COLLISION_Landscape*) of the level MAPPORT_OUTPKG.  Used by level_b.sh case
"landscape": once on the copy before import_landscape and once after save + reload.  Writes to MAPPORT_STATUS:
  LANDSCAPE-MESH <actor> mesh=<pkg> slots=<n> tris=<n> center=(x,y,z) extent=(x,y,z)
  LANDSCAPE-MAT <actor> slot=<i> material=<pkg> default=<0|1> static_lighting=<0|1>
  LANDSCAPE-MAT-CHECK OK|FAIL <reason>      (every slot set, none the engine default, every one with bUsedWithStaticLighting)
Never saves."""
import unreal, os, sys as _sys, os as _os
_f = globals().get('__file__') or ''
for _p in (_os.environ.get('MAPPORT_SCRIPTS') or _os.environ.get('MAPPORT_WORK', ''), _os.path.dirname(_os.path.abspath(_f)) if _f else ''):
    if _p and _p not in _sys.path: _sys.path.insert(0, _p)
import ue_compat as ue
PKG = os.environ["MAPPORT_OUTPKG"]; SF = os.environ["MAPPORT_STATUS"]
open(SF, "w").close()
def m(s):
    open(SF, "a").write(str(s) + "\n"); unreal.log("LANDCHK: " + str(s))
world = ue.load_map(PKG)
bad = []; n = 0
for a in ue.actors().get_all_level_actors():
    lb = a.get_actor_label()
    if not (lb == "COLLISION_Landscape" or lb.startswith("COLLISION_Landscape_")): continue
    n += 1
    c = a.get_editor_property("static_mesh_component"); sm = c.get_editor_property("static_mesh")
    if sm is None:
        bad.append("%s has no mesh" % lb); continue
    b = sm.get_bounds(); nslots = len(sm.get_editor_property("static_materials"))
    m("LANDSCAPE-MESH %s mesh=%s slots=%d tris=%d center=(%.0f,%.0f,%.0f) extent=(%.0f,%.0f,%.0f)" % (
        lb, sm.get_path_name().split(".")[0], nslots, sm.get_num_triangles(0), b.origin.x, b.origin.y, b.origin.z, b.box_extent.x, b.box_extent.y, b.box_extent.z))
    for i in range(nslots):
        mt = c.get_material(i)
        if mt is None:
            m("LANDSCAPE-MAT %s slot=%d material=None" % (lb, i)); bad.append("%s slot %d is not set" % (lb, i)); continue
        p = mt.get_path_name().split(".")[0]
        dflt = p.startswith("/Engine/")
        try:
            base = mt.get_base_material() if hasattr(mt, "get_base_material") else mt
            sl = bool(base.get_editor_property("used_with_static_lighting"))
        except Exception:
            sl = False
        m("LANDSCAPE-MAT %s slot=%d material=%s default=%d static_lighting=%d" % (lb, i, p, dflt, sl))
        if dflt: bad.append("%s slot %d is the engine default %s" % (lb, i, p))
        if not sl: bad.append("%s slot %d (%s) lacks used_with_static_lighting" % (lb, i, p))
if n == 0: bad.append("no COLLISION_Landscape actor")
m("LANDSCAPE-MAT-CHECK %s %s" % ("FAIL" if bad else "OK", "; ".join(bad) if bad else "%d actors, every slot set, none default, all with the static-lighting flag" % n))
m("done")
