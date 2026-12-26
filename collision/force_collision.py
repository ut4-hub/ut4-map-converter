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
profile.

WHOSE MESH (2026-12-25): the flag is written in place only on a mesh the converter
built (ue_compat.converter_built: under /Game/RecoveredMaps, or no stock package
and no import source file).  An original of the shared editor tree is NOT edited:
the map gets (or reuses) the copy /Game/RecoveredMaps/CollFix/<Name> (collfix.py,
shared with collision_localize.py, which then finds the components already on the
copy and makes no second one), the flag goes on the COPY and the map's components
are repointed.  A construction-script component cannot be repointed persistently:
"NOT FIXED <actor> <mesh>", counted.  MAPPORT_FCOLL_INPLACE=1 (or a file
$MAPPORT_WORK/FCOLL_INPLACE while the variable is unset) = the old in-place edit of
every mesh, for an emergency only: it dirties the tree.
The list MAPPORT_COLLISION_MODIFIED names what was written or is used: the copies
and the converter-built meshes edited in place.
Status: FORCE-COLLISION copies=N reused=M inplace_converter_built=K not_fixed=U

MAPPORT_FCOLL_COPY_ONLY=1 (the rebake step, rebake.sh before bake prep): ONLY the
copy + repoint of stock meshes that have neither simple collision nor the flag, on
an already converted map.  No profile is set, no liquid surface is touched, no
asset is edited in place, the list is extended instead of rewritten, the map is
saved only when a component was repointed, and the ray check is skipped.  It is
what moves a map that was converted in in-place mode onto copies once the tree
file is pristine again (the cook would otherwise ship the mesh without the flag);
on a map converted in copy mode it finds nothing.

Then VERIFY: cast a downward ray under every nav PathNode + PlayerStart (the
positions a player actually walks) and report any that have no floor within
reach = a real fall-through.  Goal: ZERO misses.

env: MAPPORT_OUTPKG, MAPPORT_STATUS, MAPPORT_COLLISION_MODIFIED (out list)
"""
import unreal, os, math, re
import sys as _sys, os as _os
_f = globals().get('__file__') or ''
for _p in (_os.environ.get('MAPPORT_SCRIPTS') or _os.environ.get('MAPPORT_WORK', ''), _os.path.dirname(_os.path.abspath(_f)) if _f else '', _os.path.dirname(_os.path.dirname(_os.path.abspath(_f))) if _f else ''):
    if _p and _p not in _sys.path: _sys.path.insert(0, _p)
import ue_compat as ue
import collfix

def _converter_built(pkg, mesh):
    """ue_compat.converter_built when the work dir's ue_compat has it; else the same test without the stock list."""
    f = getattr(ue, "converter_built", None)
    if f is not None:
        return f(pkg, mesh)
    if pkg.startswith("/Game/RecoveredMaps/"): return True
    if not pkg.startswith("/Game/"): return False
    try:
        d = mesh.get_editor_property("asset_import_data")
        return not (d is not None and d.get_first_filename())
    except Exception:
        return False

_inpl = os.environ.get("MAPPORT_FCOLL_INPLACE")
if _inpl is None or _inpl == "":
    INPLACE = os.path.exists(os.path.join(os.environ.get("MAPPORT_WORK", ""), "FCOLL_INPLACE")) if os.environ.get("MAPPORT_WORK") else False
else:
    INPLACE = _inpl == "1"
COPY_ONLY = os.environ.get("MAPPORT_FCOLL_COPY_ONLY", "0") == "1"

PKG = os.environ.get("MAPPORT_OUTPKG", "/Game/RecoveredMaps/FR-Horus_WIP03")
SF = os.environ.get("MAPPORT_STATUS", (__import__("os").environ.get("MAPPORT_WORK") or "/path/to/work-mapport") + "/force_collision.txt")
MODOUT = os.environ.get("MAPPORT_COLLISION_MODIFIED", "")
open(SF, "w").close()
def m(s):
    open(SF, "a").write(str(s) + "\n"); unreal.log("FCOLL: " + str(s))

world = ue.load_map(PKG)
eas = ue.actors()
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

# ---- liquid-surface preservation --------------------------------------------
# A liquid POOL (chocolate/water/lava/slime...) is a visual SURFACE mesh you are
# meant to WADE INTO -- in the original the surface has no blocking collision and
# a WaterVolume/PhysicsVolume below handles swimming.  Force-solidifying it (the
# generic CAS pass) makes the pawn stand ON TOP of the liquid instead of entering
# = "can't get into the pool, just hover on top" (reported on FR-ChocolateFactory).
# So detect liquid surfaces by mesh/material name and make them PASSABLE (query-
# only overlap: still hit-testable for splash FX, but the movement sweep goes
# through) instead of blocking.  Keyword-driven so it generalises across maps.
import liquid_match
# word-based match (liquid_match.py): tarp / star / altar / Alcantara / coil / spoils no longer count as tar / oil (2026-12-26,
# FR-MoonPatrol Sphere2 made passable by the material name Tarp); MAPPORT_LIQUID_KEYWORDS still overrides the list
LIQUID_KW = liquid_match.keywords(os.environ.get("MAPPORT_LIQUID_KEYWORDS"))

