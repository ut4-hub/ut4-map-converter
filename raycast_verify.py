"""Dense downward-raycast floor-coverage verification.

Grid over the map's playable XY footprint; for each column trace top->bottom and
record whether ANY collision (floor at any level) is hit.  A column that hits
nothing over the footprint = a fall-through-to-KillZ void.  Also samples the
navmesh's own reachable points (exactly where bots/players walk) and traces down
under each to confirm a floor is present there.
"""
import unreal, os
import sys as _sys, os as _os
_f = globals().get('__file__') or ''
for _p in (_os.environ.get('MAPPORT_SCRIPTS') or _os.environ.get('MAPPORT_WORK', ''), _os.path.dirname(_os.path.abspath(_f)) if _f else '', _os.path.dirname(_os.path.dirname(_os.path.abspath(_f))) if _f else ''):
    if _p and _p not in _sys.path: _sys.path.insert(0, _p)
import ue_compat as ue

PKG = os.environ.get("MAPPORT_OUTPKG", "/Game/RecoveredMaps/FR-Horus_WIP03")
SF = os.environ.get("MAPPORT_STATUS", (__import__("os").environ.get("MAPPORT_WORK") or "/path/to/work-mapport") + "/raycast_verify.txt")
STEP = float(os.environ.get("MAPPORT_GRID_STEP", "150"))
open(SF, "w").close()
def m(s):
    open(SF, "a").write(str(s) + "\n"); unreal.log("RAY: " + str(s))

world = ue.load_map(PKG)
actors = ue.actors().get_all_level_actors()

# footprint = XY bounds of all blocking static meshes; Z range too
minx = miny = minz = 1e18; maxx = maxy = maxz = -1e18
starts = []
for a in actors:
    cn = a.get_class().get_name()
    smcs = a.get_components_by_class(unreal.StaticMeshComponent)
    if not smcs:
        if "PlayerStart" in cn:
            l = a.get_actor_location(); starts.append((l.x, l.y, l.z))
        continue
    for c in smcs:
        if not c.get_editor_property("static_mesh"):
            continue
        o = c.get_world_location()
        try:
            ext = c.get_editor_property("static_mesh").get_bounds().box_extent
            b = c.bounds  # component world bounds
        except Exception:
            pass
        minx = min(minx, o.x); maxx = max(maxx, o.x)
        miny = min(miny, o.y); maxy = max(maxy, o.y)
        minz = min(minz, o.z); maxz = max(maxz, o.z)
    if "PlayerStart" in cn:
        l = a.get_actor_location(); starts.append((l.x, l.y, l.z))

# constrain footprint to the player-start spread (the actual play area) padded,
# so we don't count the surrounding skybox void as "holes"
if starts:
    sx = [p[0] for p in starts]; sy = [p[1] for p in starts]; sz = [p[2] for p in starts]
    pad = 1500.0
    fminx, fmaxx = min(sx) - pad, max(sx) + pad
    fminy, fmaxy = min(sy) - pad, max(sy) + pad
    topz = max(sz) + 3000.0
    botz = min(sz) - 3000.0
else:
    fminx, fmaxx, fminy, fmaxy, topz, botz = minx, maxx, miny, maxy, maxz + 3000, minz - 3000
m("footprint x[%.0f,%.0f] y[%.0f,%.0f] z-trace[%.0f->%.0f] step=%.0f starts=%d"
  % (fminx, fmaxx, fminy, fmaxy, topz, botz, STEP, len(starts)))

TQ = unreal.TraceTypeQuery.TRACE_TYPE_QUERY1
hits = miss = 0
miss_pts = []
x = fminx
while x <= fmaxx:
    y = fminy
    while y <= fmaxy:
        hit = unreal.SystemLibrary.line_trace_single(
            world, unreal.Vector(x, y, topz), unreal.Vector(x, y, botz),
            TQ, False, [], unreal.DrawDebugTrace.NONE, True)
        if hit:
            hits += 1
        else:
            miss += 1
            if len(miss_pts) < 60:
                miss_pts.append((x, y))
        y += STEP
    x += STEP
tot = hits + miss
m("GRID columns=%d  hit=%d  miss(void)=%d  coverage=%.1f%%"
  % (tot, hits, miss, 100.0 * hits / max(1, tot)))
for (x, y) in miss_pts[:40]:
    m("  VOID column at (%.0f, %.0f)" % (x, y))

# navmesh reachable-point sampling: floor under actual walkable positions
try:
    nav = unreal.NavigationSystemV1.get_navigation_system(world)
    ok = 0; bad = 0
    if starts:
        cx = sum(p[0] for p in starts) / len(starts)
        cy = sum(p[1] for p in starts) / len(starts)
        cz = sum(p[2] for p in starts) / len(starts)
        origin = unreal.Vector(cx, cy, cz)
        for _ in range(400):
            res = unreal.NavigationSystemV1.get_random_reachable_point_in_radius(world, origin, 12000.0)
            if not res:
                continue
            p = res
            hit = unreal.SystemLibrary.line_trace_single(
                world, unreal.Vector(p.x, p.y, p.z + 120), unreal.Vector(p.x, p.y, p.z - 250),
                TQ, False, [], unreal.DrawDebugTrace.NONE, True)
            if hit: ok += 1
            else: bad += 1
        m("NAVMESH reachable samples: floor-present=%d  no-floor=%d" % (ok, bad))
except Exception as ex:
    m("navmesh sampling skipped: %r" % ex)
m("done")
