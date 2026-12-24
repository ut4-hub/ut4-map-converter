"""snap_gameplay_actors.py -- generic gameplay-actor sanity for Blitz/CTF maps.

Two fixes, both generic + safe (no-op when not applicable):

A. FLOOR-SNAP the flag spawner / delivery point / CTF flag bases: if a base sits
   BELOW the walkable floor at its XY (buried -> looks missing/wrong), raise it to
   the floor.  Uses navmesh projection (the true walkable surface), line-trace
   fallback.  Only ever RAISES a buried base; never lowers a correctly-placed one.

B. TEAM-ASSIGN player starts: a UTTeamPlayerStart with no valid team (dump had
   TeamNum=None -> class default 255/NoTeam) breaks that team's spawning + flag
   logic.  Assign each teamless start the team of the NEAREST team-tagged flag
   base (spawner=0/red, delivery=1/blue; CTF red/blue) so both teams spawn.

env: MAPPORT_OUTPKG, MAPPORT_STATUS
"""
import unreal, os
import sys as _sys, os as _os
_f = globals().get('__file__') or ''
for _p in (_os.environ.get('MAPPORT_WORK', ''), _os.path.dirname(_os.path.abspath(_f)) if _f else '', _os.path.dirname(_os.path.dirname(_os.path.abspath(_f))) if _f else ''):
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
NS = unreal.NavigationSystemV1
TQ = unreal.TraceTypeQuery.TRACE_TYPE_QUERY1

BASE_CLASSES = ("BlitzFlagSpawner", "BlitzDeliveryPoint", "CTFFlagBase", "FlagBase")
def is_base(a):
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
    try:
        r = NS.project_point_to_navigation(world, unreal.Vector(x, y, zref), None, None,
                                            unreal.Vector(400, 400, 4000))
        if r is not None and abs(r.x - x) < 600 and abs(r.y - y) < 600:
            return r.z
    except Exception:
        pass
    h = unreal.SystemLibrary.line_trace_single(
        world, unreal.Vector(x, y, zref + 2500), unreal.Vector(x, y, zref - 2500),
        TQ, False, [], unreal.DrawDebugTrace.NONE, True)
    if h:
        try:
            return h.get_editor_property("location").z
        except Exception:
            pass
    return None

actors = eas.get_all_level_actors()

# ---- A. floor-snap flag bases ----------------------------------------------
bases = []           # (actor, team, location) for the team-assign step
snapped = 0
for a in actors:
    if not is_base(a):
        continue
    loc = a.get_actor_location()
    fz = floor_at(loc.x, loc.y, loc.z)
    if fz is not None and fz > loc.z + SNAP_MARGIN:
        a.set_actor_location(unreal.Vector(loc.x, loc.y, fz + 2.0), False, False)
        snapped += 1
        m("floor-snap %s (%s) Z %.0f -> %.0f (was buried below floor)" %
          (a.get_class().get_name(), a.get_actor_label(), loc.z, fz))
    else:
        m("base %s Z=%.0f floorZ=%s ok" % (a.get_class().get_name(), loc.z,
                                           ("%.0f" % fz) if fz is not None else None))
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
            for p in ("team_num", "TeamNum"):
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
    if "PlayerStart" not in a.get_class().get_name():
        continue
    try:
        loc = a.get_actor_location()
        h = unreal.SystemLibrary.line_trace_single(world, loc, unreal.Vector(loc.x, loc.y, loc.z - 300.0),
                                                   TQ, False, [a], unreal.DrawDebugTrace.NONE, True)
        fz = h.get_editor_property("location").z if h else None; src = "trace"
        if fz is None or not (0.0 < loc.z - fz):   # no collision scene in a commandlet run: the navmesh is the walkable floor
            r = NS.project_point_to_navigation(world, loc, None, None, unreal.Vector(60, 60, 200))
            fz = r.z if r is not None and abs(r.x - loc.x) < 80 and abs(r.y - loc.y) < 80 else None; src = "nav"
        m("start %s Z=%.0f floor=%s (%s)" % (a.get_actor_label(), loc.z, ("%.0f" % fz) if fz is not None else None, src))
        tol = START_SUNK_TOL + (10.0 if src == "nav" else 0.0)   # the navmesh lies 5-9 uu above the collision floor
        if fz is not None and 0.0 < loc.z - fz < START_HH - tol:
            a.set_actor_location(unreal.Vector(loc.x, loc.y, fz + START_HH), False, False)
            n_lift += 1
            m("start-lift %s Z %.0f -> %.0f (floor %.0f was only %.0f below; capsule sunk)" % (a.get_actor_label(), loc.z, fz + START_HH, fz, loc.z - fz))
    except Exception as ex:
        m("start-lift failed %r" % ex)

if snapped or n_team or n_lift:
    ue.save_map(world, PKG)
m("floor-snapped bases=%d  team-assigned starts=%d  lifted starts=%d" % (snapped, n_team, n_lift))
m("done")
