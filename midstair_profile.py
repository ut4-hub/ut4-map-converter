import unreal, os, math
import sys as _sys, os as _os
_f = globals().get('__file__') or ''
for _p in (_os.environ.get('MAPPORT_SCRIPTS') or _os.environ.get('MAPPORT_WORK', ''), _os.path.dirname(_os.path.abspath(_f)) if _f else '', _os.path.dirname(_os.path.dirname(_os.path.abspath(_f))) if _f else ''):
    if _p and _p not in _sys.path: _sys.path.insert(0, _p)
import ue_compat as ue
SF=os.environ.get("MAPPORT_STATUS",(__import__("os").environ.get("MAPPORT_WORK") or "/path/to/work-mapport") + "/midstair_profile.txt"); open(SF,"w").close()
def m(s): open(SF,"a").write(str(s)+"\n"); unreal.log("MSPF: "+str(s))
world=ue.load_map("/Game/RecoveredMaps/FR-Horus_WIP03")
eas=ue.actors()
TQ=unreal.TraceTypeQuery.TRACE_TYPE_QUERY1
def zof(h):
    if not h: return None
    try:
        for v in h.to_tuple():
            if isinstance(v,unreal.Vector): return v.z
    except Exception: pass
    return None
def who(h):
    try:
        for v in h.to_tuple():
            if isinstance(v,unreal.Actor): return v.get_actor_label()
    except Exception: pass
    return "?"
def line(x,y,z0,z1):
    return unreal.SystemLibrary.line_trace_single(world,unreal.Vector(x,y,z0),unreal.Vector(x,y,z1),TQ,True,[],unreal.DrawDebugTrace.NONE,True)
def sph(x,y,z0,z1,r):
    return unreal.SystemLibrary.sphere_trace_single(world,unreal.Vector(x,y,z0),unreal.Vector(x,y,z1),r,TQ,False,[],unreal.DrawDebugTrace.NONE,True)
state={"t":0,"done":False}
def run():
    for a in eas.get_all_level_actors():
        lbl=a.get_actor_label()
        if lbl not in ("SM_Temple_Stairs_2","SM_Temple_Stairs_26","SM_Temple_Stairs_47","SM_Temple_Stairs_48"): continue
        c=a.get_components_by_class(unreal.StaticMeshComponent)[0]
        o,e,r=unreal.SystemLibrary.get_component_bounds(c)
        q=c.get_editor_property("relative_rotation").quaternion() if hasattr(c,"get_editor_property") else None
        m("== %s bounds o=(%.0f,%.0f,%.0f) e=(%.0f,%.0f,%.0f)"%(lbl,o.x,o.y,o.z,e.x,e.y,e.z))
        ax = unreal.Vector(1,0,0) if e.x>=e.y else unreal.Vector(0,1,0)
        half = (e.x if e.x>=e.y else e.y)*0.9
        for i in range(13):
            t=-1.0+2.0*i/12.0
            px=o.x+ax.x*half*t; py=o.y+ax.y*half*t
            lz=zof(line(px,py,o.z+e.z+150,o.z-e.z-400))
            c1=sph(px,py,o.z+e.z+150,o.z-e.z-400,1.0)
            cz=zof(c1); cw=who(c1)
            cap=sph(px,py,(lz or o.z)+250,(lz or o.z)-400,42.0)
            fz=zof(cap); fw=who(cap)
            m("  t=%+.2f (%.0f,%.0f) see=%s coll_r1=%s(%s) capfeet=%s(%s)"%(t,px,py,
               "%.0f"%lz if lz is not None else "-",
               "%.0f"%cz if cz is not None else "-",cw,
               "%.0f"%(fz-42) if fz is not None else "-",fw))
    m("done")
def tick(dt):
    state["t"]+=1
    if state["t"]<120 or state["done"]:
        if state["done"] and state["t"]>200: unreal.SystemLibrary.quit_editor()
        return
    state["done"]=True
    try: run()
    except Exception as ex: m("EXC %r"%ex)
    unreal.SystemLibrary.quit_editor()
unreal.register_slate_post_tick_callback(tick)
