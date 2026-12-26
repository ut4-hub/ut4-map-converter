"""probe_rail.py - diagnose the FR-RAILROADS REACH-FAIL edge 1191<->1207.

Questions:
  A. At the 1191 rep point (-3366,-11424,1901): what blocks each direction at
     waist height, and is the blocker VISIBLE (complex line) or INVISIBLE?
  B. Along the lane to (-3312,-14310): where does sweep-floor vanish, and does
     the EYE see floor there (BSP collision hole) or nothing (missing geo)?
  C. Does ANY pawn-walkable route exist between the two node regions with a
     bigger A* budget/box than the gate uses?  -> distinguishes real defect
     from gate false-negative.
"""
import unreal, os, math, heapq
import sys as _sys, os as _os
_f = globals().get('__file__') or ''
for _p in (_os.environ.get('MAPPORT_SCRIPTS') or _os.environ.get('MAPPORT_WORK', ''), _os.path.dirname(_os.path.abspath(_f)) if _f else '', _os.path.dirname(_os.path.dirname(_os.path.abspath(_f))) if _f else ''):
    if _p and _p not in _sys.path: _sys.path.insert(0, _p)
import ue_compat as ue

SF = os.environ.get("MAPPORT_STATUS", (__import__("os").environ.get("MAPPORT_WORK") or "/path/to/work-mapport") + "/probe_rail.txt")
open(SF, "w").close()
def m(s):
    open(SF, "a").write(str(s) + "\n"); unreal.log("PROBE: " + str(s))

world = ue.load_map("/Game/RecoveredMaps/FR-RAILROADS")
eas = ue.actors()
actors = eas.get_all_level_actors()
m("loaded actors=%d" % len(actors))

TQ = unreal.TraceTypeQuery.TRACE_TYPE_QUERY1
PAWN_R = 42.0
DOOR_IGNORE = [a for a in actors
               if "door" in a.get_actor_label().lower()
               or "door" in a.get_class().get_name().lower()]

def line_complex(s, e):
    return unreal.SystemLibrary.line_trace_single(
        world, s, e, TQ, True, DOOR_IGNORE, unreal.DrawDebugTrace.NONE, True)
def sweep_simple(s, e, r=PAWN_R):
    return unreal.SystemLibrary.sphere_trace_single(
        world, s, e, r, TQ, False, DOOR_IGNORE, unreal.DrawDebugTrace.NONE, True)
def hit_z(h):
    if not h: return None
    return h.to_tuple()[4].z
def hit_actor(h):
    if not h: return None
    ht = h.to_tuple()
    a = ht[9]
    try:
        comp = ht[10]
    except Exception:
        comp = None
    lbl = a.get_actor_label() if a else None
    cn = comp.get_name() if comp else None
    return "%s/%s" % (lbl, cn)

def pawn_floor(x, y, zref, up=120.0, down=700.0):
    for r, s_up in ((PAWN_R, up), (20.0, up), (20.0, 55.0)):
        s0 = zref + s_up
        h = sweep_simple(unreal.Vector(x, y, s0), unreal.Vector(x, y, zref - down), r)
        z = hit_z(h)
        if z is not None and z < s0 - 1.0:
            return z - r, hit_actor(h)
    return None, None

