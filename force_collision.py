"""Guarantee CONTINUOUS walkable collision on a reconstructed map.

UT4 map floors are frequently STATIC MESHES (Temple/Environment floor meshes),
not world BSP.  The reconstruction's BSP collision mesh + BlockingVolumes only
cover the BSP; the static-mesh floors rely on each mesh asset's own collision.
Cooked stock meshes often ship with SIMPLE collision that does NOT cover the
walking surface (or none at all) -> "collision enabled" but the pawn falls
straight through = repeated KillZ deaths walking normally.

Fix (deterministic, generic): every placed StaticMeshActor's mesh is switched to
CTF_USE_COMPLEX_AS_SIMPLE so its RENDER geometry IS its collision -> if you can
see a surface you can stand on it.  Component collision is forced to a blocking
profile.  Modified mesh packages are recorded so the Mac pak ships them.

Then VERIFY: cast a downward ray under every nav PathNode + PlayerStart (the
positions a player actually walks) and report any that have no floor within
reach = a real fall-through.  Goal: ZERO misses.

env: MAPPORT_OUTPKG, MAPPORT_STATUS, MAPPORT_COLLISION_MODIFIED (out list)
"""
import unreal, os, math

PKG = os.environ.get("MAPPORT_OUTPKG", "/Game/RecoveredMaps/FR-Horus_WIP03")
SF = os.environ.get("MAPPORT_STATUS", "/mnt/vms/work-mapport/force_collision.txt")
MODOUT = os.environ.get("MAPPORT_COLLISION_MODIFIED", "")
open(SF, "w").close()
def m(s):
    open(SF, "a").write(str(s) + "\n"); unreal.log("FCOLL: " + str(s))

world = unreal.EditorLoadingAndSavingUtils.load_map(PKG)
eas = unreal.get_editor_subsystem(unreal.EditorActorSubsystem)
actors = eas.get_all_level_actors()
m("loaded %s actors=%d" % (PKG, len(actors)))

# ---- 1. force complex-as-simple collision on every placed static mesh --------
CAS = unreal.CollisionTraceFlag.CTF_USE_COMPLEX_AS_SIMPLE

def has_simple_collision(bs):
    """True if the mesh already carries authored SIMPLE collision primitives.
    Those give a SMOOTH walk surface (e.g. a single ramp hull over a flight of
    stairs); replacing them with complex-as-simple would expose every step lip
    and snag the player.  Only meshes with NO simple collision need CAS."""
    try:
        agg = bs.get_editor_property("agg_geom")
    except Exception:
        return False
    tot = 0
    for prop in ("convex_elems", "box_elems", "sphere_elems", "sphyl_elems", "tapered_capsule_elems"):
        try:
            tot += len(agg.get_editor_property(prop))
        except Exception:
            pass
    return tot > 0

modified = set()
comps = 0
kept_simple = 0
for a in actors:
    for c in a.get_components_by_class(unreal.StaticMeshComponent):
        sm = c.get_editor_property("static_mesh")
        if not sm:
            continue
        comps += 1
        # component must block the pawn/world-static channels
        try:
            c.set_editor_property("collision_enabled", unreal.CollisionEnabled.QUERY_AND_PHYSICS)
            c.set_collision_profile_name("BlockAll")
        except Exception:
            pass
        bs = sm.get_editor_property("body_setup")
        if bs is None:
            sm.set_editor_property("body_setup", unreal.BodySetup())
            bs = sm.get_editor_property("body_setup")
        if bs is None:
            continue
        if has_simple_collision(bs):
            kept_simple += 1     # keep its smooth authored collision (stairs/ramps)
            continue
        # no simple collision -> the render surface is the ONLY thing to stand on,
        # so make it collide (fixes fall-through floors) without touching stairs
        if str(bs.get_editor_property("collision_trace_flag")) != str(CAS):
            bs.set_editor_property("collision_trace_flag", CAS)
            path = sm.get_path_name().split(".")[0]
            if path not in modified:
                modified.add(path)
                unreal.EditorAssetLibrary.save_asset(path)
m("static-mesh comps=%d  switched-to-CAS=%d  kept-authored-simple(stairs/ramps)=%d"
  % (comps, len(modified), kept_simple))
unreal.EditorLoadingAndSavingUtils.save_map(world, PKG)

if MODOUT:
    open(MODOUT, "w").write("\n".join(sorted(modified)) + ("\n" if modified else ""))
    m("wrote modified-mesh list (%d) -> %s" % (len(modified), MODOUT))

# ---- 2. downward-raycast verification under every walkable node --------------
# reload so saved collision is live
world = unreal.EditorLoadingAndSavingUtils.load_map(PKG)
actors = unreal.get_editor_subsystem(unreal.EditorActorSubsystem).get_all_level_actors()

def loc_of(a):
    try:
        l = a.get_actor_location(); return (l.x, l.y, l.z)
    except Exception:
        return None

walk_pts = []
for a in actors:
    cn = a.get_class().get_name()
    if "PathNode" in cn or "PlayerStart" in cn or cn == "UTDefensePoint":
        p = loc_of(a)
        if p:
            walk_pts.append((cn, p))
m("walkable sample points (PathNodes/PlayerStarts)=%d" % len(walk_pts))

TQ = unreal.TraceTypeQuery.TRACE_TYPE_QUERY1  # Visibility channel (BlockAll blocks it)
DROP = 250.0     # how far below a node we expect the floor (nodes sit ~ on floor)
UP = 120.0
misses = []
hits = 0
for cn, (x, y, z) in walk_pts:
    start = unreal.Vector(x, y, z + UP)
    end = unreal.Vector(x, y, z - DROP)
    hit = unreal.SystemLibrary.line_trace_single(
        world, start, end, TQ, False, [], unreal.DrawDebugTrace.NONE, True)
    if hit:
        hits += 1
    else:
        misses.append((cn, x, y, z))
m("RAYCAST floor coverage: hits=%d misses=%d of %d" % (hits, len(misses), len(walk_pts)))
for cn, x, y, z in misses[:40]:
    m("  MISS %s (%.0f, %.0f, %.0f) -> NO FLOOR within %.0f below" % (cn, x, y, z, DROP))
m("COVERAGE=%.1f%%" % (100.0 * hits / max(1, len(walk_pts))))
m("done")
