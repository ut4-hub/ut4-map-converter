import unreal, os
import sys as _sys, os as _os
_f = globals().get('__file__') or ''
for _p in (_os.environ.get('MAPPORT_SCRIPTS') or _os.environ.get('MAPPORT_WORK', ''), _os.path.dirname(_os.path.abspath(_f)) if _f else '', _os.path.dirname(_os.path.dirname(_os.path.abspath(_f))) if _f else ''):
    if _p and _p not in _sys.path: _sys.path.insert(0, _p)
import ue_compat as ue
SF=os.environ.get("MAPPORT_STATUS",(__import__("os").environ.get("MAPPORT_WORK") or "/path/to/work-mapport") + "/midstair_field.txt"); open(SF,"w").close()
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
def who(h):
    try:
        for v in h.to_tuple():
            if isinstance(v,unreal.Actor): return v.get_actor_label()
    except Exception: pass
    return "?"
state={"t":0,"done":False}
def run():
    rows=[]
    y=400
    while y<=1800:
        x=-500
        while x<=900:
            lh=unreal.SystemLibrary.line_trace_single(world,unreal.Vector(x,y,900),unreal.Vector(x,y,-400),TQ,True,[],unreal.DrawDebugTrace.NONE,True)
            lz=zof(lh)
            if lz is not None:
                z0=lz+150.0
                ch=unreal.SystemLibrary.sphere_trace_single(world,unreal.Vector(x,y,z0),unreal.Vector(x,y,lz-100.0),42.0,TQ,False,[],unreal.DrawDebugTrace.NONE,True)
                cz=zof(ch)
                if cz is not None:
                    feet=cz-42.0
                    if cz>=z0-1.0:
                        pass  # initial overlap (low ceiling/arch at start) - not a floor reading
                    else:
                        dz=feet-lz
                        if dz>60:
                            m("HOV x=%d y=%d see=%.0f feet=%.0f dz=%.0f by=%s"%(x,y,lz,feet,dz,who(ch)))
            x+=50
        y+=50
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
