import unreal, os
import sys as _sys, os as _os
_f = globals().get('__file__') or ''
for _p in (_os.environ.get('MAPPORT_SCRIPTS') or _os.environ.get('MAPPORT_WORK', ''), _os.path.dirname(_os.path.abspath(_f)) if _f else '', _os.path.dirname(_os.path.dirname(_os.path.abspath(_f))) if _f else ''):
    if _p and _p not in _sys.path: _sys.path.insert(0, _p)
import ue_compat as ue
SF=os.environ.get("MAPPORT_STATUS",(__import__("os").environ.get("MAPPORT_WORK") or "/path/to/work-mapport") + "/midstair_probe.txt"); open(SF,"w").close()
def m(s): open(SF,"a").write(str(s)+"\n"); unreal.log("MSP: "+str(s))
world=ue.load_map("/Game/RecoveredMaps/FR-Horus_WIP03")
TQ=unreal.TraceTypeQuery.TRACE_TYPE_QUERY1
def probe(x,y,z0,z1,r):
    h=unreal.SystemLibrary.sphere_trace_single(world,unreal.Vector(x,y,z0),unreal.Vector(x,y,z1),r,TQ,False,[],unreal.DrawDebugTrace.NONE,True)
    if not h: return None
    z=None; who=[]
    try:
        for v in h.to_tuple():
            if isinstance(v,unreal.Vector) and z is None:
                z=v.z
            if isinstance(v,unreal.Actor):
                who.append("actor="+v.get_actor_label())
            if isinstance(v,unreal.PrimitiveComponent):
                try:
                    sm=v.get_editor_property("static_mesh")
                    who.append("comp=%s mesh=%s"%(v.get_name(), sm.get_path_name() if sm else "-"))
                except Exception:
                    who.append("comp="+v.get_name())
    except Exception as e:
        who.append("err %r"%e)
    return z,"; ".join(who)
state={"t":0,"done":False}
def tick(dt):
    state["t"]+=1
    if state["t"]<120 or state["done"]:
        if state["done"] and state["t"]>200: unreal.SystemLibrary.quit_editor()
        return
    state["done"]=True
    for (x,y,lz) in ((350,793,235),(-150,793,-15),(125,12150,375)):
        m("POINT(%d,%d) see=%d -> %s"%(x,y,lz,probe(x,y,lz+120.0,lz-50.0,8.0)))
    m("done"); unreal.SystemLibrary.quit_editor()
unreal.register_slate_post_tick_callback(tick)
