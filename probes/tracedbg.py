import unreal, json
import sys as _sys, os as _os
_f = globals().get('__file__') or ''
for _p in (_os.environ.get('MAPPORT_SCRIPTS') or _os.environ.get('MAPPORT_WORK', ''), _os.path.dirname(_os.path.abspath(_f)) if _f else '', _os.path.dirname(_os.path.dirname(_os.path.abspath(_f))) if _f else ''):
    if _p and _p not in _sys.path: _sys.path.insert(0, _p)
import ue_compat as ue
SF = (__import__("os").environ.get("MAPPORT_WORK") or "/path/to/work-mapport") + "/tracedbg.txt"
open(SF, "w").close()
def m(s):
    with open(SF, "a") as f:
        f.write(str(s) + "\n"); f.flush()
    unreal.log("TRACEDBG: " + str(s))

PKG = "/Game/RecoveredMaps/FR-Morbias"
JSON_IN = (__import__("os").environ.get("MAPPORT_WORK") or "/path/to/work-mapport") + "/FR-Morbias-actors.json"
ue.load_map(PKG)
eas = ue.actors()
actors = eas.get_all_level_actors()
world = ue.editor_world()

# player start world locations
starts = [a for a in actors if "PlayerStart" in a.get_class().get_name()]
m("player start actor locations:")
for a in starts[:4]:
    m("  %s loc=%s" % (a.get_actor_label(), a.get_actor_location()))

# collision actor mesh via editor property
coll = [a for a in actors if a.get_actor_label().startswith("COLLISION_")]
for a in coll:
    smc = a.static_mesh_component
    sm = smc.get_editor_property("static_mesh")
    bs = sm.get_editor_property("body_setup") if sm else None
    ctf = bs.get_editor_property("collision_trace_flag") if bs else None
    m("%s mesh=%s ctf=%s comp_loc=%s collision_enabled=%s"
      % (a.get_actor_label(), (sm.get_name() if sm else None), ctf, smc.get_relative_location(), smc.get_collision_enabled()))

# grab a world-BSP vertex on the floor (min Z region) to trace straight down onto
exports = json.load(open(JSON_IN))
wm = None
for e in exports:
    if e.get("Type") == "Model" and e.get("Outer") == "PersistentLevel" and (e.get("VertexBuffer") or {}).get("Vertices"):
        if wm is None or len(e["VertexBuffer"]["Vertices"]) > len(wm["VertexBuffer"]["Vertices"]):
            wm = e
vs = wm["VertexBuffer"]["Vertices"]
# lowest-Z vertex (floor)
lo = min(vs, key=lambda v: v["Position"]["Z"])
P = lo["Position"]
m("floor sample vertex = (%.1f, %.1f, %.1f)" % (P["X"], P["Y"], P["Z"]))

def trace(x, y, ztop, zbot, label, complex_flag=True):
    s = unreal.Vector(x, y, ztop); en = unreal.Vector(x, y, zbot)
    hit = unreal.SystemLibrary.line_trace_single(
        world, s, en, unreal.TraceTypeQuery.TRACE_TYPE_QUERY1,
        complex_flag, [], unreal.DrawDebugTrace.NONE, True)
    if hit:
        comp = hit.get_editor_property("component")
        m("  TRACE %-24s HIT z=%.1f comp=%s" % (label, hit.impact_point.z, comp.get_name() if comp else None))
        return True
    m("  TRACE %-24s MISS (%.0f->%.0f)" % (label, ztop, zbot))
    return False

m("--- traces (trace_complex=True) ---")
trace(P["X"], P["Y"], P["Z"] + 500, P["Z"] - 200, "onto_floor_vertex")
# arena center-ish column
trace(0, 0, 5000, -400, "arena_col_0_0")
trace(-1053, 800, 5000, -400, "arena_col_bounds_origin")
# a stock static mesh actor location
stock = [a for a in actors if a.get_class().get_name() == "StaticMeshActor" and not a.get_actor_label().startswith("COLLISION_")]
if stock:
    sl = stock[0].get_actor_location()
    m("stock mesh[0] %s loc=%s" % (stock[0].get_actor_label(), sl))
    trace(sl.x, sl.y, sl.z + 500, sl.z - 500, "onto_stock_mesh")

m("--- same traces (trace_complex=False) ---")
trace(P["X"], P["Y"], P["Z"] + 500, P["Z"] - 200, "onto_floor_vertex_simple", complex_flag=False)
m("done")