def run_probes():
    # ---------- A. directional waist probes at the 1191 rep ---------------------
    for (px, py, pz, tag) in ((-3366.0, -11424.0, 1901.0, "N1191rep"),
                              (-3312.0, -14310.0, 1910.0, "N1207rep")):
        fz, fw = pawn_floor(px, py, pz)
        m("%s floor=%s by=%s" % (tag, ("%.0f" % fz) if fz is not None else "VOID", fw))
        zw = (fz if fz is not None else pz) + 55.0
        for ang in range(0, 360, 45):
            dx = math.cos(math.radians(ang)); dy = math.sin(math.radians(ang))
            qx, qy = px + dx * 120.0, py + dy * 120.0
            h = unreal.SystemLibrary.sphere_trace_single(
                world, unreal.Vector(px, py, zw), unreal.Vector(qx, qy, zw), 25.0,
                TQ, False, DOOR_IGNORE, unreal.DrawDebugTrace.NONE, True)
            lh = line_complex(unreal.Vector(px, py, zw), unreal.Vector(qx, qy, zw))
            m("  %s ang=%3d sweep=%s line=%s" % (tag, ang,
              hit_actor(h) if h else "clear", hit_actor(lh) if lh else "clear"))

    # ---------- B. lane floor scan 1207 -> 1191 ---------------------------------
    sx, sy = -3312.0, -14310.0
    ex, ey = -3366.0, -11424.0
    d = math.hypot(ex - sx, ey - sy)
    n = int(d / 75.0)
    m("LANE scan steps=%d" % n)
    for i in range(n + 1):
        x = sx + (ex - sx) * i / n
        y = sy + (ey - sy) * i / n
        fz, fw = pawn_floor(x, y, 1905.0)
        lh = line_complex(unreal.Vector(x, y, 2025.0), unreal.Vector(x, y, 1205.0))
        lz = hit_z(lh)
        mark = ""
        if fz is None: mark = " <== SWEEP-VOID"
        if i % 4 == 0 or fz is None:
            m("LANE y=%7.0f sweep=%s%s line=%s(%s)%s" % (
                y, ("%.0f" % fz) if fz is not None else "VOID",
                ("/" + fw) if fw else "",
                ("%.0f" % lz) if lz is not None else "MISS",
                hit_actor(lh) if lh else "", mark))

    # ---------- C. big A* between the regions -----------------------------------
    STEP = 75.0
    MAX_STEP = 90.0
    def waist_clear(px, py, qx, qy, z):
        h = unreal.SystemLibrary.sphere_trace_single(
            world, unreal.Vector(px, py, z), unreal.Vector(qx, qy, z), 25.0,
            TQ, False, DOOR_IGNORE, unreal.DrawDebugTrace.NONE, True)
        return (not h), (hit_actor(h) if h else None)
    def try_move(px, py, pz, qx, qy):
        fz, fwho = pawn_floor(qx, qy, pz)
        if fz is None: return None, "VOID", None
        if fz > pz + MAX_STEP: return None, "STEP", fwho
        ok, who = waist_clear(px, py, qx, qy, max(pz, fz) + 55.0)
        if not ok: return None, "WALL", who
        return fz, None, None

    pts_1191 = [(-3366, -11424, 1901), (-2517, -10428, 1891), (-2460, -11046, 1901), (-2388, -11070, 1891)]
    pts_1207 = [(-3312, -14310, 1910), (-2250, -15174, 1931), (-2675, -15188, 2221)]
    goals = []
    for gx, gy, gz in pts_1207:
        fz, _ = pawn_floor(gx, gy, gz, up=200.0, down=400.0)
        if fz is not None: goals.append((gx, gy, fz))
    m("A* goals=%s" % [(round(a), round(b), round(c)) for a, b, c in goals])
    allp = pts_1191 + pts_1207
    x0 = min(p[0] for p in allp) - 800.0; x1 = max(p[0] for p in allp) + 800.0
    y0 = min(p[1] for p in allp) - 800.0; y1 = max(p[1] for p in allp) + 800.0
    sx, sy, sz = pts_1191[0]
    fz0, _ = pawn_floor(sx, sy, sz, up=200.0, down=400.0)
    m("A* start floor=%s box x[%.0f..%.0f] y[%.0f..%.0f]" % (fz0, x0, x1, y0, y1))
    if fz0 is None:
        # start from another 1191 point
        for p in pts_1191[1:]:
            fz0, _ = pawn_floor(p[0], p[1], p[2], up=200.0, down=400.0)
            if fz0 is not None:
                sx, sy = p[0], p[1]; break
    found = False
    if fz0 is not None and goals:
        def key(x, y, z): return (int((x - x0) // STEP), int((y - y0) // STEP), int(z // 50))
        openq = [(0.0, 0.0, float(sx), float(sy), float(fz0))]
        seen = {key(sx, sy, fz0)}
        pops = 0
        NB = [(STEP, 0), (-STEP, 0), (0, STEP), (0, -STEP),
              (STEP, STEP), (STEP, -STEP), (-STEP, STEP), (-STEP, -STEP)]
        best = 1e12
        par = {}
        endk = None
        gatefound = False
        while openq and pops < 60000:
            _, g, px, py, pz = heapq.heappop(openq)
            pops += 1
            hd = min(math.hypot(px - gx, py - gy) for gx, gy, _ in goals)
            best = min(best, hd)
            if hd <= STEP * 1.5:
                found = True
                gz = min(goals, key=lambda G: math.hypot(px - G[0], py - G[1]))[2]
                gatefound = abs(pz - gz) < 250.0
                m("A* ARRIVED at (%.0f,%.0f,z=%.0f) goal_z=%.0f gate_z_ok=%s" % (px, py, pz, gz, gatefound))
                endk = key(px, py, pz)
                break
            for dx, dy in NB:
                qx, qy = px + dx, py + dy
                if not (x0 <= qx <= x1 and y0 <= qy <= y1): continue
                fz, why, who = try_move(px, py, pz, qx, qy)
                if fz is None: continue
                k = key(qx, qy, fz)
                if k in seen: continue
                seen.add(k)
                par[k] = (key(px, py, pz), qx, qy, fz)
                ng = g + math.hypot(dx, dy)
                heapq.heappush(openq, (ng + min(math.hypot(qx - gx, qy - gy) for gx, gy, _ in goals), ng, qx, qy, fz))
        m("A* pops=%d found=%s best_dist_to_goal=%.0f" % (pops, found, best))
        # trace path back
        if endk is not None:
            path = []
            k = endk
            while k in par and len(path) < 500:
                pk, qx, qy, fz = par[k]
                path.append((qx, qy, fz))
                k = pk
            path.reverse()
            m("A* path pts=%d" % len(path))
            for i, (qx, qy, fz) in enumerate(path):
                if i % 5 == 0 or i == len(path) - 1:
                    m("  PATH (%.0f,%.0f,%.0f)" % (qx, qy, fz))
    m("done")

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
        import traceback
        m("PROBE-EXCEPTION %r" % (ex,))
        m(traceback.format_exc())
    m("quitting")
    unreal.SystemLibrary.quit_editor()
_h = unreal.register_slate_post_tick_callback(on_tick)
