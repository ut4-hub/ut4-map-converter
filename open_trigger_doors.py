"""open_trigger_doors.py -- doors a Matinee moves on a trigger stand at their OPEN end key (see door_plan.py for the rule).

The level blueprint that played the matinee is not restored, so the door never moves; where the bytecode proves that
anybody can walk through at any time (lvl_triggers.py) the door is placed open, because passage counts more than the
animation.  Everything else a trigger moves is only reported.

env: MAPPORT_OUTPKG, MAPPORT_JSON (actors.json), MAPPORT_LVLEVENTS (lvl_triggers.py output), MAPPORT_STATUS.
Status: DOORS-OPEN <actor> from=(x,y,z) to=(x,y,z) <reason> | DOORS-FINDING <actor> <matinee> <volume> <reason> | DOORS-CHECK OK|FAIL ...
Idempotent: a door already at its open pose is left alone.  Moves the actor only (Movable, no lighting data change).
"""
import os, sys, json
import unreal
_f = globals().get("__file__") or ""
for _p in reversed((os.environ.get("MAPPORT_LEGS_DIR", ""), os.path.dirname(os.path.abspath(_f)) if _f else "", os.environ.get("MAPPORT_SCRIPTS") or os.environ.get("MAPPORT_WORK", ""))):
    if _p and _p not in sys.path: sys.path.insert(0, _p)
import ue_compat as ue
import door_plan

PKG = os.environ["MAPPORT_OUTPKG"]
SF = os.environ.get("MAPPORT_STATUS", "/tmp/open_trigger_doors.txt")
open(SF, "w").close()
def m(s):
    with open(SF, "a") as fh: fh.write(str(s) + "\n")
    unreal.log("DOORS: " + str(s))

dump = json.load(open(os.environ["MAPPORT_JSON"], encoding="utf-8"))
ev = json.load(open(os.environ["MAPPORT_LVLEVENTS"], encoding="utf-8"))["events"]
plan = door_plan.plan(dump, ev)
world = ue.load_map(PKG)
live = {}
for a in ue.actors().get_all_level_actors():
    try:
        live[a.get_actor_label()] = a
    except Exception:
        pass
moved = already = bad = 0
walk_bad = 0
R, HH = 40.0, 108.0            # UTCharacter's capsule (floor_check.py)
def geom(a):
    """doorway line of a door at its CLOSED pose: (start xy, end xy, capsule centre z, axis letter): through the door along its thin horizontal axis"""
    o, e = a.get_actor_bounds(False)
    ax = 0 if e.x < e.y else 1
    half = (e.x, e.y)[ax]
    a0 = [o.x, o.y]; a1 = [o.x, o.y]
    a0[ax] -= half + 350.0; a1[ax] += half + 350.0
    return a0, a1, o.z - e.z + HH + 12.0, "xy"[ax], (round(o.x), round(o.y), round(o.z)), (round(e.x), round(e.y), round(e.z))
def walk(g):
    """capsule sweep (Pawn profile) along the doorway line: the actor that blocks, or None"""
    a0, a1, z, _ax = g[:4]
    h = unreal.SystemLibrary.capsule_trace_single_by_profile(world, unreal.Vector(a0[0], a0[1], z), unreal.Vector(a1[0], a1[1], z), R, HH, "Pawn", False, [], unreal.DrawDebugTrace.NONE, True)
    t = h.to_tuple() if h else None
    blocker = None
    if t and t[0]:
        try:
            blocker = t[9].get_name() if t[9] else "?"
        except Exception:
            blocker = "?"
        blocker = "%s (initial_overlap=%s time=%.2f at %s)" % (blocker, t[1], t[2], [round(t[4].x), round(t[4].y), round(t[4].z)])
    return blocker
for d in plan["open"]:
    a = live.get(d["actor"]) or live.get("RESTORED_" + d["actor"])
    if a is None:
        m("DOORS-MISSING %s not in the level" % d["actor"]); bad += 1; continue
    loc = a.get_actor_location()
    cur = [loc.x, loc.y, loc.z]
    if max(abs(cur[i] - d["to"][i]) for i in range(3)) < 2.0:
        already += 1; m("DOORS-OPEN %s already at %s" % (d["actor"], d["to"])); continue
    if max(abs(cur[i] - d["from"][i]) for i in range(3)) > 2.0:
        m("DOORS-MISSING %s stands at %s, not at the source pose %s: left alone" % (d["actor"], [round(x, 1) for x in cur], d["from"])); bad += 1; continue
    comp = a.get_component_by_class(unreal.StaticMeshComponent)
    mob = str(comp.get_editor_property("mobility")) if comp is not None else "no component"
    if comp is None or "MOVABLE" not in mob.upper():
        m("DOORS-MISSING %s is not Movable in the level (mobility=%s): a move would change the baked light" % (d["actor"], mob)); bad += 1; continue
    g = geom(a); b0 = walk(g)
    a.set_actor_location(unreal.Vector(d["to"][0], d["to"][1], d["to"][2]), False, True)
    moved += 1
    b1 = walk(g)
    m("DOORS-WALK %s along %s at z=%.0f door bounds centre %s extent %s: closed -> blocked by %s; open -> %s" % (d["actor"], g[3], g[2], g[4], g[5], b0, ("BLOCKED by " + b1) if b1 else "clear"))
    if b1:
        walk_bad += 1
    m("DOORS-OPEN %s from=%s to=%s %s" % (d["actor"], d["from"], d["to"], d["reason"]))
for f in plan["findings"]:
    m("DOORS-FINDING %s %s %s %s" % (f["actor"], f["matinee"], f["volume"], f["reason"]))
ok = True
if moved:
    ok = bool(ue.save_map(world, PKG)); m("saved map ok=%s" % ok)
m("DOORS-CHECK %s moved=%d already_open=%d missing=%d walk_blocked=%d findings=%d triggered_movers=%d" % ("FAIL" if (bad or walk_bad or not ok) else "OK", moved, already, bad, walk_bad, len(plan["findings"]), plan["moved_by_trigger"]))
m("done")
