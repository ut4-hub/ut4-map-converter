import unreal, json
import sys as _sys, os as _os
_f = globals().get('__file__') or ''
for _p in (_os.environ.get('MAPPORT_SCRIPTS') or _os.environ.get('MAPPORT_WORK', ''), _os.path.dirname(_os.path.abspath(_f)) if _f else '', _os.path.dirname(_os.path.dirname(_os.path.abspath(_f))) if _f else ''):
    if _p and _p not in _sys.path: _sys.path.insert(0, _p)
import ue_compat as ue
SF = (__import__("os").environ.get("MAPPORT_WORK") or "/path/to/work-mapport") + "/traceonly.txt"
open(SF, "w").close()
def m(s):
    with open(SF, "a") as f:
        f.write(str(s) + "\n"); f.flush()
    unreal.log("TRACEONLY: " + str(s))

PKG = "/Game/RecoveredMaps/FR-Morbias"
JSON_IN = (__import__("os").environ.get("MAPPORT_WORK") or "/path/to/work-mapport") + "/FR-Morbias-actors.json"
ue.load_map(PKG)
eas = ue.actors()
actors = eas.get_all_level_actors()
world = ue.editor_world()

exports = json.load(open(JSON_IN))
wm = None
for e in exports:
    if e.get("Type") == "Model" and e.get("Outer") == "PersistentLevel" and (e.get("VertexBuffer") or {}).get("Vertices"):
        if wm is None or len(e["VertexBuffer"]["Vertices"]) > len(wm["VertexBuffer"]["Vertices"]):
            wm = e
vs = wm["VertexBuffer"]["Vertices"]
lo = min(vs, key=lambda v: v["Position"]["Z"])["Position"]
# a mid floor vertex under a player start column: pick vertex closest to (-825,-9325)
def d2(v):
    p = v["Position"]; return (p["X"]+825)**2 + (p["Y"]+9325)**2
near = min(vs, key=d2)["Position"]
m("lowest floor vertex=(%.1f,%.1f,%.1f)" % (lo["X"], lo["Y"], lo["Z"]))
m("vertex nearest PS10 col=(%.1f,%.1f,%.1f)" % (near["X"], near["Y"], near["Z"]))

def trace(x, y, ztop, zbot, label, tc):
    hit = unreal.SystemLibrary.line_trace_single(
        world, unreal.Vector(x, y, ztop), unreal.Vector(x, y, zbot),
        unreal.TraceTypeQuery.TRACE_TYPE_QUERY1, tc, [], unreal.DrawDebugTrace.NONE, True)
    if hit:
        comp = hit.get_editor_property("component")
        m("  %-30s tc=%s HIT z=%.1f comp=%s" % (label, tc, hit.impact_point.z, comp.get_name() if comp else "?"))
        return True
    m("  %-30s tc=%s MISS" % (label, tc))
    return False

for tc in (True, False):
    trace(lo["X"], lo["Y"], lo["Z"] + 400, lo["Z"] - 200, "onto_lowest_floor_vertex", tc)
    trace(near["X"], near["Y"], near["Z"] + 400, near["Z"] - 300, "onto_vertex_near_PS10", tc)

# control: trace onto a stock static mesh actor's location
stock = [a for a in actors if a.get_class().get_name() == "StaticMeshActor" and not a.get_actor_label().startswith("COLLISION_")]
m("num stock SMA=%d" % len(stock))
for a in stock[:3]:
    sl = a.get_actor_location()
    trace(sl.x, sl.y, sl.z + 400, sl.z - 400, "onto_stock:" + a.get_actor_label(), True)
m("done")