# CRITICAL false-positive guard: a liquid keyword frequently appears in the MAP
# NAME itself (FR-ChocolateFactory -> "chocolate"), and every reconstructed
# shell/collision mesh is named after the map (SM_FR_ChocolateFactory_BSP_0,
# _BlockingVols, _Collision, _Landscape...).  Without this guard the gate
# neutralised the ENTIRE level structure as "liquid" = fall through everything.
# Two defenses: (1) never neutralise structural shell/collision geometry;
# (2) strip the full map name out of every name before keyword-matching, so only
# names that carry the keyword INDEPENDENTLY of the map name (a genuine separate
# liquid mesh like SM_ChocolateWaterfall / SM_WaterPlane) can match.
_MAP_SHORT = PKG.rsplit("/", 1)[-1].lower()
_MAP_SAFE = _MAP_SHORT.replace("-", "_")
STRUCTURAL_KW = ("_bsp_", "blockingvol", "_collision", "_landscape", "_terrain",
                 "_nav", "_hull")

def _strip_mapname(s):
    # case-insensitive, the case is kept: liquid_match splits camelCase
    for x in (_MAP_SAFE, _MAP_SHORT):
        if x:
            s = re.sub(re.escape(x), "", s, flags=re.IGNORECASE)
    return s

def _names_for(c, sm):
    """Every name that identifies a component's surface: mesh asset + all slot
    and override material names."""
    names = []
    try:
        names.append(sm.get_name())
    except Exception:
        pass
    try:
        for slot in sm.get_editor_property("static_materials"):
            mi = slot.get_editor_property("material_interface")
            if mi:
                names.append(mi.get_name())
    except Exception:
        pass
    try:
        for mi in c.get_editor_property("override_materials"):
            if mi:
                names.append(mi.get_name())
    except Exception:
        pass
    return names

def is_liquid_surface(c, sm):
    # never make the level's own shell / collision / landscape geometry passable
    try:
        mname = sm.get_name().lower()
    except Exception:
        mname = ""
    if any(s in mname for s in STRUCTURAL_KW):
        return None
    for n in _names_for(c, sm):
        kw = liquid_match.match(_strip_mapname(n), LIQUID_KW)
        if kw:
            return kw
    return None

