import unreal, os, math
import sys as _sys, os as _os
_f = globals().get('__file__') or ''
for _p in (_os.environ.get('MAPPORT_SCRIPTS') or _os.environ.get('MAPPORT_WORK', ''), _os.path.dirname(_os.path.abspath(_f)) if _f else '', _os.path.dirname(_os.path.dirname(_os.path.abspath(_f))) if _f else ''):
    if _p and _p not in _sys.path: _sys.path.insert(0, _p)
import ue_compat as ue
SF=os.environ.get("MAPPORT_STATUS",(__import__("os").environ.get("MAPPORT_WORK") or "/path/to/work-mapport") + "/doorway_probe.txt"); open(SF,"w").close()
def m(s): open(SF,"a").write(str(s)+"\n")
world=ue.load_map("/Game/RecoveredMaps/FR-Horus_WIP03")
TQ=unreal.TraceTypeQuery.TRACE_TYPE_QUERY1
def info(h):
    z=None; who=[]
    try:
        for v in h.to_tuple():
            if isinstance(v,unreal.Vector) and z is None: z=v
            if isinstance(v,unreal.Actor): who.append(v.get_actor_label())
            if isinstance(v,unreal.PrimitiveComponent):
                try:
                    sm=v.get_editor_property("static_mesh")
                    who.append("mesh="+(sm.get_path_name().split(".")[0] if sm else "-"))
                except Exception: who.append("comp="+v.get_name())
    except Exception as e: who.append("err %r"%e)
    return z,who
state={"t":0,"done":False}
def run():
    doors=[("C0/Door17",(2900,13525,450),0.0),("C1/Door18",(-2850,13525,450),180.0),("C2/Door21",(-300,-9950,450),-90.0),("C3/Door22",(2400,-10200,450),-90.0)]
    for tag,(x,y,z),yaw in doors:
        fx,fy=math.cos(math.radians(yaw)),math.sin(math.radians(yaw))
        ax,ay=x-fx*250,y-fy*250
        bx,by=x+fx*250,y+fy*250
        # ground at both sides (capsule down)
        def feet(px,py):
            h=unreal.SystemLibrary.capsule_trace_single(world,unreal.Vector(px,py,z+200),unreal.Vector(px,py,z-600),46,92,TQ,False,[],unreal.DrawDebugTrace.NONE,True)
            zz,_=info(h) if h else (None,None)
            return zz.z-92 if zz else None
        fa=feet(ax,ay); fb=feet(bx,by)
        m("%s A(%.0f,%.0f) feet=%s B(%.0f,%.0f) feet=%s"%(tag,ax,ay,fa,bx,by,fb))
        if fa is None or fb is None: continue
        # passage sweep at raised-panel condition: panel closed in editor, so sweep at z bands: through the whole aperture
        h=unreal.SystemLibrary.capsule_trace_single(world,unreal.Vector(ax,ay,fa+92),unreal.Vector(bx,by,fb+92),42,88,TQ,False,[],unreal.DrawDebugTrace.NONE,True)
        if h:
            zz,who=info(h)
            m("  passage: BLOCKED %s at z=%s"%(who,zz))
        else:
            m("  passage: CLEAR")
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
