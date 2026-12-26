"""reach_debug2.py - floor profile + overlap map along the two VOID edges."""
import unreal, os, math
import sys as _sys, os as _os
_f = globals().get('__file__') or ''
for _p in (_os.environ.get('MAPPORT_SCRIPTS') or _os.environ.get('MAPPORT_WORK', ''), _os.path.dirname(_os.path.abspath(_f)) if _f else '', _os.path.dirname(_os.path.dirname(_os.path.abspath(_f))) if _f else ''):
    if _p and _p not in _sys.path: _sys.path.insert(0, _p)
import ue_compat as ue

PKG = os.environ.get("MAPPORT_OUTPKG", "/Game/RecoveredMaps/FR-Horus_WIP03")
SF = os.environ.get("MAPPORT_STATUS", (__import__("os").environ.get("MAPPORT_WORK") or "/path/to/work-mapport") + "/reach_debug2.txt")
open(SF, "w").close()
def m(s):
    open(SF, "a").write(str(s) + "\n"); unreal.log("RD2: " + str(s))

world = ue.load_map(PKG)
TQ = unreal.TraceTypeQuery.TRACE_TYPE_QUERY1
eas = ue.actors()
nm2lb = {}
for a in eas.get_all_level_actors():
    nm2lb[a.get_name()] = a.get_actor_label()

EDGES = [
    ("41->20", 90, -8415, 255, 648, -8487),
    ("9->26", -1379, 2498, 54, -1206, 3480),
]

def zof(h):
    if not h:
        return None
    for attr in ("impact_point", "location"):
        try:
            return getattr(h, attr).z
        except Exception:
            pass
    try:
        for v in h.to_tuple():
            if isinstance(v, unreal.Vector):
                return v.z
    except Exception:
        pass
    return None

def who(h):
    for attr in ("component", "hit_component"):
        try:
            c = getattr(h, attr)
            if c:
                o = c.get_outer()
                try:
                    return "%s" % o.get_actor_label()
                except Exception:
                    return o.get_name() if o else "?"
        except Exception:
            pass
    try:
        for v in h.to_tuple():
            if isinstance(v, unreal.Actor):
                return nm2lb.get(v.get_name(), v.get_name())
    except Exception:
        pass
    return "?"

def run_probes():
    for name, sx, sy, sz, ex, ey in EDGES:
        m("== %s (%.0f,%.0f,%.0f)->(%.0f,%.0f)" % (name, sx, sy, sz, ex, ey))
        d = math.hypot(ex - sx, ey - sy)
        n = int(d / 50) + 1
        for i in range(n + 1):
            t = i / float(n)
            qx, qy = sx + (ex - sx) * t, sy + (ey - sy) * t
            lh = unreal.SystemLibrary.line_trace_single(
                world, unreal.Vector(qx, qy, sz + 800.0), unreal.Vector(qx, qy, sz - 800.0),
                TQ, True, [], unreal.DrawDebugTrace.NONE, True)
            lz = zof(lh)
            # r=20 sweep from well above (600) - clean unless enclosed
            h20 = unreal.SystemLibrary.sphere_trace_single(
                world, unreal.Vector(qx, qy, sz + 600.0), unreal.Vector(qx, qy, sz - 800.0), 20.0,
                TQ, False, [], unreal.DrawDebugTrace.NONE, True)
            z20 = zof(h20)
            ov = ""
            if z20 is not None and z20 >= sz + 599.0:
                ov = " OVERLAP@600"
            m(" t=%.2f (%.0f,%.0f) line=%s sweep20=%s%s see_by=%s sw_by=%s"
              % (t, qx, qy,
                 "%.0f" % lz if lz is not None else "MISS",
                 "%.0f" % (z20 - 20.0) if z20 is not None else "MISS", ov,
                 who(lh), who(h20)))
    m("done")

MAINLOOP = os.environ.get("MAPPORT_MAINLOOP", "0") == "1"
if not MAINLOOP:
    run_probes()
else:
    state = {"ticks": 0, "done": False}
    def on_tick(dt):
        state["ticks"] += 1
        if state["ticks"] < 120 or state["done"]:
            if state["done"] and state["ticks"] > 200:
                unreal.SystemLibrary.quit_editor()
            return
        state["done"] = True
        try:
            run_probes()
        except Exception as ex:
            m("PROBE-EXCEPTION %r" % (ex,))
        m("quitting")
        unreal.SystemLibrary.quit_editor()
    _h = unreal.register_slate_post_tick_callback(on_tick)
