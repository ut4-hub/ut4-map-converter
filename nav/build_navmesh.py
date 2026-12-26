"""Navmesh leg for the UT4 map-reconstruction batch (UE5.8 UT editor, headless).

UT derives the TAB minimap AND bot pathing from a UTRecastNavMesh. This tries to
build it headless: ensure a NavMeshBoundsVolume covering the arena + a nav-system,
trigger a rebuild, and report honestly whether tiles actually generate without a
ticking editor. Saves whatever nav infrastructure ends up present.
"""
import unreal, os, time, math
import sys as _sys, os as _os
_f = globals().get('__file__') or ''
for _p in (_os.environ.get('MAPPORT_SCRIPTS') or _os.environ.get('MAPPORT_WORK', ''), _os.path.dirname(_os.path.abspath(_f)) if _f else '', _os.path.dirname(_os.path.dirname(_os.path.abspath(_f))) if _f else ''):
    if _p and _p not in _sys.path: _sys.path.insert(0, _p)
import ue_compat as ue
import loss_ok
PKG = os.environ.get("MAPPORT_OUTPKG", "/Game/RecoveredMaps/FR-Morbias")
SF = os.environ.get("MAPPORT_STATUS", (__import__("os").environ.get("MAPPORT_WORK") or "/path/to/work-mapport") + "/navmesh_status.txt")
open(SF, "w").close()
def m(s):
    with open(SF, "a") as f:
        f.write(str(s) + "\n"); f.flush()
    unreal.log("NAVMESH: " + str(s))

world = ue.load_map(PKG)
import collision_ready as _cr
if not _cr.gate(unreal, ue, m):
    unreal.SystemLibrary.quit_editor(); raise SystemExit("NAV-FAIL collision not ready")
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

# 1) nav bounds.  MAPPORT_NAV_BOUNDS=auto (default) | arena (the old union of every StaticMeshActor).
# The arena box takes in the backdrop: FR-Chill_V2 300,000 x 308,000 uu around a 25,000 uu play area (far rock
# meshes with collision), FR-CanyonWIP4 281,000 x 327,000.  Recast then builds tiles on the scenery (464 s / 178 s
# instead of 4-14 s) and UT's own path-node pass over that navmesh (AUTRecastNavMesh::BuildNodeNetwork +
# BuildSpecialLinks, run to the end inside the first editor tick after an in-editor build) did not finish in the
# 30 min leg: nav_incomplete, bots cannot path.  auto = the AUTHOR's NavMeshBoundsVolumes from the dump (their
# cooked brush hull gives each box), else a box around the game actors (as bake prep fits the importance volume).
import json as _json
MODE = os.environ.get("MAPPORT_NAV_BOUNDS", "auto").lower()
OUR_PREFIX = "NavMeshBounds_"

def _src_boxes():
    """[(name, world centre, (pitch, yaw, roll), half extent)] of the dump's NavMeshBoundsVolumes."""
    path = os.environ.get("MAPPORT_JSON", "")
    if not path or not os.path.isfile(path):
        return []
    try:
        exports = _json.load(open(path, encoding="utf-8"))
    except Exception as ex:
        m("nav bounds: cannot read %s: %r" % (path, ex)); return []
    vols = set(e.get("Name") for e in exports if e.get("Type") == "NavMeshBoundsVolume")
    out = []
    for e in exports:
        if e.get("Type") != "BrushComponent" or e.get("Outer") not in vols:
            continue
        P = e.get("Properties") or {}
        ref = P.get("BrushBodySetup") or {}
        try:
            bs = exports[int((ref.get("ObjectPath") or "").rsplit(".", 1)[1])]
        except Exception:
            bs = None
        if not bs or bs.get("Type") != "BodySetup":
            continue
        S = P.get("RelativeScale3D") or {}
        sc = (S.get("X", 1.0), S.get("Y", 1.0), S.get("Z", 1.0))
        pts = []
        for ce in (((bs.get("Properties") or {}).get("AggGeom") or {}).get("ConvexElems") or []):
            for v in (ce.get("VertexData") or []):
                p = (float(v.get("X", 0)) * sc[0], float(v.get("Y", 0)) * sc[1], float(v.get("Z", 0)) * sc[2])
                if all(math.isfinite(c) for c in p):
                    pts.append(p)
        if len(pts) < 4:
            continue
        lo = [min(p[i] for p in pts) for i in range(3)]; hi = [max(p[i] for p in pts) for i in range(3)]
        half = tuple((hi[i] - lo[i]) / 2.0 for i in range(3))
        if min(half) < 1.0 or max(half) > EXT_CAP:
            continue
        L = P.get("RelativeLocation") or {}; R = P.get("RelativeRotation") or {}
        rot = (R.get("Pitch", 0.0), R.get("Yaw", 0.0), R.get("Roll", 0.0))
        c = unreal.Rotator(roll=rot[2], pitch=rot[0], yaw=rot[1]).quaternion().rotate_vector(
            unreal.Vector((lo[0] + hi[0]) / 2.0, (lo[1] + hi[1]) / 2.0, (lo[2] + hi[2]) / 2.0))
        out.append((e.get("Outer"), (c.x + L.get("X", 0.0), c.y + L.get("Y", 0.0), c.z + L.get("Z", 0.0)), rot, half))
    return out

