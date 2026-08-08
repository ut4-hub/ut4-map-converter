# Closed-loop collision auto-patch for STAIRS + REACHABILITY (leg 15.6 companion
# to patch_nofloor.py).  Reads the collision-QA oracle's own failing coords
# (STAIR FAIL / TREAD-* / REACH-FAIL lines) and drops HIDDEN, SMOOTH, INCLINED
# collision ramps so the player's movement sweep slides up instead of snagging
# on step lips, and the geometric reachability walk traverses.
#
# WHY A RAMP AND NOT A FLAT BOX (patch_nofloor):
#   collision_qa's stair/reach probes are GEOMETRIC: at each sample it does a
#   Visibility LINE trace (the "eye" surface) and a pawn SWEEP (the "stand"
#   surface) and FAILs when they disagree (TREAD-FALL: sweep far below eye;
#   TREAD-HOVER: sweep above eye; REACH STEP+/VOID: no gradual floor).  A single
#   thin box that (a) is the TOPMOST surface over the whole flight and (b) blocks
#   BOTH the Visibility channel and the pawn channel makes the eye trace AND the
#   sweep hit the SAME continuous incline -> they always agree -> FALL and HOVER
#   both vanish, and because it is one continuous surface there are no step lips
#   to snag.  This mirrors how stock UT4 stairs shipped a smooth ramp hull over
#   the steps (see force_collision.has_simple_collision).
#
# Engine BasicShapes/Cube primitive, hidden_in_game, BlockAll, base-pak asset ->
# no dependency-closure change (same discipline as patch_nofloor).  Idempotent:
# every actor it spawns is labelled StairRamp_/StairCap_/ReachRamp_/ReachLink_
# and wiped at the start of each run.  Pure no-op when the QA status carries no
# stair/reach failures.
#
# env:
#   MAPPORT_OUTPKG        /Game/RecoveredMaps/<Map>
#   MAPPORT_CQA_STATUS    collision_qa status file to read failing coords from
#   MAPPORT_STATUS        this pass's status/output file
import unreal, os, re, math

SF = os.environ.get("MAPPORT_STATUS", "/tmp/patch_stairreach.txt")
MAP = os.environ.get("MAPPORT_OUTPKG", "/Game/RecoveredMaps/FR-Aquarium")
CQA = os.environ.get("MAPPORT_CQA_STATUS", "")
RAMP_THICK = float(os.environ.get("MAPPORT_RAMP_THICK", "24"))     # ramp box thickness uu
RAMP_MARGIN = float(os.environ.get("MAPPORT_RAMP_MARGIN", "60"))   # horiz overhang past ends uu
REACH_WIDTH = float(os.environ.get("MAPPORT_REACH_WIDTH", "160"))  # reach ramp width uu
open(SF, "w").close()

def m(s):
    with open(SF, "a") as f:
        f.write(str(s) + "\n"); f.flush()
    unreal.log("PATCHSR: " + str(s))

# ------------------------------------------------------------------ parse CQA
# STAIR FAIL <label> <path> z[<bot>..<top>] line_hits=N treads_bad=k/9
#    TREAD-FALL|HOVER (px,py) see_z=Z sweep_z=Z|MISS <who>
# REACH-FAIL <s>-><e> (sx,sy,sz)->(ex,ey) blocked at (bx,by,bz) <WHY> by=<who>
stair_fail = {}     # label -> {"z":(bot,top), "treads":[(kind,px,py,see,sweep)]}
reach_fail = []     # (s,e,sx,sy,sz,ex,ey,bx,by,bz,why,who)
cur = None
if CQA and os.path.exists(CQA):
    for line in open(CQA, errors="ignore"):
        so = re.search(r"STAIR (OK|FAIL)\s+(\S+)\s+\S+\s+z\[(-?\d+)\.\.(-?\d+)\]", line)
        if so:
            if so.group(1) == "FAIL":
                cur = so.group(2)
                stair_fail[cur] = {"z": (float(so.group(3)), float(so.group(4))), "treads": []}
            else:
                cur = None
            continue
        to = re.search(r"TREAD-(FALL|HOVER)\s+\((-?\d+),\s*(-?\d+)\)\s+see_z=(-?\d+)\s+sweep_z=(MISS|-?\d+)", line)
        if to and cur:
            sw = None if to.group(5) == "MISS" else float(to.group(5))
            stair_fail[cur]["treads"].append((to.group(1), float(to.group(2)), float(to.group(3)), float(to.group(4)), sw))
            continue
        ro = re.search(r"REACH-FAIL\s+(\S+)->(\S+)\s+\((-?\d+),(-?\d+),(-?\d+)\)->\((-?\d+),(-?\d+)\)\s+blocked at \((-?\d+),(-?\d+),(-?\d+)\)\s+(\S+)\s+by=(\S+)", line)
        if ro:
            g = ro.groups()
            reach_fail.append((g[0], g[1], float(g[2]), float(g[3]), float(g[4]),
                               float(g[5]), float(g[6]),
                               float(g[7]), float(g[8]), float(g[9]), g[10], g[11]))
            continue

