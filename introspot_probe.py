import unreal, os
import sys as _sys, os as _os
_f = globals().get('__file__') or ''
for _p in (_os.environ.get('MAPPORT_SCRIPTS') or _os.environ.get('MAPPORT_WORK', ''), _os.path.dirname(_os.path.abspath(_f)) if _f else '', _os.path.dirname(_os.path.dirname(_os.path.abspath(_f))) if _f else ''):
    if _p and _p not in _sys.path: _sys.path.insert(0, _p)
import ue_compat as ue
SF=(__import__("os").environ.get("MAPPORT_WORK") or "/path/to/work-mapport") + "/introspot_probe.txt"; open(SF,"w").close()
def m(s): open(SF,"a").write(str(s)+"\n")
world=ue.load_map("/Game/RecoveredMaps/FR-Horus_WIP03")
TQ=unreal.TraceTypeQuery.TRACE_TYPE_QUERY1
def zof(h):
    if not h: return None
    try:
        for v in h.to_tuple():
            if isinstance(v,unreal.Vector): return v.z
    except Exception: pass
    return None
def actor_of(h):
    try:
        for v in h.to_tuple():
            if isinstance(v,unreal.Actor): return v.get_actor_label()
    except Exception: pass
    return "?"
state={"t":0,"done":False}
def run():
    # floor under intro zone root + spawn offsets (zone at -238,-6081,1252 yaw110)
    import math
    yaw=math.radians(110.0)
    cx,cy,cz=-238.0664,-6080.5615,1251.8486
    pts=[("root",0,0)]
    for i,(lx,ly) in enumerate(((-150,-275),(-50,-250),(-150,275),(-50,250),(0,0),(-75,150),(-50,0))):
        wx=cx+lx*math.cos(yaw)-ly*math.sin(yaw)
        wy=cy+lx*math.sin(yaw)+ly*math.cos(yaw)
        pts.append(("spawn%d"%i,wx-cx,wy-cy))
    for tag,dx,dy in pts:
        x,y=cx+dx,cy+dy
        h=unreal.SystemLibrary.line_trace_single(world,unreal.Vector(x,y,cz+100),unreal.Vector(x,y,cz-2500),TQ,True,[],unreal.DrawDebugTrace.NONE,True)
        z=zof(h)
        m("%s (%.0f,%.0f): floor=%s (%s) drop=%s"%(tag,x,y,"%.0f"%z if z is not None else "NONE",actor_of(h),"%.0f"%(cz-z) if z is not None else "-"))
    # camera LOS to root
    camx,camy,camz=18.0,-6785.0,1324.0
    h=unreal.SystemLibrary.line_trace_single(world,unreal.Vector(camx,camy,camz),unreal.Vector(cx,cy,cz+80),TQ,True,[],unreal.DrawDebugTrace.NONE,True)
    m("camera LOS to zone root: blocked=%s by=%s"%(h is not None and zof(h) is not None, actor_of(h) if h else "-"))
    # what is AT the camera position (inside geometry?)
    h2=unreal.SystemLibrary.sphere_trace_single(world,unreal.Vector(camx,camy,camz+1),unreal.Vector(camx,camy,camz-1),20.0,TQ,False,[],unreal.DrawDebugTrace.NONE,True)
    m("camera-inside-geo probe: hit=%s by=%s"%(h2 is not None, actor_of(h2) if h2 else "-"))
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
