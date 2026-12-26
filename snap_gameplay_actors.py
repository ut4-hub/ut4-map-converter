"""snap_gameplay_actors.py -- generic gameplay-actor sanity for Blitz/CTF maps.

Two fixes, both generic + safe (no-op when not applicable):

A. Flag spawner / delivery point / CTF flag bases: REPORT ONLY (trace floor and nav
   floor under each base).  The leg no longer moves an objective: the objective leg
   and the faithful restore own those.

B. TEAM-ASSIGN player starts: a UTTeamPlayerStart with no valid team (dump had
   TeamNum=None -> class default 255/NoTeam) breaks that team's spawning + flag
   logic.  Assign each teamless start the team of the NEAREST team-tagged flag
   base (spawner=0/red, delivery=1/blue; CTF red/blue) so both teams spawn.

C. Lift a player start whose capsule is sunk into the floor (trace on the flushed
   collision scene; nav mesh only where nothing answers).

env: MAPPORT_OUTPKG, MAPPORT_STATUS, MAPPORT_SNAP_CHECK=1 (read-only), MAPPORT_SNAP_PREV
"""
import unreal, os
import sys as _sys, os as _os
_f = globals().get('__file__') or ''
for _p in (_os.environ.get('MAPPORT_SCRIPTS') or _os.environ.get('MAPPORT_WORK', ''), _os.path.dirname(_os.path.abspath(_f)) if _f else '', _os.path.dirname(_os.path.dirname(_os.path.abspath(_f))) if _f else ''):
    if _p and _p not in _sys.path: _sys.path.insert(0, _p)
import ue_compat as ue

PKG = os.environ.get("MAPPORT_OUTPKG", "/Game/RecoveredMaps/FR-ChocolateFactory")
SF = os.environ.get("MAPPORT_STATUS", "/tmp/snap_gameplay_actors.txt")
SNAP_MARGIN = float(os.environ.get("MAPPORT_BASE_FLOOR_MARGIN", "8"))
open(SF, "w").close()
def m(s):
    with open(SF, "a") as f: f.write(str(s) + "\n"); f.flush()
    unreal.log("SNAP: " + str(s))

world = ue.load_map(PKG)
eas = ue.actors()
# a commandlet has no collision scene until asset compilation is flushed: every trace of this leg returned nothing
# and the nav mesh stood in for the floor (HANDOFF "blind commandlet traces")
SCENE = ue.world_ready_for_traces(world, m)
CHECK = os.environ.get("MAPPORT_SNAP_CHECK", "0") == "1"      # read-only: decisions are printed, nothing moved or saved
# MAPPORT_SNAP_PREV=<an earlier <Map>_snap.txt>: in check mode a start that run lifted is judged at the Z it had then
PREV_Z = {}
if CHECK and os.path.exists(os.environ.get("MAPPORT_SNAP_PREV", "")):
    import re as _re
    for _l in open(os.environ["MAPPORT_SNAP_PREV"], errors="ignore"):
        _mo = _re.match(r"start-lift (\S+) Z (-?[\d.]+) -> (-?[\d.]+) \(floor (-?[\d.]+)", _l)
        if _mo: PREV_Z[_mo.group(1)] = (float(_mo.group(2)), float(_mo.group(3)), float(_mo.group(4)))
NS = unreal.NavigationSystemV1
TQ = unreal.TraceTypeQuery.TRACE_TYPE_QUERY1

BASE_CLASSES = ("BlitzFlagSpawner", "BlitzDeliveryPoint", "CTFFlagBase", "FlagBase")
# An objective is anything that derives from the game's objective base class (AUTGameObjective: Flag Run spawner and
# delivery point, CTF flag bases, domination / other game types' goals); the name list is only the fallback for a
# class the python API does not expose.  This leg never moves one.
_OBJ_BASE = getattr(unreal, "UTGameObjective", None)
def is_base(a):
    if _OBJ_BASE is not None:
        try:
            if isinstance(a, _OBJ_BASE): return True
        except Exception: pass
    cn = a.get_class().get_name()
    return any(k in cn for k in BASE_CLASSES)

def team_of(a):
    for p in ("team_num", "TeamNum"):
        try:
            t = a.get_editor_property(p)
            if t is not None:
                return int(t)
        except Exception:
            pass
    return None

def floor_at(x, y, zref):
    """nav mesh height near the point (what the leg used as "floor" until the collision scene was flushed)"""
    try:
        r = NS.project_point_to_navigation(world, unreal.Vector(x, y, zref), None, None,
                                            unreal.Vector(400, 400, 4000))
        if r is not None and abs(r.x - x) < 600 and abs(r.y - y) < 600:
            return r.z
    except Exception:
        pass
    return None

def trace_floor(x, y, ztop, depth, ignore):
    """first simple-collision hit (Visibility) straight down from ztop, or None"""
    try:
        h = unreal.SystemLibrary.line_trace_single(world, unreal.Vector(x, y, ztop), unreal.Vector(x, y, ztop - depth),
                                                   TQ, False, [ignore] if ignore else [], unreal.DrawDebugTrace.NONE, True)
        return h.to_tuple()[4].z if h else None     # HitResult.location is not readable as a property in 5.9
    except Exception as ex:
        m("trace failed %r" % (ex,)); return None

actors = eas.get_all_level_actors()

