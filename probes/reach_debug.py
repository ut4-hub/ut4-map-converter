"""reach_debug.py - inspect the exact geometry at REACH-FAIL points.
For each spot: line-see floor, sweeps at r=42/20/8 from z+120 with overlap
detection, and the blocking actor LABEL + component. Mainloop-aware."""
import unreal, os, math
import sys as _sys, os as _os
_f = globals().get('__file__') or ''
for _p in (_os.environ.get('MAPPORT_SCRIPTS') or _os.environ.get('MAPPORT_WORK', ''), _os.path.dirname(_os.path.abspath(_f)) if _f else '', _os.path.dirname(_os.path.dirname(_os.path.abspath(_f))) if _f else ''):
    if _p and _p not in _sys.path: _sys.path.insert(0, _p)
import ue_compat as ue

PKG = os.environ.get("MAPPORT_OUTPKG", "/Game/RecoveredMaps/FR-Horus_WIP03")
SF = os.environ.get("MAPPORT_STATUS", (__import__("os").environ.get("MAPPORT_WORK") or "/path/to/work-mapport") + "/reach_debug.txt")
open(SF, "w").close()
def m(s):
    open(SF, "a").write(str(s) + "\n"); unreal.log("RD: " + str(s))

world = ue.load_map(PKG)
TQ = unreal.TraceTypeQuery.TRACE_TYPE_QUERY1

# (label, blocked-at x,y,z(floor), toward x,y)
SPOTS = [
    ("185->89 door22",   2656, -10352, 450, 2760, -8838),
    ("236->99 stairtopE",2552, -8348,  178-78, 1300, -8374),
    ("99->236 stairbotE",1457, -8371,  10-78,  2552, -8348),
    ("41->20 midW",      170,  -8425,  245-78, 648, -8487),
    ("90->251 mid",      408,  7176,   2-78,  -814, 7762),
    ("243->209 leftmid", -2406, 5334,  218-78, -1962, 5067),
    ("26->383 left",     -2264, 1548,  738-78, -1908, 1548),
    ("267->198 left",    -3432, 6738,  468-68, -3460, 7389),
    ("275->336 mid",     1230,  2928,  -99-78, 1416, 2766),
]

def info(h):
    if not h:
        return None
    z = None
    for attr in ("impact_point", "location"):
        try:
            z = getattr(h, attr).z; break
        except Exception:
            pass
    if z is None:
        try:
            for v in h.to_tuple():
                if isinstance(v, unreal.Vector):
                    z = v.z; break
        except Exception:
            pass
    if z is None:
        z = float("nan")
    lab = comp = "?"
    for attr in ("component", "hit_component"):
        try:
            c = getattr(h, attr)
            if c:
                comp = c.get_name()
                o = c.get_outer()
                try:
                    lab = o.get_actor_label()
                except Exception:
                    lab = o.get_name() if o else "?"
        except Exception:
            pass
    return z, lab, comp

def run_probes():
    for name, bx, by, bz, tx, ty in SPOTS:
        m("== %s at (%.0f,%.0f,%.0f)" % (name, bx, by, bz))
        d = math.hypot(tx - bx, ty - by)
        ux, uy = (tx - bx) / d, (ty - by) / d
        for adv in (0.0, 75.0, 150.0):
            qx, qy = bx + ux * adv, by + uy * adv
            lh = unreal.SystemLibrary.line_trace_single(
                world, unreal.Vector(qx, qy, bz + 500.0), unreal.Vector(qx, qy, bz - 500.0),
                TQ, True, [], unreal.DrawDebugTrace.NONE, True)
            li = info(lh)
            m(" adv=%3.0f line-see: %s" % (adv, ("z=%.0f %s/%s" % li) if li else "MISS"))
            for r in (42.0, 20.0, 8.0):
                s0 = bz + 120.0
                h = unreal.SystemLibrary.sphere_trace_single(
                    world, unreal.Vector(qx, qy, s0), unreal.Vector(qx, qy, bz - 500.0), r,
                    TQ, False, [], unreal.DrawDebugTrace.NONE, True)
                hi = info(h)
                if hi:
                    z, lab, comp = hi
                    ov = " OVERLAP" if z >= s0 - 1.0 else ""
                    m("   r=%2.0f sweep: center_z=%.0f floor=%.0f%s %s/%s" % (r, z, z - r, ov, lab, comp))
                else:
                    m("   r=%2.0f sweep: MISS" % r)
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
