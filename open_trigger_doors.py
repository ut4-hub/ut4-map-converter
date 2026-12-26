"""open_trigger_doors.py -- doors a Matinee moves on a trigger stand at their OPEN end key (see door_plan.py for the rule).

The level blueprint that played the matinee is not restored, so the door never moves; where the bytecode proves that
anybody can walk through at any time (lvl_triggers.py) the door is placed open, because passage counts more than the
animation.  Everything else a trigger moves is only reported.

env: MAPPORT_OUTPKG, MAPPORT_JSON (actors.json), MAPPORT_LVLEVENTS (lvl_triggers.py output), MAPPORT_STATUS.
Kinds: a door (one leaf, or a pair of leaves of one matinee: each at its last key, position AND turn), a "rise" (a mesh the matinee only raises: a lift becomes the stock Generic_Lift
with the author's height / time / wait, a plate that fills a gap stands at its upper key when that blocks no path).
Status: DOORS-OPEN <actor> from=(x,y,z) to=(x,y,z) <reason> | LIFT-TWIN <actor> ... | PLATE-OPEN <actor> ... | DOORS-FINDING <actor> <matinee> <volume> <reason> | DOORS-CHECK OK|FAIL ...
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
pend = []
for d in plan["open"]:
    a = live.get(d["actor"]) or live.get("RESTORED_" + d["actor"])
    if a is None:
        m("DOORS-MISSING %s not in the level" % d["actor"]); bad += 1; continue
    loc = a.get_actor_location(); rot = a.get_actor_rotation()
    cur = [loc.x, loc.y, loc.z]
    to_rot = d.get("to_rot")
    rot_same = (to_rot is None) or max(abs(((x - y + 180.0) % 360.0) - 180.0) for x, y in zip(to_rot, (rot.pitch, rot.yaw, rot.roll))) < 2.0
    if max(abs(cur[i] - d["to"][i]) for i in range(3)) < 2.0 and rot_same:
        already += 1; m("DOORS-OPEN %s already at %s" % (d["actor"], d["to"])); continue
    if max(abs(cur[i] - d["from"][i]) for i in range(3)) > 2.0:
        m("DOORS-MISSING %s stands at %s, not at the source pose %s: left alone" % (d["actor"], [round(x, 1) for x in cur], d["from"])); bad += 1; continue
    comp = a.get_component_by_class(unreal.StaticMeshComponent)
    mob = str(comp.get_editor_property("mobility")) if comp is not None else "no component"
    if comp is None or "MOVABLE" not in mob.upper():
        m("DOORS-MISSING %s is not Movable in the level (mobility=%s): a move would change the baked light" % (d["actor"], mob)); bad += 1; continue
    pend.append((d, a, geom(a), None))
# the doorway line of every leaf is swept at the CLOSED pose first, then all leaves of the group move, then every line is swept again (a leaf must not be judged by the
# neighbour that has not moved yet)
pend = [(d, a, g, walk(g)) for d, a, g, _b in pend]
for d, a, g, b0 in pend:
    a.set_actor_location(unreal.Vector(d["to"][0], d["to"][1], d["to"][2]), False, True)
    if d.get("to_rot"):
        a.set_actor_rotation(unreal.Rotator(roll=d["to_rot"][2], pitch=d["to_rot"][0], yaw=d["to_rot"][1]), False)
    moved += 1
for d, a, g, b0 in pend:
    b1 = walk(g)
    m("DOORS-WALK %s along %s at z=%.0f door bounds centre %s extent %s: closed -> blocked by %s; open -> %s" % (d["actor"], g[3], g[2], g[4], g[5], b0, ("BLOCKED by " + b1) if b1 else "clear"))
    if b1:
        walk_bad += 1
    m("DOORS-OPEN %s from=%s to=%s%s %s" % (d["actor"], d["from"], d["to"], (" turn to %s" % d["to_rot"]) if d.get("to_rot") else "", d["reason"]))
# rises: lift (stock Generic_Lift twin) or plate (upper key, only where it fills a gap and blocks nothing)
lifts = plates = 0
for r in plan.get("rises", []):
    a = live.get(r["actor"]) or live.get("RESTORED_" + r["actor"])
    if a is None:
        m("DOORS-MISSING %s not in the level" % r["actor"]); bad += 1; continue
    o, e = a.get_actor_bounds(False)
    top = o.z + e.z
    vz = r.get("volume_z")
    comp = a.get_component_by_class(unreal.StaticMeshComponent)
    mesh = comp.get_editor_property("static_mesh") if comp is not None else None
    if vz is not None and abs(vz - top) <= 300.0 and mesh is not None and r.get("returns"):
        GC = ue.load_class("/Game/RestrictedAssets/Blueprints/Lift/Generic_Lift.Generic_Lift_C")
        before = set(x.get_path_name() for x in ue.actors().get_all_level_actors())
        sc = a.get_actor_scale3d(); loc = a.get_actor_location(); rot = a.get_actor_rotation(); lab = a.get_actor_label()
        ue.actors().destroy_actor(a)
        try:
            n = ue.actors().spawn_actor_from_class(GC, loc, rot)
        except Exception:
            n = next((x for x in ue.actors().get_all_level_actors() if x.get_path_name() not in before and x.get_class() == GC), None)   # the construction script raises without a mesh; the actor exists
        if n is None:
            m("DOORS-MISSING %s: the stock lift could not be spawned" % r["actor"]); bad += 1; continue
        n.set_actor_label(lab)
        for k, v in (("lift_destination", unreal.Vector(0, 0, r["up"])), ("lift_mesh", mesh), ("mesh_scale", sc), ("lift_time", r["seconds"]), ("wait_at_top_time", r["hold"])):
            try:
                n.set_editor_property(k, v)
            except Exception as ex:
                m("LIFT-PROP-FAIL %s %s %r" % (r["actor"], k, ex)); bad += 1
        lifts += 1; moved += 1
        m("LIFT-TWIN %s -> stock Generic_Lift: up %.0f in %.1f s, waits %.1f s at the top, at %s; %s (what starts it: stepping on it, the author's volume %s was at z %.0f; return time = the stock lift's own)" % (r["actor"], r["up"], r["seconds"], r["hold"], [round(loc.x), round(loc.y), round(loc.z)], r["reason"], r["volume"], vz))
    else:
        up_top = top + r["up"]
        why = None
        if vz is None:
            why = "no trigger volume position to compare with"
        elif not (vz - 150.0 <= up_top <= vz + 40.0):
            why = "its upper top surface z %.0f is not at the floor level of the trigger volume (z %.0f): a pillar, not a plate" % (up_top, vz)
        elif r.get("up", 0) < 50:
            why = "rises less than 50 units"
        if why is None:
            # blocks no path: a capsule standing on the upper top must not start inside geometry, the closed pose must have a gap (nothing within 100 below the walking height)
            cx, cy = r["to"][0], r["to"][1]
            h0 = unreal.SystemLibrary.line_trace_single(world, unreal.Vector(cx, cy, up_top + 300.0), unreal.Vector(cx, cy, up_top - 400.0), unreal.TraceTypeQuery.TRACE_TYPE_QUERY1, False, [a], unreal.DrawDebugTrace.NONE, True)
            if h0 is not None and h0.to_tuple()[0] and h0.to_tuple()[4].z > up_top - 40.0:
                why = "something already stands at the upper position (floor at z %.0f): no gap to close" % h0.to_tuple()[4].z
        if why is not None:
            m("DOORS-FINDING %s %s %s plate/lift left where it is: %s" % (r["actor"], r["matinee"], r["volume"], why))
            continue
        a.set_actor_location(unreal.Vector(r["to"][0], r["to"][1], r["to"][2]), False, True)
        plates += 1; moved += 1
        m("PLATE-OPEN %s from=%s to=%s %s (the author's matinee also lowers it again after %.1f s; it stays up here)" % (r["actor"], r["from"], r["to"], r["reason"], r.get("hold", 0) + r["seconds"]))
for f in plan["findings"]:
    m("DOORS-FINDING %s %s %s %s" % (f["actor"], f["matinee"], f["volume"], f["reason"]))
ok = True
if moved:
    ok = bool(ue.save_map(world, PKG)); m("saved map ok=%s" % ok)
m("DOORS-CHECK %s lifts=%d plates=%d moved=%d already_open=%d missing=%d walk_blocked=%d findings=%d triggered_movers=%d" % ("FAIL" if (bad or walk_bad or not ok) else "OK", lifts, plates, moved, already, bad, walk_bad, len(plan["findings"]), plan["moved_by_trigger"]))
m("done")
