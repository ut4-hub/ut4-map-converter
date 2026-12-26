"""navcov_loop.py -- TICKING-editor navmesh coverage vs walkable floor, per y-band."""
import unreal, os
import sys as _sys, os as _os
_f = globals().get('__file__') or ''
for _p in (_os.environ.get('MAPPORT_SCRIPTS') or _os.environ.get('MAPPORT_WORK', ''), _os.path.dirname(_os.path.abspath(_f)) if _f else '', _os.path.dirname(_os.path.dirname(_os.path.abspath(_f))) if _f else ''):
    if _p and _p not in _sys.path: _sys.path.insert(0, _p)
import ue_compat as ue
MAP = os.environ.get("MAPPORT_NAVCOV_MAP", "/Game/RecoveredMaps/FR-ChocolateFactory")
SF = os.environ.get("MAPPORT_STATUS", (__import__("os").environ.get("MAPPORT_WORK") or "/path/to/work-mapport") + "/_navcov.txt")
open(SF, "w").close()
def m(s):
    with open(SF, "a") as f: f.write(str(s) + "\n"); f.flush()
    unreal.log("NAVCOV: " + str(s))
_TQ = unreal.TraceTypeQuery.TRACE_TYPE_QUERY1
state = {"ticks": 0, "done": False}
world = ue.load_map(MAP)

def work():
    eas = ue.actors()
    w = unreal.get_editor_subsystem(unreal.UnrealEditorSubsystem).get_editor_world()
    bounds = None
    for a in eas.get_all_level_actors():
        if a.get_class().get_name() == "NavMeshBoundsVolume":
            bounds = a.get_actor_bounds(False)
    o, e = bounds
    STEP = 250.0
    bands = {}
    y = o.y - e.y + STEP / 2
    while y < o.y + e.y:
        x = o.x - e.x + STEP / 2
        while x < o.x + e.x:
            hit = unreal.SystemLibrary.line_trace_single(
                w, unreal.Vector(x, y, o.z + e.z), unreal.Vector(x, y, o.z - e.z),
                _TQ, False, [], unreal.DrawDebugTrace.NONE, True)
            if hit:
                hz = hit.to_tuple()[5].z
                band = int(y // 2000) * 2000
                fl, on = bands.get(band, (0, 0))
                p = unreal.NavigationSystemV1.project_point_to_navigation(
                    w, unreal.Vector(x, y, hz + 50.0), None, None,
                    unreal.Vector(80, 80, 300))
                onnav = p is not None and (abs(p.x) > 0.01 or abs(p.y) > 0.01 or abs(p.z) > 0.01)
                bands[band] = (fl + 1, on + (1 if onnav else 0))
            x += STEP
        y += STEP
    tot_f = sum(f for f, _ in bands.values()); tot_n = sum(n for _, n in bands.values())
    m("COVERAGE total: floor_pts=%d on_nav=%d (%.0f%%)" % (tot_f, tot_n, 100.0 * tot_n / max(1, tot_f)))
    for band in sorted(bands):
        f, n = bands[band]
        m("  band y=[%d..%d): floor=%d nav=%d (%.0f%%)" % (band, band + 2000, f, n, 100.0 * n / max(1, f)))
    m("done")

def on_tick(dt):
    state["ticks"] += 1
    if state["done"]:
        if state["ticks"] > state.get("q", 1 << 30):
            unreal.SystemLibrary.quit_editor()
        return
    if state["ticks"] < 150:
        return
    state["done"] = True
    try:
        work()
    except Exception as ex:
        m("ERROR %r" % ex)
        m("done")
    state["q"] = state["ticks"] + 30
_h = unreal.register_slate_post_tick_callback(on_tick)
