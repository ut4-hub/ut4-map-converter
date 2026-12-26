import unreal, os, math
import sys as _sys, os as _os
_f = globals().get('__file__') or ''
for _p in (_os.environ.get('MAPPORT_SCRIPTS') or _os.environ.get('MAPPORT_WORK', ''), _os.path.dirname(_os.path.abspath(_f)) if _f else '', _os.path.dirname(_os.path.dirname(_os.path.abspath(_f))) if _f else ''):
    if _p and _p not in _sys.path: _sys.path.insert(0, _p)
import ue_compat as ue
PKG = os.environ.get("MAPPORT_OUTPKG", "/Game/RecoveredMaps/FR-Horus_WIP03")
SF = os.environ.get("MAPPORT_STATUS", (__import__("os").environ.get("MAPPORT_WORK") or "/path/to/work-mapport") + "/collcheck.txt")
open(SF,"w").close()
def m(s):
    open(SF,"a").write(str(s)+"\n"); unreal.log("COLL: "+str(s))
world = ue.load_map(PKG)
eas = ue.actors()
actors = eas.get_all_level_actors()
def finite(v): 
    try: return math.isfinite(v.x) and math.isfinite(v.y) and math.isfinite(v.z)
    except: return False
floor_keys = ("Floor","BSP","Collision","BlockingVols","Temple_Floor","HorusFloor")
tot=block=nan=0; floormeshes={}
for a in actors:
    for c in a.get_components_by_class(unreal.StaticMeshComponent):
        sm = c.get_editor_property("static_mesh")
        if not sm: continue
        tot+=1
        nm = sm.get_name()
        try:
            ce = c.get_editor_property("body_instance").get_editor_property("collision_enabled")
            blocks = ce in (unreal.CollisionEnabled.QUERY_AND_PHYSICS, unreal.CollisionEnabled.QUERY_ONLY)
        except: blocks=True
        if blocks: block+=1
        b = sm.get_bounds().box_extent
        if not finite(b): nan+=1; m("NaN-bounds mesh placed: %s (%s)" % (nm, a.get_actor_label()))
        if any(k in nm for k in floor_keys):
            d = floormeshes.setdefault(nm, {"n":0,"block":0,"trace":None})
            d["n"]+=1; d["block"]+= (1 if blocks else 0)
            bs = sm.get_editor_property("body_setup")
            if bs: d["trace"]=str(bs.get_editor_property("collision_trace_flag"))
m("total static-mesh comps=%d blocking=%d NaN-bounds=%d" % (tot, block, nan))
m("--- floor/collision meshes (placed count / blocking / trace flag) ---")
for k in sorted(floormeshes):
    d=floormeshes[k]; m("  %s: placed=%d blocking=%d trace=%s" % (k,d["n"],d["block"],d["trace"]))
m("done")