def _inside(p, box):
    _n, c, rot, half = box
    q = unreal.Rotator(roll=rot[2], pitch=rot[0], yaw=rot[1]).quaternion().unrotate_vector(
        unreal.Vector(p[0] - c[0], p[1] - c[1], p[2] - c[2]))
    return abs(q.x) <= half[0] and abs(q.y) <= half[1] and abs(q.z) <= half[2]

GAME = ("PlayerStart", "Pickup", "WeaponBase", "PowerupBase", "ArmorBase", "Health_", "JumpPad", "_Lift", "FlagBase",
        "FlagSpawner", "DeliveryPoint", "RallyPoint", "WeaponLocker", "SupplyChest")
game_pts, start_pts, key_pts = [], [], []
for a in actors:
    try:
        cn = a.get_class().get_name()
        if any(k in cn for k in GAME):
            l = a.get_actor_location(); game_pts.append((l.x, l.y, l.z))
            if "PlayerStart" in cn:
                start_pts.append((l.x, l.y, l.z))
            if any(k in cn for k in ("PlayerStart", "FlagBase", "FlagSpawner", "DeliveryPoint", "RallyPoint")):
                key_pts.append((a.get_actor_label(), (l.x, l.y, l.z)))
    except Exception:
        pass

def _spawn(label, c, rot, half):
    nb = eas.spawn_actor_from_class(unreal.NavMeshBoundsVolume, unreal.Vector(*c),
                                    unreal.Rotator(roll=rot[2], pitch=rot[0], yaw=rot[1]))
    # default volume brush is a 200-unit cube (half-extent 100)
    nb.set_actor_scale3d(unreal.Vector(half[0] / 100.0, half[1] / 100.0, half[2] / 100.0))
    nb.set_actor_label(label)
    m("spawned NavMeshBoundsVolume %s centre=%s rot=%s half=%s" % (
        label, [round(x) for x in c], [round(x, 1) for x in rot], [round(x) for x in half]))

have_bounds = [a for a in actors if a.get_class().get_name() == "NavMeshBoundsVolume"]
ours = [a for a in have_bounds if a.get_actor_label().startswith(OUR_PREFIX)]
foreign = [a for a in have_bounds if not a.get_actor_label().startswith(OUR_PREFIX)]
arena = ("NavMeshBounds_Arena", B_ORIGIN, (0.0, 0.0, 0.0), B_EXTENT)
if MODE == "arena":
    if not have_bounds:
        _spawn(*arena)
        m("NAV-BOUNDS arena volumes=1 half=%s" % [round(x) for x in B_EXTENT])
    else:
        m("NAV-BOUNDS kept volumes=%d (arena mode)" % len(have_bounds))
elif foreign:
    # volumes that are not ours came with the map (a map built from the author's source): theirs to keep
    m("NAV-BOUNDS kept volumes=%d (the map's own NavMeshBoundsVolumes)" % len(foreign))
else:
    boxes = _src_boxes()
    src = "source"
    if boxes and start_pts:
        ins = sum(1 for p in start_pts if any(_inside(p, b) for b in boxes))
        m("source NavMeshBoundsVolumes=%d player starts inside=%d/%d" % (len(boxes), ins, len(start_pts)))
        if ins == 0:
            boxes = []                           # wrong place: do not trust them
    if boxes and src == "source":
        # the author's volume can end above the floor of an objective (Thatcher_003: bounds bottom -850, delivery floor -940): reach below it, and say so
        try:
            import nav_bounds_guard as _nbg
            boxes, _found = _nbg.extend_boxes(boxes, key_pts)
            for _l, _p, _o, _n in _found:
                m("NAV-BOUNDS-FINDING %s at z %.0f is below the source volume (bottom %.0f): volume now reaches z %.0f" % (_l, _p[2], _o, _n))
        except Exception as _ex:
            m("NAV-BOUNDS-FINDING not judged: %r" % (_ex,))
    if not boxes and len(game_pts) >= 4:
        PAD = (float(os.environ.get("MAPPORT_NAV_PAD_XY", "2500")),) * 2 + (float(os.environ.get("MAPPORT_NAV_PAD_Z", "1500")),)
        lo = [max(mins[i] - 200.0, min(p[i] for p in game_pts) - PAD[i]) for i in range(3)]
        hi = [min(maxs[i] + 200.0, max(p[i] for p in game_pts) + PAD[i]) for i in range(3)]
        boxes = [("Fit", tuple((lo[i] + hi[i]) / 2.0 for i in range(3)), (0.0, 0.0, 0.0),
                  tuple(max((hi[i] - lo[i]) / 2.0, 100.0) for i in range(3)))]
        src = "fit to %d game actors" % len(game_pts)
    if not boxes:
        boxes = [("Arena", B_ORIGIN, (0.0, 0.0, 0.0), B_EXTENT)]
        src = "arena (no source volume, no game actors)"
    for a in ours:
        lab = a.get_actor_label()
        loss_ok.removed(a, 'build_navmesh', 'our earlier NavMeshBoundsVolume rebuilt')
        eas.destroy_actor(a)
        m("removed our earlier NavMeshBoundsVolume %s" % lab)
    for i, (name, c, rot, half) in enumerate(boxes):
        _spawn(OUR_PREFIX + ("Src%d_%s" % (i, name) if src == "source" else name), c, rot, half)
    m("NAV-BOUNDS %s volumes=%d largest_half=%s (arena box would be half=%s)" % (
        src, len(boxes), [round(x) for x in max(boxes, key=lambda b: b[3][0] * b[3][1])[3]], [round(x) for x in B_EXTENT]))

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