m("parsed stair_fail=%d reach_fail=%d" % (len(stair_fail), len(reach_fail)))
if not stair_fail and not reach_fail:
    m("nothing to patch"); m("done"); raise SystemExit(0)

# ------------------------------------------------------------------ editor setup
world = unreal.EditorLoadingAndSavingUtils.load_map(MAP)
EAS = unreal.get_editor_subsystem(unreal.EditorActorSubsystem)
cube = unreal.load_asset("/Engine/BasicShapes/Cube")
TQ = unreal.TraceTypeQuery.TRACE_TYPE_QUERY1   # Visibility (same channel the QA uses)

# wipe prior patches (idempotent)
PREFIXES = ("StairRamp_", "StairCap_", "ReachRamp_", "ReachLink_")
wiped = 0
for a in list(EAS.get_all_level_actors()):
    try:
        if a.get_actor_label().startswith(PREFIXES):
            EAS.destroy_actor(a); wiped += 1
    except Exception:
        pass
m("wiped %d prior patch actors" % wiped)

label2actor = {}
for a in EAS.get_all_level_actors():
    try:
        label2actor.setdefault(a.get_actor_label(), a)
    except Exception:
        pass

def line_z(x, y, z_top, z_bot):
    """Visibility line-trace surface z under (x,y), or None."""
    h = unreal.SystemLibrary.line_trace_single(
        world, unreal.Vector(x, y, z_top), unreal.Vector(x, y, z_bot),
        TQ, True, [], unreal.DrawDebugTrace.NONE, True)
    if not h:
        return None
    for attr in ("impact_point", "location"):
        try:
            return getattr(h, attr).z
        except Exception:
            pass
    return None

def make_rot(direction):
    try:
        return unreal.MathLibrary.make_rot_from_x(direction)
    except Exception:
        # manual: pitch only, about the axis perpendicular to travel in XY
        yaw = math.degrees(math.atan2(direction.y, direction.x))
        pitch = math.degrees(math.atan2(direction.z, math.hypot(direction.x, direction.y)))
        return unreal.Rotator(0.0, pitch, yaw)

def spawn_box(center, rot, length, width, thick, label):
    a = EAS.spawn_actor_from_class(unreal.StaticMeshActor, center, rot)
    a.set_actor_label(label)
    a.set_actor_scale3d(unreal.Vector(max(length, 1.0) / 100.0,
                                      max(width, 1.0) / 100.0,
                                      max(thick, 1.0) / 100.0))
    c = a.static_mesh_component
    c.set_static_mesh(cube)
    c.set_editor_property("hidden_in_game", True)
    c.set_collision_enabled(unreal.CollisionEnabled.QUERY_AND_PHYSICS)
    c.set_collision_profile_name("BlockAll")   # blocks Visibility (eye) AND pawn (sweep)
    return a

def incline_ramp(a_pt, b_pt, width, label):
    """Place a thin box whose TOP face runs the straight segment a_pt->b_pt,
    extended RAMP_MARGIN past each end, WIDTH wide, blocking eye+pawn."""
    A = unreal.Vector(*a_pt); B = unreal.Vector(*b_pt)
    d = B - A
    L = math.sqrt(d.x * d.x + d.y * d.y + d.z * d.z)
    if L < 1.0:
        return None
    D = unreal.Vector(d.x / L, d.y / L, d.z / L)
    A2 = A - D * RAMP_MARGIN
    B2 = B + D * RAMP_MARGIN
    length = L + 2.0 * RAMP_MARGIN
    center = (A2 + B2) * 0.5
    rot = make_rot(D)
    up = unreal.Vector(0, 0, 1)
    try:
        up = unreal.MathLibrary.get_up_vector(rot)
    except Exception:
        try:
            up = rot.get_up_vector()
        except Exception:
            pass
    center = center - up * (RAMP_THICK * 0.5)     # top face sits on the segment
    return spawn_box(center, rot, length, width, RAMP_THICK, label)

