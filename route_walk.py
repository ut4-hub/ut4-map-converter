"""route_walk.py - explicit player-capsule walk-sim of a map ROUTE, both
directions, in the ticking editor (MAPPORT_MAINLOOP=1 via run_editor_mainloop).

Waypoints = the ORIGINAL map's reachspec JumpStart points (author-walkable
ground truth) inside a lane box, ordered along the lane axis; the sim walks
waypoint to waypoint with pawn mechanics (floor-snapped 75uu steps, step-up
<= 60uu, drops allowed, waist-sphere clearance), A* fallback around local
obstacles, then walks the whole route in REVERSE.

env:
  MAPPORT_OUTPKG   /Game/RecoveredMaps/<Map>
  MAPPORT_JSON     original dump json
  MAPPORT_STATUS   output file
  MAPPORT_LANES    lanes spec "name:x0,x1,y0,y1[;name:...]" (order along -Y)
"""
import unreal, os, math, json, heapq
import sys as _sys, os as _os
_f = globals().get('__file__') or ''
for _p in (_os.environ.get('MAPPORT_SCRIPTS') or _os.environ.get('MAPPORT_WORK', ''), _os.path.dirname(_os.path.abspath(_f)) if _f else '', _os.path.dirname(_os.path.dirname(_os.path.abspath(_f))) if _f else ''):
    if _p and _p not in _sys.path: _sys.path.insert(0, _p)
import ue_compat as ue

PKG = os.environ.get("MAPPORT_OUTPKG", "/Game/RecoveredMaps/FR-Horus_WIP03")
SF = os.environ.get("MAPPORT_STATUS", (__import__("os").environ.get("MAPPORT_WORK") or "/path/to/work-mapport") + "/route_walk.txt")
DUMP_JSON = os.environ.get("MAPPORT_JSON", (__import__("os").environ.get("MAPPORT_WORK") or "/path/to/work-mapport") + "/FR-Horus_WIP03-actors.json")
LANES = os.environ.get(
    "MAPPORT_LANES",
    # right lane: defender spawn side -> east staircase -> far-right door22
    # left lane: mirror route to far-left door21
    "RIGHT:1500,3300,-10400,600;LEFT:-3300,-1500,-10400,600")
open(SF, "w").close()
def m(s):
    open(SF, "a").write(str(s) + "\n"); unreal.log("RW: " + str(s))

world = ue.load_map(PKG)
TQ = unreal.TraceTypeQuery.TRACE_TYPE_QUERY1
PAWN_R = 42.0
MAX_STEP = 60.0
STEP = 75.0

def hit_z(h):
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

def hit_actor_name(h):
    for attr in ("component", "hit_component"):
        try:
            c = getattr(h, attr)
            if c:
                return c.get_outer().get_name()
        except Exception:
            pass
    return "?"

eas = ue.actors()
_actors = eas.get_all_level_actors()
# doors are dynamic (open in play); ignore for route sim
DOOR_IGNORE = [a for a in _actors
               if "door" in a.get_actor_label().lower()
               or "door" in a.get_class().get_name().lower()]
_nm2lb = {}
for a in _actors:
    _nm2lb[a.get_name()] = a.get_actor_label()

def sweep(start, end, r=PAWN_R):
    return unreal.SystemLibrary.sphere_trace_single(
        world, start, end, r, TQ, False, DOOR_IGNORE, unreal.DrawDebugTrace.NONE, True)

def pawn_floor(x, y, zref, up=120.0, down=700.0):
    # reject initial-overlap readings (sweep touching an arch/wall at start
    # reports start_z = phantom raised floor); retry narrower/lower
    for r, s_up in ((PAWN_R, up), (20.0, up), (20.0, 55.0)):
        s0 = zref + s_up
        h = sweep(unreal.Vector(x, y, s0), unreal.Vector(x, y, zref - down), r)
        z = hit_z(h)
        if z is None:
            return None, None
        if z < s0 - 1.0:
            nm = hit_actor_name(h)
            return z - r, "%s(%s)" % (nm, _nm2lb.get(nm, "?"))
    return None, None

def try_move(px, py, pz, qx, qy):
    fz, fwho = pawn_floor(qx, qy, pz)
    if fz is None:
        return None, "VOID", None
    if fz > pz + MAX_STEP:
        return None, "STEP+%.0f" % (fz - pz), fwho
    z = max(pz, fz) + 55.0
    h = unreal.SystemLibrary.sphere_trace_single(
        world, unreal.Vector(px, py, z), unreal.Vector(qx, qy, z), 25.0,
        TQ, False, DOOR_IGNORE, unreal.DrawDebugTrace.NONE, True)
    if h:
        nm = hit_actor_name(h)
        return None, "WALL", "%s(%s)" % (nm, _nm2lb.get(nm, "?"))
    return fz, None, None