# ---- A. flag bases: REPORT ONLY ----------------------------------------------
# This part used to raise a base it believed buried.  Its trace never saw a mesh (commandlet without a collision
# scene), so the "floor" was always the nav mesh, which lies 5-10 uu above the collision floor, or a nav surface up
# to 4000 uu away: 131 objectives were moved, most by about 10 uu, the 24 "fallback" ones by hundreds, and the
# faithful restore then re-imported the author's objective next to the moved one.  An objective is placed by the
# author; the objective leg (fix_blitz_bases.py) and the restore own it.  Nothing is moved here any more.
bases = []           # (actor, team, location) for the team-assign step
snapped = 0
for a in actors:
    if not is_base(a):
        continue
    loc = a.get_actor_location()
    nz = floor_at(loc.x, loc.y, loc.z)
    tz = trace_floor(loc.x, loc.y, loc.z + 50.0, 350.0, a)
    m("base %s (%s) Z=%.0f floor trace=%s nav=%s: not moved%s" % (
        a.get_class().get_name(), a.get_actor_label(), loc.z, ("%.0f" % tz) if tz is not None else None,
        ("%.0f" % nz) if nz is not None else None,
        " (the old leg would have raised it to %.0f)" % (nz + 2.0) if nz is not None and nz > loc.z + SNAP_MARGIN else ""))
    bases.append((a, team_of(a), a.get_actor_location()))

# ---- B. team-assign player starts ------------------------------------------
teamed_bases = [(t, l) for (a, t, l) in bases if t in (0, 1)]
n_team = 0
if teamed_bases:
    for a in actors:
        if "TeamPlayerStart" not in a.get_class().get_name():
            continue
        t = team_of(a)
        if t in (0, 1):
            continue          # already has a valid team; leave it
        loc = a.get_actor_location()
        # nearest team-tagged base
        best_t, best_d = None, 1e18
        for (bt, bl) in teamed_bases:
            d = (bl.x - loc.x) ** 2 + (bl.y - loc.y) ** 2 + (bl.z - loc.z) ** 2
            if d < best_d:
                best_d, best_t = d, bt
        if best_t is not None:
            for p in (() if CHECK else ("team_num", "TeamNum")):
                try:
                    a.set_editor_property(p, best_t); break
                except Exception:
                    pass
            n_team += 1
            m("team-assign %s (was %s) -> team %d (nearest base)" % (a.get_actor_label(), t, best_t))
else:
    m("no team-tagged flag bases -> skip team-assign")

# ---- C. lift player starts whose capsule is sunk into the floor ----------------
# A start is placed with its capsule (half-height 92) resting on the floor.  FR-BrokenStreet's author left the blue
# starts 60 uu above it (as in the source: BSP floor at Z=40, starts at Z=100); 4.15 pushed the pawn out at spawn, the
# 5.9 client fails with "SpawnActor failed because of collision at the spawn location" and the team cannot spawn.
# Starts 84 uu up do spawn, so only a start more than START_SUNK_TOL into the floor is raised to rest on it.
START_HH = 92.0
START_SUNK_TOL = float(os.environ.get("MAPPORT_START_SUNK_TOL", "12"))
n_lift = 0
for a in actors:
    if "PlayerStart" not in a.get_class().get_name() or is_base(a):
        continue
    try:
        loc = a.get_actor_location()
        lab = a.get_actor_label()
        z = loc.z; was = ""
        if lab in PREV_Z:      # check mode: judge the start where it stood before the earlier run lifted it
            z = PREV_Z[lab][0]; was = " [earlier run: Z %.0f -> %.0f on nav floor %.0f]" % PREV_Z[lab]
        fz = trace_floor(loc.x, loc.y, z, 300.0, a); src = "trace"
        nav = None
        if fz is None or not (0.0 < z - fz) or CHECK:
            r = NS.project_point_to_navigation(world, unreal.Vector(loc.x, loc.y, z), None, None, unreal.Vector(60, 60, 200))
            nav = r.z if r is not None and abs(r.x - loc.x) < 80 and abs(r.y - loc.y) < 80 else None
        if fz is None or not (0.0 < z - fz):   # nothing under the start answers the trace: the navmesh is the walkable floor
            fz = nav; src = "nav"
        m("start %s Z=%.0f floor=%s (%s)%s%s" % (lab, z, ("%.0f" % fz) if fz is not None else None, src,
                                               (" nav=%s" % (("%.0f" % nav) if nav is not None else None)) if CHECK else "", was))
        tol = START_SUNK_TOL + (10.0 if src == "nav" else 0.0)   # the navmesh lies 5-9 uu above the collision floor
        if fz is not None and 0.0 < z - fz < START_HH - tol:
            n_lift += 1
            if CHECK:
                m("start-lift %s WOULD go Z %.0f -> %.0f (floor %.0f by %s only %.0f below)%s" % (lab, z, fz + START_HH, fz, src, z - fz, was))
            else:
                a.set_actor_location(unreal.Vector(loc.x, loc.y, fz + START_HH), False, False)
                m("start-lift %s Z %.0f -> %.0f (floor %.0f was only %.0f below; capsule sunk)" % (lab, loc.z, fz + START_HH, fz, loc.z - fz))
        elif was:
            m("start-keep %s stays at Z %.0f (floor %s by %s)%s" % (lab, z, ("%.0f" % fz) if fz is not None else None, src, was))
    except Exception as ex:
        m("start-lift failed %r" % ex)

if (n_team or n_lift) and not CHECK:
    ue.save_map(world, PKG)
m("objective base class=%s; " % ("UTGameObjective" if _OBJ_BASE is not None else "name list") + "floor-snapped bases=%d  team-assigned starts=%d  lifted starts=%d%s  (collision scene %d of %d)" % (snapped, n_team, n_lift, " CHECK MODE: nothing moved or saved" if CHECK else "", SCENE[0], SCENE[1]))
m("done")