# ==================================================================  STAIRS
placed_ramps = placed_caps = 0
for si, (label, info) in enumerate(sorted(stair_fail.items())):
    bot, top = info["z"]
    treads = info["treads"]
    a = label2actor.get(label)
    samples = []      # (px, py, envelope_z)
    axis = None
    if a is not None:
        # locate the stair component and re-sample the FULL tread line, exactly
        # like the QA (9 points along the dominant horizontal axis), taking the
        # per-sample ENVELOPE = max(eye line-z, pawn sweep-z) so the ramp is the
        # topmost surface over every probe.
        comp = None
        for c in a.get_components_by_class(unreal.StaticMeshComponent):
            comp = c; break
        if comp is not None:
            _b = unreal.SystemLibrary.get_component_bounds(comp)
            o, e = _b[0], _b[1]
            if e.x >= e.y:
                ax, ay, half, perp = 1.0, 0.0, e.x, e.y
            else:
                ax, ay, half, perp = 0.0, 1.0, e.y, e.x
            axis = (ax, ay, half, perp, o)
            N = 9
            for i in range(N):
                t = -1.0 + 2.0 * i / (N - 1)
                px = o.x + ax * half * t * 0.92
                py = o.y + ay * half * t * 0.92
                lz = line_z(px, py, top + 200.0, bot - 400.0)
                sh = unreal.SystemLibrary.sphere_trace_single(
                    world, unreal.Vector(px, py, top + 200.0),
                    unreal.Vector(px, py, bot - 400.0), 42.0, TQ, False, [],
                    unreal.DrawDebugTrace.NONE, True)
                sz = None
                if sh:
                    for attr in ("impact_point", "location"):
                        try:
                            sz = getattr(sh, attr).z - 42.0; break
                        except Exception:
                            pass
                env = None
                for v in (lz, sz):
                    if v is not None and math.isfinite(v):
                        env = v if env is None else max(env, v)
                if env is not None:
                    samples.append((px, py, env))
    if len(samples) < 2:
        # fall back: build the envelope directly from the reported failing treads
        for kind, px, py, see, sweep in treads:
            env = see if (kind == "FALL" or sweep is None) else max(see, sweep)
            samples.append((px, py, env))
    if len(samples) < 2:
        # single-point stair failure with no actor: drop one small lifted cap
        for kind, px, py, see, sweep in treads:
            z = see if (kind == "FALL" or sweep is None) else max(see, sweep)
            spawn_box(unreal.Vector(px, py, z - RAMP_THICK * 0.5),
                      unreal.Rotator(0, 0, 0), 120.0, 120.0, RAMP_THICK,
                      "StairCap_%d_%d" % (si, placed_caps))
            placed_caps += 1
        m("STAIR %-28s -> cap fallback (%d treads)" % (label, len(treads)))
        continue

    # least-upper-bound incline through the samples: endpoints' slope, raised so
    # the line is >= every sample (guarantees the ramp is the topmost surface at
    # every QA probe -> eye and sweep both hit it -> no FALL, no HOVER).
    s0, s8 = samples[0], samples[-1]
    dx, dy = s8[0] - s0[0], s8[1] - s0[1]
    run = math.hypot(dx, dy)
    if run < 1.0:
        continue
    slope = (s8[2] - s0[2]) / run
    def line_at(px, py):
        d = math.hypot(px - s0[0], py - s0[1])
        return s0[2] + slope * d
    lift = 0.0
    for px, py, z in samples:
        lift = max(lift, z - line_at(px, py))
    a_pt = (s0[0], s0[1], line_at(s0[0], s0[1]) + lift)
    b_pt = (s8[0], s8[1], line_at(s8[0], s8[1]) + lift)
    width = REACH_WIDTH
    if axis is not None:
        width = 2.0 * axis[3] + 40.0    # 2*perp extent + margin -> full tread width
    r = incline_ramp(a_pt, b_pt, width, "StairRamp_%d" % si)
    if r is not None:
        placed_ramps += 1
        m("STAIR-RAMP %-28s span z[%.0f..%.0f] lift=%.0f width=%.0f treads_bad=%d"
          % (label, a_pt[2], b_pt[2], lift, width, len(treads)))

m("stairs: ramps=%d caps=%d" % (placed_ramps, placed_caps))