def walk_direct(sx, sy, sz0, ex, ey):
    d = math.hypot(ex - sx, ey - sy)
    n = max(1, int(d / STEP))
    px, py, pz = sx, sy, sz0
    worst = 0.0
    for i in range(1, n + 1):
        qx = sx + (ex - sx) * i / n
        qy = sy + (ey - sy) * i / n
        fz, why, who = try_move(px, py, pz, qx, qy)
        if fz is None:
            return (px, py, pz, why, who), worst
        worst = max(worst, fz - pz)
        px, py, pz = qx, qy, fz
    return None, worst

def walk_astar(sx, sy, sz0, ex, ey, ez):
    x0 = min(sx, ex) - 450.0; x1 = max(sx, ex) + 450.0
    y0 = min(sy, ey) - 450.0; y1 = max(sy, ey) + 450.0
    def key(x, y, z):
        return (int((x - x0) // STEP), int((y - y0) // STEP), int(z // 50))
    openq = [(0.0, 0.0, sx, sy, sz0)]
    seen = {key(sx, sy, sz0)}
    pops = 0
    NB = [(STEP, 0), (-STEP, 0), (0, STEP), (0, -STEP),
          (STEP, STEP), (STEP, -STEP), (-STEP, STEP), (-STEP, -STEP)]
    while openq and pops < 4000:
        _, g, px, py, pz = heapq.heappop(openq)
        pops += 1
        if math.hypot(px - ex, py - ey) <= STEP * 1.5 and abs(pz - ez) < 250.0:
            return True
        for dx, dy in NB:
            qx, qy = px + dx, py + dy
            if not (x0 <= qx <= x1 and y0 <= qy <= y1):
                continue
            fz, why, who = try_move(px, py, pz, qx, qy)
            if fz is None:
                continue
            k = key(qx, qy, fz)
            if k in seen:
                continue
            seen.add(k)
            ng = g + math.hypot(dx, dy)
            heapq.heappush(openq, (ng + math.hypot(qx - ex, qy - ey), ng, qx, qy, fz))
    return False

def run_probes():
    dump = json.load(open(DUMP_JSON, encoding="utf-8"))
    node_names = set(a.get("Name") for a in dump if a.get("Type") == "UTPathNode")
    pts = []
    for a in dump:
        if a.get("Outer") in node_names and str(a.get("Type", "")).startswith("UTReachSpec"):
            js = (a.get("Properties") or {}).get("JumpStart")
            if isinstance(js, dict) and "X" in js:
                pts.append((js["X"], js["Y"], js["Z"]))
    m("stood-here points: %d" % len(pts))
    overall_fail = 0
    for lane in LANES.split(";"):
        name, box = lane.split(":")
        x0, x1, y0, y1 = [float(v) for v in box.split(",")]
        sel = [p for p in pts if x0 <= p[0] <= x1 and y0 <= p[1] <= y1]
        sel.sort(key=lambda p: -p[1])   # walk toward -Y (defender crossing)
        # thin to ~350uu spacing along the lane
        way = []
        for p in sel:
            if not way or math.hypot(p[0] - way[-1][0], p[1] - way[-1][1]) >= 350.0:
                way.append(p)
        m("LANE %s box x[%.0f,%.0f] y[%.0f,%.0f]: %d pts -> %d waypoints"
          % (name, x0, x1, y0, y1, len(sel), len(way)))
        if len(way) < 2:
            m("LANE %s SKIP (not enough waypoints)" % name)
            continue
        for direction in ("FWD", "REV"):
            seq = way if direction == "FWD" else list(reversed(way))
            px, py = seq[0][0], seq[0][1]
            pz, _ = pawn_floor(px, py, seq[0][2], up=200.0, down=400.0)
            if pz is None:
                m("LANE %s %s: start point has no floor!" % (name, direction))
                overall_fail += 1
                continue
            hops_ok = 0
            fail = None
            for w in seq[1:]:
                ez, _ = pawn_floor(w[0], w[1], w[2], up=200.0, down=400.0)
                if ez is None:
                    m("  %s %s waypoint (%.0f,%.0f,%.0f) NO FLOOR" % (name, direction, w[0], w[1], w[2]))
                    fail = ("NOFLOOR", w)
                    break
                blk, worst = walk_direct(px, py, pz, w[0], w[1])
                if blk is not None:
                    bx, by, bz, why, who = blk
                    if walk_astar(px, py, pz, w[0], w[1], ez):
                        m("  %s %s hop ok via A* (direct blocked %s by %s at %.0f,%.0f,%.0f)"
                          % (name, direction, why, who, bx, by, bz))
                    else:
                        m("  %s %s BLOCKED (%.0f,%.0f,%.0f)->(%.0f,%.0f) %s by=%s"
                          % (name, direction, bx, by, bz, w[0], w[1], why, who))
                        fail = (why, w)
                        break
                px, py, pz = w[0], w[1], ez
                hops_ok += 1
            if fail:
                overall_fail += 1
                m("LANE %s %s: FAIL after %d/%d hops (%s)" % (name, direction, hops_ok, len(seq) - 1, fail[0]))
            else:
                m("LANE %s %s: TRAVERSED all %d hops OK" % (name, direction, hops_ok))
    m("ROUTE-WALK: %s lanes_failed=%d" % ("PASS" if overall_fail == 0 else "FAIL", overall_fail))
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
