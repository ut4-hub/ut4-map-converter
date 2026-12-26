import unreal, json
import sys as _sys, os as _os
_f = globals().get('__file__') or ''
for _p in (_os.environ.get('MAPPORT_SCRIPTS') or _os.environ.get('MAPPORT_WORK', ''), _os.path.dirname(_os.path.abspath(_f)) if _f else '', _os.path.dirname(_os.path.dirname(_os.path.abspath(_f))) if _f else ''):
    if _p and _p not in _sys.path: _sys.path.insert(0, _p)
import ue_compat as ue
SF = (__import__("os").environ.get("MAPPORT_WORK") or "/path/to/work-mapport") + "/verify2b.txt"
open(SF, "w").close()
def m(s):
    with open(SF, "a") as f:
        f.write(str(s) + "\n"); f.flush()
    unreal.log("VERIFY2B: " + str(s))

PKG = "/Game/RecoveredMaps/FR-Morbias"
JSON_IN = (__import__("os").environ.get("MAPPORT_WORK") or "/path/to/work-mapport") + "/FR-Morbias-actors.json"

ue.load_map(PKG)
eas = ue.actors()
actors = eas.get_all_level_actors()
coll = [a for a in actors if a.get_actor_label().startswith("COLLISION_")]
for a in coll:
    try:
        smc = a.static_mesh_component
        sm = smc.get_static_mesh()
        bs = sm.get_editor_property("body_setup")
        ctf = bs.get_editor_property("collision_trace_flag") if bs else None
        ce = smc.get_collision_enabled()
        m("%s mesh=%s trace_flag=%s collision_enabled=%s" % (a.get_actor_label(), sm.get_name(), ctf, ce))
    except Exception as ex:
        m("%s info err %r" % (a.get_actor_label(), ex))

world = ue.editor_world()
exports = json.load(open(JSON_IN))
starts = [e for e in exports if "PlayerStart" in e.get("Type", "")]
def loc_of(e):
    for c in exports:
        if c.get("Outer") == e.get("Name") and c.get("Type") == "CapsuleComponent":
            rl = (c.get("Properties", {}) or {}).get("RelativeLocation") or {}
            return (float(rl.get("X", 0)), float(rl.get("Y", 0)), float(rl.get("Z", 0)))
    return None
hits = 0; tested = 0
for e in starts:
    L = loc_of(e)
    if not L:
        continue
    tested += 1
    start = unreal.Vector(L[0], L[1], L[2] + 250.0)
    end = unreal.Vector(L[0], L[1], L[2] - 600.0)
    try:
        hit = unreal.SystemLibrary.line_trace_single(
            world, start, end, unreal.TraceTypeQuery.TRACE_TYPE_QUERY1,
            False, [], unreal.DrawDebugTrace.NONE, True)
    except Exception as ex:
        m("trace %s ERR %r" % (e.get("Name"), ex)); continue
    if hit:
        hits += 1
        m("trace %-20s HIT impact_z=%.1f (start_z=%.1f)" % (e.get("Name"), hit.impact_point.z, L[2] + 250))
    else:
        m("trace %-20s MISS" % e.get("Name"))
m("TRACE RESULT: %d/%d player-start down-traces hit collision" % (hits, tested))
m("done")