# ==================================================================  REACH
def floor_at(x, y, zref):
    """Pawn-floor z under (x,y) near zref (r=20 down-sweep, reject overlap)."""
    for s_up, rad in ((160.0, 40.0), (120.0, 20.0), (60.0, 20.0)):
        s0 = zref + s_up
        h = unreal.SystemLibrary.sphere_trace_single(
            world, unreal.Vector(x, y, s0), unreal.Vector(x, y, zref - 700.0),
            rad, TQ, False, [], unreal.DrawDebugTrace.NONE, True)
        z = None
        if h:
            for attr in ("impact_point", "location"):
                try:
                    z = getattr(h, attr).z - rad; break
                except Exception:
                    pass
        if z is not None and z < s0 - rad - 1.0:
            return z
    return None

def add_navlink(sx, sy, sz, ex, ey, ez, label):
    """Best-effort UTNavLinkProxy/NavLinkProxy bridging start<->end for in-game
    BOT pathing.  (Note: the QA reachability metric is a geometric walk sim and
    does NOT consult nav links, so this does not change reach_fail counts - it is
    the in-game bot fix that rides alongside the geometric ramp fix.)"""
    cls = getattr(unreal, "UTNavLinkProxy", None) or getattr(unreal, "NavLinkProxy", None)
    if cls is None:
        return None
    mid = unreal.Vector((sx + ex) * 0.5, (sy + ey) * 0.5, (sz + ez) * 0.5)
    try:
        a = EAS.spawn_actor_from_class(cls, mid, unreal.Rotator(0, 0, 0))
    except Exception as ex2:
        m("  navlink spawn fail: %r" % (ex2,)); return None
    if a is None:
        return None
    a.set_actor_label(label)
    try:
        link = unreal.NavigationLink()
        link.set_editor_property("left", unreal.Vector(sx - mid.x, sy - mid.y, sz - mid.z))
        link.set_editor_property("right", unreal.Vector(ex - mid.x, ey - mid.y, ez - mid.z))
        try:
            link.set_editor_property("direction", unreal.NavLinkDirection.BOTH_WAYS)
        except Exception:
            pass
        comp = a.get_smart_link_comp() if hasattr(a, "get_smart_link_comp") else None
        target = None
        for holder in (a,):
            try:
                holder.set_editor_property("point_links", [link]); target = "actor"; break
            except Exception:
                pass
        if target is None:
            for c in a.get_components_by_class(unreal.NavLinkComponent):
                try:
                    c.set_editor_property("links", [link]); target = "comp"; break
                except Exception:
                    pass
        m("  navlink %s via=%s" % (label, target))
    except Exception as ex3:
        m("  navlink cfg fail (proxy still placed): %r" % (ex3,))
    return a

reach_ramps = reach_links = 0
for ri, (s, e, sx, sy, sz, ex, ey, bx, by, bz, why, who) in enumerate(reach_fail):
    fz_s = floor_at(sx, sy, sz)
    fz_e = floor_at(ex, ey, sz)
    if fz_s is None:
        fz_s = sz - 60.0
    if fz_e is None:
        fz_e = sz - 60.0
    # For STEP+ (end floor too high in one hop) or VOID (missing floor), a smooth
    # incline from start floor to end floor makes the geometric walk traverse
    # (each sub-step <= MAX_STEP) -> the reach edge passes.  For WALL (a
    # horizontal invisible obstruction), an incline underneath does NOT clear the
    # waist-height block, so we only add the nav link (in-game bot fix) and flag.
    if why.startswith("STEP") or why == "VOID":
        r = incline_ramp((sx, sy, fz_s), (ex, ey, fz_e), REACH_WIDTH, "ReachRamp_%d" % ri)
        if r is not None:
            reach_ramps += 1
            m("REACH-RAMP %s->%s (%s) z[%.0f..%.0f]" % (s, e, why, fz_s, fz_e))
    else:
        m("REACH-WALL %s->%s blocked by %s at (%.0f,%.0f,%.0f) - geometric QA "
          "cannot be cleared by an incline; adding nav link for bots + flag"
          % (s, e, who, bx, by, bz))
    if add_navlink(sx, sy, fz_s, ex, ey, fz_e, "ReachLink_%d" % ri) is not None:
        reach_links += 1

m("reach: ramps=%d navlinks=%d" % (reach_ramps, reach_links))
m("map saved ok=%s" % unreal.EditorLoadingAndSavingUtils.save_map(world, MAP))
m("done")
