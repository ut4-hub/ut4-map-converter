"""Navmesh leg for the UT4 map-reconstruction batch (UE5.8 UT editor, headless).

UT derives the TAB minimap AND bot pathing from a UTRecastNavMesh. This tries to
build it headless: ensure a NavMeshBoundsVolume covering the arena + a nav-system,
trigger a rebuild, and report honestly whether tiles actually generate without a
ticking editor. Saves whatever nav infrastructure ends up present.
"""
import unreal, os, time, math
import sys as _sys, os as _os
_f = globals().get('__file__') or ''
for _p in (_os.environ.get('MAPPORT_WORK', ''), _os.path.dirname(_os.path.abspath(_f)) if _f else '', _os.path.dirname(_os.path.dirname(_os.path.abspath(_f))) if _f else ''):
    if _p and _p not in _sys.path: _sys.path.insert(0, _p)
import ue_compat as ue
PKG = os.environ.get("MAPPORT_OUTPKG", "/Game/RecoveredMaps/FR-Morbias")
SF = os.environ.get("MAPPORT_STATUS", "/mnt/vms/work-mapport/navmesh_status.txt")
open(SF, "w").close()
def m(s):
    with open(SF, "a") as f:
        f.write(str(s) + "\n"); f.flush()
    unreal.log("NAVMESH: " + str(s))

world = ue.load_map(PKG)
eas = ue.actors()
actors = eas.get_all_level_actors()

# arena bounds = union of all StaticMeshActor bounds (generic; no per-map hardcoding)
# DEFENSE-IN-DEPTH: a single degenerate actor (empty 0-triangle mesh, non-finite
# bounds, or an absurdly large backdrop/skybox) must NEVER inflate the nav volume
# -- that produced FR-Morbias's ~6.85M-unit bounds (577M nav tiles -> hang/OOM).
# Skip such actors before deriving the bounds, regardless of their source.
EXT_CAP = 200000.0  # uu: no playable arena axis is wider than this (2 km half-extent)
def _num_tris(a):
    try:
        smc = a.static_mesh_component
        sm = smc.static_mesh if smc else None
        if sm is None:
            return None
        return sm.get_num_triangles(0)
    except Exception:
        return None
mins = [float("inf")] * 3
maxs = [float("-inf")] * 3
skipped = []
for a in actors:
    if a.get_class().get_name() != "StaticMeshActor":
        continue
    o, e = a.get_actor_bounds(only_colliding_components=False)
    if not all(math.isfinite(v) for v in (o.x, o.y, o.z, e.x, e.y, e.z)):
        skipped.append((a.get_actor_label(), "nonfinite-bounds")); continue
    if max(abs(e.x), abs(e.y), abs(e.z)) > EXT_CAP:
        skipped.append((a.get_actor_label(), "extent>%g" % EXT_CAP)); continue
    if _num_tris(a) == 0:
        skipped.append((a.get_actor_label(), "0-tri-mesh")); continue
    for i, k in enumerate(("x", "y", "z")):
        mins[i] = min(mins[i], getattr(o, k) - getattr(e, k))
        maxs[i] = max(maxs[i], getattr(o, k) + getattr(e, k))
if skipped:
    m("skipped %d degenerate actor(s) from nav bounds: %s"
      % (len(skipped), ", ".join("%s(%s)" % (l, r) for l, r in skipped[:12])))
if mins[0] == float("inf"):
    raise RuntimeError("no valid StaticMeshActors - cannot derive nav bounds")
B_ORIGIN = tuple((mins[i] + maxs[i]) / 2.0 for i in range(3))
B_EXTENT = tuple((maxs[i] - mins[i]) / 2.0 + 200.0 for i in range(3))  # +200 margin
m("derived nav bounds origin=%s extent=%s" % (B_ORIGIN, B_EXTENT))
def classes():
    import collections
    return dict(collections.Counter(a.get_class().get_name() for a in actors))
m("loaded %s; classes=%s" % (PKG, classes()))

# 1) ensure a NavMeshBoundsVolume covering the arena
have_bounds = [a for a in actors if a.get_class().get_name() == "NavMeshBoundsVolume"]
if not have_bounds:
    nb = eas.spawn_actor_from_class(unreal.NavMeshBoundsVolume,
                                    unreal.Vector(*B_ORIGIN), unreal.Rotator(0, 0, 0))
    # default volume brush is a 200-unit cube (half-extent 100); scale to cover 2*extent
    sx = (2 * B_EXTENT[0]) / 200.0
    sy = (2 * B_EXTENT[1]) / 200.0
    sz = (2 * B_EXTENT[2]) / 200.0
    nb.set_actor_scale3d(unreal.Vector(sx, sy, sz))
    nb.set_actor_label("NavMeshBounds_Arena")
    m("spawned NavMeshBoundsVolume scale=(%.1f,%.1f,%.1f) at %s" % (sx, sy, sz, B_ORIGIN))
else:
    m("NavMeshBoundsVolume already present (%d)" % len(have_bounds))

# 2) navigation system?
navsys = unreal.NavigationSystemV1.get_navigation_system(world)
m("get_navigation_system -> %r" % navsys)

# 3) attempt rebuild via console command
try:
    unreal.SystemLibrary.execute_console_command(world, "RebuildNavigation")
    m("executed console: RebuildNavigation")
except Exception as ex:
    m("RebuildNavigation console err %r" % ex)

# poll build status a few times (no editor tick in commandlet, but record truth)
for i in range(5):
    try:
        ns = unreal.NavigationSystemV1.get_navigation_system(world)
        building = ns.is_navigation_being_built(world) if ns else None
        m("poll %d: navsys=%r being_built=%s" % (i, ns, building))
    except Exception as ex:
        m("poll %d err %r" % (i, ex))
    time.sleep(1)

# 4) re-enumerate: did any nav data actor appear?
actors = eas.get_all_level_actors()
navdata = [a for a in actors if any(k in a.get_class().get_name() for k in ("NavMesh", "RecastNavMesh", "NavData"))]
m("nav-related actors after rebuild: %s" % [a.get_class().get_name() + ":" + a.get_actor_label() for a in navdata])

# 5) NOTE: do NOT spawn a RecastNavMesh/UTRecastNavMesh actor directly -- that
# SIGSEGVs under headless null-RHI. The RecastNavMesh is auto-created by the nav
# system when a NavMeshBoundsVolume exists AND the editor/game ticks to build it.
# We ship the NavMeshBoundsVolume so runtime nav generation / a full-editor
# "Build Paths" can populate it. Headless tile generation is not available here.
have_recast = [a for a in actors if a.get_class().get_name() in ("UTRecastNavMesh", "RecastNavMesh")]
m("RecastNavMesh actors present=%d (headless build does not generate tiles)" % len(have_recast))

actors = eas.get_all_level_actors()
m("final classes=%s" % classes())
ok = ue.save_map(world, PKG)
m("save_map ok=%s" % ok)
m("done")