modified = set()      # converter-built meshes edited in place
copied = {}           # stock mesh -> its CollFix copy (this run)
used_copies = set()   # CollFix copies this map's StaticMeshActors use
owned = {}
copies_made = copies_reused = not_fixed = repointed = 0
comps = 0
kept_simple = 0
liquids = 0
for a in actors:
    for c in a.get_components_by_class(unreal.StaticMeshComponent):
        sm = c.get_editor_property("static_mesh")
        if not sm:
            continue
        comps += 1
        # liquid surface: make it PASSABLE (wade-in), never force it solid
        lkw = is_liquid_surface(c, sm)
        if lkw and COPY_ONLY:
            continue                     # the convert made it passable; never a copy
        if lkw:
            try:
                # query-only + overlap: the sweep passes through so the pawn
                # enters, but line traces still register (splash/impact FX).
                # NOTE 'collision_enabled' is NOT a python-settable property on
                # the component ("Failed to find property") -- the old
                # set_editor_property call here THREW on every liquid surface
                # and the except swallowed it, so the profile line never ran
                # either and every "liquid-passable" surface actually SHIPPED
                # SOLID BlockAll ("still can't sink into the chocolate").  Use
                # the BlueprintCallable setters, profile first (a profile
                # assignment resets collision-enabled to its own default).
                c.set_collision_profile_name("OverlapAll")
                c.set_collision_enabled(unreal.CollisionEnabled.QUERY_ONLY)
            except Exception as ex:
                m("  WARN liquid passable-set failed on %s: %r" % (sm.get_name(), ex))
            liquids += 1
            m("LIQUID passable: %s (kw=%s)" % (sm.get_name(), lkw))
            continue
        # ONLY force-solidify plain WORLD GEOMETRY (StaticMeshActor).  Blueprint
        # gameplay actors (team doors, lifts, pickups, spawn shields, deco)
        # carry AUTHORED per-component collision that IS gameplay: e.g.
        # BP_TeamDoor's SM_Lock/SM_Progress_Circle sheets are pawn-IGNORE
        # walk-through visuals spanning the doorway -- BlockAll'ing them seals
        # the doorway for BOTH teams even when the door opens (shipped once as
        # "defender cannot leave the spawn/delivery area").  This guard was
        # historically masked: the old set_editor_property collision calls
        # threw and were swallowed, so BP components were never actually
        # touched until the setter fix -- which is when the doors broke.
        if a.get_class().get_name() != "StaticMeshActor":
            continue
        # component must block the pawn/world-static channels (same API note as
        # the liquid branch: use the callable setters, profile first)
        if not COPY_ONLY:
          try:
            c.set_collision_profile_name("BlockAll")
            c.set_collision_enabled(unreal.CollisionEnabled.QUERY_AND_PHYSICS)
          except Exception as ex:
            m("  WARN block-set failed on %s: %r" % (sm.get_name(), ex))
        bs = sm.get_editor_property("body_setup")
        if bs is not None and has_simple_collision(bs):
            kept_simple += 1     # keep its smooth authored collision (stairs/ramps)
            continue
        if bs is not None and str(bs.get_editor_property("collision_trace_flag")) == str(CAS):
            _p = sm.get_path_name().split(".")[0]
            if collfix.is_copy(_p):
                used_copies.add(_p)          # a copy an earlier run / leg put here
            continue
        # no simple collision -> the render surface is the ONLY thing to stand on,
        # so make it collide (fixes fall-through floors) without touching stairs
        path = sm.get_path_name().split(".")[0]
        if path not in owned:
            owned[path] = True if INPLACE else _converter_built(path, sm)
        if COPY_ONLY and (owned[path] or INPLACE):
            continue                     # the rebake step writes no asset in place
        if owned[path]:
            # ours (or the emergency switch): the flag goes on the asset itself
            if bs is None:
                sm.set_editor_property("body_setup", unreal.BodySetup())
                bs = sm.get_editor_property("body_setup")
            if bs is None:
                continue
            bs.set_editor_property("collision_trace_flag", CAS)
            ue.set_cas_readable(sm)
            if path not in modified:
                modified.add(path)
                ue.assets.save_asset(path)
            continue
        # an original of the shared tree: never written.  Copy + repoint.
        if collfix.scripted(c):
            not_fixed += 1
            if not_fixed <= 40:
                m("NOT FIXED %s %s (construction-script component: a repoint would not survive a load; the tree mesh is not edited)" % (a.get_actor_label(), path))
            continue
        cp, cl, made = collfix.copy_for(path, sm, m)
        if cp is None:
            not_fixed += 1
            m("NOT FIXED %s %s (no copy)" % (a.get_actor_label(), path))
            continue
        if path not in copied:
            copied[path] = cp
            if made: copies_made += 1
            else: copies_reused += 1
            m("FCOLL-COPY %s -> %s (%s)" % (path, cp, "made" if made else "reused"))
        c.set_editor_property("static_mesh", cl)
        repointed += 1
        used_copies.add(cp)
m("static-mesh comps=%d  switched-to-CAS=%d  kept-authored-simple(stairs/ramps)=%d  liquid-passable=%d"
  % (comps, len(modified) + len(copied), kept_simple, liquids))
m("FORCE-COLLISION copies=%d reused=%d inplace_converter_built=%d not_fixed=%d repointed_components=%d mode=%s"
  % (copies_made, copies_reused, len(modified), not_fixed, repointed,
     ("copy-only(INPLACE switch set: nothing done)" if INPLACE else "copy-only") if COPY_ONLY else
     ("INPLACE(emergency: tree meshes are edited)" if INPLACE else "copy")))
written = set(modified) | set(copied.values()) | used_copies
if COPY_ONLY:
    if repointed:
        ue.save_map(world, PKG)
    if MODOUT and copied:
        try: _old = {l.strip() for l in open(MODOUT) if l.strip()}
        except Exception: _old = set()
        open(MODOUT, "w").write("\n".join(sorted(_old | set(copied.values()))) + "\n")
        m("extended modified-mesh list (+%d) -> %s" % (len(set(copied.values()) - _old), MODOUT))
    m("saved=%s" % bool(repointed))
    m("done")
else:
    ue.save_map(world, PKG)

    if MODOUT:
        open(MODOUT, "w").write("\n".join(sorted(written)) + ("\n" if written else ""))
        m("wrote modified-mesh list (%d) -> %s" % (len(written), MODOUT))

    # ---- 2. downward-raycast verification under every walkable node --------------
    # reload so saved collision is live
    world = ue.load_map(PKG)
    actors = ue.actors().get_all_level_actors()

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
        # INFO only: a convert-time line trace before the landscape leg, 250 uu deep (FR-ChurchAttackA3's floor is 260
        # under its starts; FR-BrokenStreet's five lines were a kill volume, not a missing floor).  The verdict on the
        # floor is FLOOR-CHECK (floor_check.py) on the final saved map.
        m("  INFO %s (%.0f, %.0f, %.0f): no line-trace hit within %.0f below at convert time (not a verdict; see FLOOR-CHECK)" % (cn, x, y, z, DROP))
    m("COVERAGE=%.1f%%" % (100.0 * hits / max(1, len(walk_pts))))
    m("done")
