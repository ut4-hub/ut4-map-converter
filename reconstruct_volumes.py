"""reconstruct_volumes.py -- rebuild gameplay PHYSICS VOLUMES the import drops.

import_map2 skips volume actors (they are brush actors), so a reconstructed map
has NO water/pain/killz physics: a pawn does not SINK or take damage in a
UTWaterVolume/UTPainVolume region ("not sinking in the chocolate").  This leg
recreates them generically from the actor dump: each volume's baked
BrushBodySetup ConvexElems give an authoritative world bounding box; spawn the
correct volume CLASS, resize its CubeBuilder brush to that box, and copy the
gameplay properties.  A box approximation of the (near-box) pool volumes is
enough for the swim/sink + damage physics, which key off overlap with the
volume, not its exact silhouette.

Generic: reconstructs every class in VOL_CLASSES present in the dump; no-op when
the map has none.  Idempotent (drops prior Recon_Vol_* before respawning).

env: MAPPORT_OUTPKG, MAPPORT_JSON, MAPPORT_STATUS
"""
import unreal, os, json, math
import sys as _sys, os as _os
_f = globals().get('__file__') or ''
for _p in (_os.environ.get('MAPPORT_SCRIPTS') or _os.environ.get('MAPPORT_WORK', ''), _os.path.dirname(_os.path.abspath(_f)) if _f else '', _os.path.dirname(_os.path.dirname(_os.path.abspath(_f))) if _f else ''):
    if _p and _p not in _sys.path: _sys.path.insert(0, _p)
import ue_compat as ue
import loss_ok
import volume_parts as VP

PKG = os.environ.get("MAPPORT_OUTPKG", "/Game/RecoveredMaps/FR-ChocolateFactory")
JSON_IN = os.environ["MAPPORT_JSON"]
SF = os.environ.get("MAPPORT_STATUS", "/tmp/reconstruct_volumes.txt")
open(SF, "w").close()
def m(s):
    with open(SF, "a") as f: f.write(str(s)+"\n"); f.flush()
    unreal.log("VOLREC: "+str(s))

# class-name -> unreal class; extend freely (KillZVolume/UTGameVolume optional)
VOL_CLASSES = {}
for cn in ("UTWaterVolume", "UTPainVolume", "KillZVolume"):
    c = getattr(unreal, cn, None)
    if c is not None:
        VOL_CLASSES[cn] = c
m("reconstructable volume classes: %s" % list(VOL_CLASSES))

exports = json.load(open(JSON_IN, encoding="utf-8"))
by_name = {}
for e in exports:
    by_name.setdefault(e.get("Name"), []).append(e)

def resolve_ref(ref, want_type=None):
    if not isinstance(ref, dict):
        return None
    name = (ref.get("ObjectName") or "").split(".")[-1].rstrip("'").split("'")[-1]
    path = ref.get("ObjectPath") or ""
    if "." in path:
        try:
            idx = int(path.rsplit(".", 1)[1])
        except ValueError:
            idx = -1
        if 0 <= idx < len(exports):
            e = exports[idx]
            if want_type is None or e.get("Type") == want_type:
                return e
    cands = [c for c in (by_name.get(name) or [])
             if want_type is None or c.get("Type") == want_type]
    return cands[0] if len(cands) == 1 else None

def rot_pt(pitch, yaw, roll, x, y, z):
    if not (pitch or yaw or roll):
        return x, y, z
    q = unreal.Rotator(roll=roll, pitch=pitch, yaw=yaw).quaternion()
    v = q.rotate_vector(unreal.Vector(x, y, z))
    return v.x, v.y, v.z

def world_bbox(e):
    """Oriented box of a volume brush from its baked ConvexElems. -> (centre, size, rot) or None.
    centre = world centre of the box; size = its LOCAL extents (after the brush scale); rot = (pitch, yaw, roll) of the brush component.
    Before 2026-12-26 this was the world AABB of the rotated hull: a thin slab at yaw -45 (FR-Megapheus-v01's five KillZVolumes, 51600 x 3450 uu)
    became a box over the whole arena and killed every pawn."""
    P = e.get("Properties", {}) or {}
    bc = resolve_ref(P.get("BrushComponent"))
    bcp = (bc.get("Properties", {}) if bc else {}) or {}
    L = bcp.get("RelativeLocation", {}) or {}
    S = bcp.get("RelativeScale3D", {}) or {}
    R = bcp.get("RelativeRotation", {}) or {}
    lx, ly, lz = L.get("X", 0.0), L.get("Y", 0.0), L.get("Z", 0.0)
    sx, sy, sz = S.get("X", 1.0), S.get("Y", 1.0), S.get("Z", 1.0)
    rp, ry, rr = R.get("Pitch", 0.0), R.get("Yaw", 0.0), R.get("Roll", 0.0)
    bs = resolve_ref(bcp.get("BrushBodySetup"), want_type="BodySetup")
    ag = ((bs.get("Properties", {}) if bs else {}) or {}).get("AggGeom", {}) or {}
    pts = []
    for ce in (ag.get("ConvexElems") or []):
        for v in (ce.get("VertexData") or []):
            x, y, z = float(v.get("X", 0)) * sx, float(v.get("Y", 0)) * sy, float(v.get("Z", 0)) * sz
            if math.isfinite(x) and math.isfinite(y) and math.isfinite(z):
                pts.append((x, y, z))
    if len(pts) < 4:
        return None
    xs = [p[0] for p in pts]; ys = [p[1] for p in pts]; zs = [p[2] for p in pts]
    c = ((min(xs)+max(xs))/2, (min(ys)+max(ys))/2, (min(zs)+max(zs))/2)
    cx, cy, cz = rot_pt(rp, ry, rr, c[0], c[1], c[2])
    center = unreal.Vector(cx + lx, cy + ly, cz + lz)
    size = (max(1.0, max(xs)-min(xs)), max(1.0, max(ys)-min(ys)), max(1.0, max(zs)-min(zs)))
    return center, size, (rp, ry, rr)

def set_author_water_flag(vol, e):
    """a pain volume of the author's with bWaterVolume False must not make the pawn swim (the class default is True: CastleTest03's public pak swims)"""
    if e.get("Type") not in ("UTPainVolume", "PainCausingVolume"): return
    wv = (e.get("Properties", {}) or {}).get("bWaterVolume")
    if wv is None: return
    try: vol.set_editor_property("water_volume", bool(wv))
    except Exception as _ex: m("  WARN bWaterVolume not set on '%s' (%r)" % (e.get("Name"), _ex))

def world_parts(e):
    """the author's convex parts of a volume brush: (brush component location, rotation, [point list per part]) with the brush scale applied; None without a hull"""
    P = e.get("Properties", {}) or {}
    bc = resolve_ref(P.get("BrushComponent"))
    bcp = (bc.get("Properties", {}) if bc else {}) or {}
    L = bcp.get("RelativeLocation", {}) or {}; S = bcp.get("RelativeScale3D", {}) or {}; R = bcp.get("RelativeRotation", {}) or {}
    sx, sy, sz = S.get("X", 1.0), S.get("Y", 1.0), S.get("Z", 1.0)
    bs = resolve_ref(bcp.get("BrushBodySetup"), want_type="BodySetup")
    ag = ((bs.get("Properties", {}) if bs else {}) or {}).get("AggGeom", {}) or {}
    parts = []
    for ce in (ag.get("ConvexElems") or []):
        pts = []
        for v in (ce.get("VertexData") or []):
            x, y, z = float(v.get("X", 0)) * sx, float(v.get("Y", 0)) * sy, float(v.get("Z", 0)) * sz
            if math.isfinite(x) and math.isfinite(y) and math.isfinite(z): pts.append((x, y, z))
        if len(pts) >= 4: parts.append(pts)
    if not parts: return None
    return ((L.get("X", 0.0), L.get("Y", 0.0), L.get("Z", 0.0)), (R.get("Pitch", 0.0), R.get("Yaw", 0.0), R.get("Roll", 0.0)), parts)

def rotated(rot):
    return bool(rot) and any(abs(a) > 0.01 for a in rot)

def set_rot(vol, rot):
    if rotated(rot):
        vol.set_actor_rotation(unreal.Rotator(roll=rot[2], pitch=rot[0], yaw=rot[1]), False)

world = ue.load_map(PKG)
eas = ue.actors()

# idempotency
_dropped = 0
for a in list(eas.get_all_level_actors()):
    try:
        if a.get_actor_label().startswith("Recon_Vol_"):
            loss_ok.removed(a, 'reconstruct_volumes', 'Recon_Vol_ volume of an earlier run, rebuilt'); eas.destroy_actor(a); _dropped += 1
    except Exception:
        pass
m("VOLREC-DROPPED %d earlier Recon_Vol_* actor(s) removed before the respawn" % _dropped)

def load_dmgtype(ref):
    if not isinstance(ref, dict):
        return None
    on = ref.get("ObjectName") or ""
    cn = on.split("'")[1] if "'" in on else on
    cn = cn.rsplit(".", 1)[-1]
    for path in ("/Script/UnrealTournament." + cn, "/Script/Engine." + cn):
        try:
            c = unreal.load_object(None, path)
            if c:
                return c
        except Exception:
            pass
    return getattr(unreal, cn, None)

_expect = {}

def spawn_box_volume(cls, center, size, label, rot=None):
    """Spawn a volume and size its default cube brush to the target AABB via
    actor scale (BrushBuilder has no python build(); the default cube is a
    fixed build-dependent size, so measure-then-scale)."""
    vol = eas.spawn_actor_from_class(cls, center)
    if vol is None:
        return None
    vol.set_actor_label(label)
    _expect[label] = (center, size, rot)
    vol.set_actor_scale3d(unreal.Vector(1, 1, 1))
    e0 = vol.get_actor_bounds(False)[1]
    sx = size[0] / (2.0 * e0.x) if e0.x > 1.0 else 1.0
    sy = size[1] / (2.0 * e0.y) if e0.y > 1.0 else 1.0
    sz = size[2] / (2.0 * e0.z) if e0.z > 1.0 else 1.0
    vol.set_actor_scale3d(unreal.Vector(sx, sy, sz))
    set_rot(vol, rot)
    vol.set_actor_location(center, False, False)
    return vol

# --- walkable-surface scan: the pawn stands ON the chocolate surface, so its
# capsule sits ABOVE a volume whose top only reaches the liquid region -> never
# registers inside -> no swim/sound/pain.  Find the FLAT liquid-surface mesh
# (SM_WaterPlane / SM_Chocolate...) over each pool and extend the volume top up
# past it so a pawn entering the chocolate is inside the volume.  Detect the
# surface by MESH NAME (not material -- pickups carry liquid materials) + a small
# Z extent (excludes the tall vertical waterfall) + XY overlap.
SURF_MARGIN = float(os.environ.get("MAPPORT_VOLUME_SURFACE_MARGIN", "15"))
# XY inset of the swim/pain box INSIDE the liquid-surface footprint.  The
# surface mesh (SM_WaterPlane...) tucks UNDER the surrounding walkway, and the
# box top sits SURF_MARGIN above the surface, so a box cut to the raw footprint
# still catches the capsule (radius ~46) of a pawn walking BESIDE the pool ->
# AUTPainVolume::PainTimer (overlap-based) ticks damage on dry land and (with
# touch membership) swim flickers -> the reported "hopping next to the pool".
# 60 > capsule radius keeps a rim-walking capsule fully outside the box.
EDGE_INSET = float(os.environ.get("MAPPORT_VOLUME_EDGE_INSET", "60"))
SURF_KW = ("water", "chocolate", "lava", "slime", "goo", "ooze", "acid",
           "liquid", "fluid", "mud", "sewage", "swamp", "magma", "tar", "coolant")
_MAPTOK = PKG.rsplit("/", 1)[-1].lower().replace("-", "_")
_surfaces = []   # (x, y, topz, ex, ey)
for a in eas.get_all_level_actors():
    try:
        comps = a.get_components_by_class(unreal.StaticMeshComponent)
    except Exception:
        continue
    for c in comps:
        sm = c.get_editor_property("static_mesh")
        if not sm:
            continue
        mn = sm.get_name().lower().replace(_MAPTOK, "").replace("-", "")
        if not any(k in mn for k in SURF_KW):
            continue
        try:
            b = a.get_actor_bounds(False)
            o = a.get_actor_location(); ex = b[1]
        except Exception:
            continue
        if ex.z > 300.0:        # tall -> a waterfall/column, not a walk surface
            continue
        _surfaces.append((o.x, o.y, o.z + ex.z, ex.x, ex.y))
m("flat liquid surfaces found: %d" % len(_surfaces))

def extend_to_surface(center, size):
    """Size the swim/pain box to ONLY the submerged chocolate so the underwater
    effect fires exactly in the pool -- not on the walkway around/above it (with
    bPhysicsOnContact the pawn registers 'in water' the instant its capsule
    overlaps the box).  From the overlapping flat liquid-surface mesh (SM_WaterPlane
    /chocolate...) take:
      * box TOP  = surface Z + a SMALL margin (~15) -- so standing on the ground at
        the pool edge (capsule above the surface) does NOT trigger, but stepping
        into/below the chocolate does;
      * box XY   = the surface FOOTPRINT (clipped to <= the volume footprint) and
        centred on it -- so the surrounding walkway (outside the pool XY) is out;
      * box FLOOR= the original submerged basin floor (keep the depth for sinking).
    Returns (new_center, new_size, surfaceZ) or (center, size, None) if no surface."""
    floor = center.z - size[2] / 2.0
    best = None
    for (sx, sy, stopz, sex, sey) in _surfaces:
        # the surface must be CO-LOCATED (its centre inside the volume footprint),
        # so a standalone pain column doesn't get re-centred onto a distant pool
        if abs(sx - center.x) <= size[0] / 2.0 and abs(sy - center.y) <= size[1] / 2.0:
            # the pool surface = the overlapping flat mesh whose top is nearest the
            # volume's top (not a stray higher liquid mesh)
            if best is None or abs(stopz - (center.z + size[2] / 2.0)) < abs(best[2] - (center.z + size[2] / 2.0)):
                best = (sx, sy, stopz, sex, sey)
    if best is None:
        return center, size, None
    sx, sy, stopz, sex, sey = best
    try:
        import volume_box_check as _vbc0
        _sh = _vbc0.surface_clip_share(size, sex, sey)
        if _sh < _vbc0.MIN_SURFACE_SHARE:
            m("  surface mesh covers only %.0f percent of the volume's footprint: the author's box stays (no clip to the surface)" % (100 * _sh))
            return center, size, None
    except ImportError:
        pass
    top = stopz + SURF_MARGIN
    if top <= floor:
        top = floor + 50.0
    hx = min(sex, size[0] / 2.0)          # no wider than the pool footprint
    hy = min(sey, size[1] / 2.0)
    hx = max(50.0, hx - EDGE_INSET)       # inset off the rim (walkway capsules out)
    hy = max(50.0, hy - EDGE_INSET)
    ncz = (top + floor) / 2.0
    nc, ns = unreal.Vector(sx, sy, ncz), (2.0 * hx, 2.0 * hy, top - floor)
    try:                 # the coverage check wants 90 percent of the author's zone: a clip that leaves less takes water away where the author's players swim
        _ov = _vbc0.box_overlap_share((center.x, center.y, center.z), size, (nc.x, nc.y, nc.z), ns)
        if _ov < 0.90:
            m("  clip to the surface would leave %.0f percent of the author's zone: the author's box stays" % (100 * _ov))
            return center, size, None
    except NameError:
        pass
    return nc, ns, stopz

# --- collect volume AABBs by class ---
vols = {"UTWaterVolume": [], "UTPainVolume": [], "KillZVolume": []}
_parts = {}          # name -> (location, rotation, parts) of the volumes whose shape is NOT a box: built as brushes of their exact parts (import_exact)
exact_items = []     # (entry, kind "water" | "pain" | "kill", damage)
for e in exports:
    t = e.get("Type")
    if t not in vols:
        continue
    bb = world_bbox(e)
    if bb is None:
        m("SKIP %s %s: no recoverable brush hull" % (t, e.get("Name")))
        continue
    vols[t].append((e, bb[0], bb[1], bb[2]))
    try:
        _wp = world_parts(e)
        if _wp is not None and not VP.is_box(_wp[2]): _parts[str(e.get("Name"))] = _wp
    except Exception as _ex:
        m("parts of %s not read: %r" % (e.get("Name"), _ex))
    if rotated(bb[2]):
        m("ROTATED %s %s: yaw %.1f pitch %.1f roll %.1f, oriented box %.0f x %.0f x %.0f uu (the old world AABB would be larger by the rotation)" % (t, e.get("Name"), bb[2][1], bb[2][0], bb[2][2], bb[1][0], bb[1][1], bb[1][2]))

# --- the other volume classes (PainCausingVolume, PhysicsVolume, UTCustomPhysicsVolume, UTKillZVolume): the T3D import makes them (faithful_restore.py, MAPPORT_FAITHFUL_PHYSVOLS);
# a level without one (FR-Cheops, Cheops-v01, Chopse: PainCausingVolume gone) gets it here, as Recon_Vol_<name>, from the author's brush (oriented box); the volume-body leg
# (rebuild_volumes.py) then sets DamagePerSec, bPainCausing, PainInterval, priority, water flag, ... by name from the dump. One that is in the level is left alone.
OTHER_CLASSES = ("PainCausingVolume", "PhysicsVolume", "UTCustomPhysicsVolume", "UTKillZVolume")
_level_labels = set()
for _a in eas.get_all_level_actors():
    try: _level_labels.add(_a.get_actor_label())
    except Exception: pass
extra_vols = []
for e in exports:
    t = e.get("Type")
    if t not in OTHER_CLASSES or str(e.get("Name")) == "DefaultPhysicsVolume": continue
    n = str(e.get("Name"))
    if n in _level_labels or ("RESTORED_" + n) in _level_labels: continue
    bb = world_bbox(e)
    if bb is None:
        m("SKIP %s %s: no recoverable brush hull" % (t, n)); continue
    if t == "PainCausingVolume":        # not a box (Nova_WIP2's cylinder): a brush of the author's parts like the other pain volumes, not the box around them
        try:
            _wp = world_parts(e)
            if _wp is not None and not VP.is_box(_wp[2]): _parts[n] = _wp; exact_items.append((e, "pcv", float((e.get("Properties") or {}).get("DamagePerSec", 1.0)))); continue
        except Exception as _ex:
            m("parts of %s not read: %r" % (n, _ex))
    extra_vols.append((e, bb[0], bb[1], bb[2]))

# --- VOLUME-CLASSES: what this leg rebuilds and what it leaves to the T3D import (rebuild_volumes.py gives those their bodies), counted, never silent ---
_other = {}
for e in exports:
    t = e.get("Type") or ""
    if t.endswith("Volume") and t not in vols and t not in ("LightmassImportanceVolume", "NavMeshBoundsVolume", "PostProcessVolume", "LightmassCharacterIndirectDetailVolume", "AudioVolume"):
        _other[t] = _other.get(t, 0) + 1
_parented = []
for t in vols:
    for (e, c, sz, rot) in vols[t]:
        bc = resolve_ref((e.get("Properties") or {}).get("BrushComponent"))
        ap = ((bc.get("Properties", {}) if bc else {}) or {}).get("AttachParent")
        if ap: _parented.append(str(e.get("Name")))
m("VOLUME-CLASSES INFO rebuilt here: %s; not rebuilt here (T3D import keeps the source transform, rotation included; bodies by rebuild_volumes.py): %s; with an AttachParent (relative transform used as world, a rotated parent is NOT handled): %d%s" % (
    ", ".join("%s=%d" % (t, len(v)) for t, v in sorted(vols.items())), ", ".join("%s=%d" % kv for kv in sorted(_other.items())) or "none",
    len(_parented), (" (" + ", ".join(_parented[:6]) + ")") if _parented else ""))

def covered_by_pain(wc, we):
    """A water volume is redundant if a pain volume's centre sits inside it --
    UTPainVolume is BOTH a water volume (bWaterVolume=true in its ctor -> swim)
    AND a damage volume (PainTimer), so it alone gives sink+hurt; the co-located
    plain UTWaterVolume would only compete for the pawn's current physics volume
    and (winning on priority) suppress the pain -> pawn takes damage but never
    sinks.  So drop the water and let the pain volume own the region."""
    for (pe, pc, pex, _r) in vols["UTPainVolume"]:
        if (abs(pc.x - wc.x) <= we[0] and abs(pc.y - wc.y) <= we[1]
                and abs(pc.z - wc.z) <= we[2]):
            return pe
    return None

made = {"UTBoxWaterVolume": 0, "KillZVolume": 0, "skipped_water": 0, "brush_fallback": 0}

# Native box volume: a UBoxComponent root fixes the brush overlap-membership
# failure (a scaled brush AVolume reports the right BOUNDS but never registers
# the pawn as INSIDE -> no swim/sound/pain).  Defaults bWaterVolume=true,
# bPhysicsOnContact=true, bPainCausing=true -> the pawn overlapping the box
# reliably sinks+swims+splashes+takes damage.  We feed it the SAME AABB
# (center transform + half-extent) we derived from the original brush bounds.
BOXVOL = getattr(unreal, "UTBoxWaterVolume", None)
m("UTBoxWaterVolume available=%s" % (BOXVOL is not None))

def spawn_box_water(center, size, dmg, label, contact, rot=None):
    vol = eas.spawn_actor_from_class(BOXVOL, center)
    if vol is None:
        return None
    vol.set_actor_label(label)
    for pn in ("box_extent", "BoxExtent"):
        try:
            vol.set_editor_property(pn, unreal.Vector(size[0] / 2.0, size[1] / 2.0, size[2] / 2.0)); break
        except Exception:
            pass
    for pn in ("damage_per_sec", "DamagePerSec"):
        try:
            vol.set_editor_property(pn, float(dmg)); break
        except Exception:
            pass
    # Membership mode, per volume kind:
    # * POOL (a flat liquid surface was matched): bPhysicsOnContact=TRUE --
    #   required for sink/swim, because with centre-based membership a pawn
    #   standing in a SHALLOW basin keeps its capsule centre (~90uu above the
    #   feet) ABOVE the box top (surface+SURF_MARGIN) and never registers as
    #   "in the water".  The walk-BESIDE-the-pool hop is prevented
    #   GEOMETRICALLY: EDGE_INSET + the contain_to_basin audit guarantee no
    #   walkable floor lies inside the box footprint at surface height.
    # * COLUMN (no surface -- e.g. the vertical chocolate-waterfall shaft):
    #   bPhysicsOnContact=FALSE = the stock-engine PhysicsVolume default the
    #   ORIGINAL brush volume used.  A column's box spans walkway heights, so
    #   contact membership made anyone walking within its XY hop/swim-flicker;
    #   centre membership means you must actually step INTO the falls.
    try:
        vol.set_editor_property("physics_on_contact", bool(contact))
    except Exception as ex:
        m("  WARN could not set physics_on_contact (%r)" % ex)
    set_rot(vol, rot)
    vol.set_actor_location(center, False, False)
    return vol

# NOTE: the walkable-rim containment audit/shrink lives in volume_contain.py,
# run under the TICKING editor (run_editor_mainloop.sh, convert_map.sh leg
# [11.55]) -- unreal.SystemLibrary line traces silently return None in the
# plain pythonscript commandlet (no live physics scene), so an in-leg audit
# here would pass vacuously.  This leg only sizes boxes from the dump + the
# liquid surface (extend_to_surface + EDGE_INSET) and sets membership mode.
# --- water/pain -> ONE native UTBoxWaterVolume per region (pain damage folded in) ---
# Build a merged region list: each pain volume (with its damage), plus each water
# volume NOT covered by a pain volume (damage 0 = pure water).
regions = []
for (e, center, size, rot) in vols["UTPainVolume"]:
    # the author's damage; a value the dump lacks is the class default of the author's class, 1.0 (AUTPainVolume / APainCausingVolume), not 25; an explicit 0 stays 0
    _dv = (e.get("Properties", {}) or {}).get("DamagePerSec")
    dmg = 1.0 if _dv is None else float(_dv)
    regions.append((e, center, size, dmg, rot))
for (e, center, size, rot) in vols["UTWaterVolume"]:
    if covered_by_pain(center, size) is not None:
        made["skipped_water"] += 1
        m("skip redundant UTWaterVolume '%s' (a pain box already covers it)" % e.get("Name"))
        continue
    regions.append((e, center, size, 0.0, rot))

for (e, center, size, dmg, rot) in regions:
    if str(e.get("Name")) in _parts:
        exact_items.append((e, "water" if e.get("Type") == "UTWaterVolume" else "pain", dmg))
        continue
    center, size, surf = extend_to_surface(center, size) if not rotated(rot) else (center, size, None)    # a rotated pool keeps its oriented box
    if surf is not None:
        m("  '%s' surfaceZ=%.0f -> box top extended to %.0f (pawn enters -> sink+swim+splash%s)"
          % (e.get("Name"), surf, center.z + size[2] / 2.0, "+pain" if dmg > 0 else ""))
    if BOXVOL is not None:
        vol = spawn_box_water(center, size, dmg, "Recon_Vol_" + str(e.get("Name")),
                              contact=(surf is not None), rot=rot)
        if vol is not None:
            made["UTBoxWaterVolume"] += 1
            m("built UTBoxWaterVolume '%s' center=(%.0f,%.0f,%.0f) half-extent=(%.0f,%.0f,%.0f) dmg=%.0f"
              % (e.get("Name"), center.x, center.y, center.z, size[0] / 2, size[1] / 2, size[2] / 2, dmg))
            continue
    # fallback (editor without the native class): the old brush UTPainVolume
    vol = spawn_box_volume(unreal.UTPainVolume, center, size, "Recon_Vol_" + str(e.get("Name")), rot)
    if vol is not None:
        try: vol.set_editor_property("damage_per_sec", dmg)
        except Exception: pass
        if e.get("Type") != "UTPainVolume" and e.get("Type") != "PainCausingVolume":
            # the author's class is a water class WITHOUT pain: a UTPainVolume stand-in must not hurt (bPainCausing stays True from the class: AUTPainVolume::ActorEnteredVolume sends a
            # flag without a holder home, the crash of AlphainSpain / DormantCoast); damage 0, no entry pain
            for _pn, _pv in (("pain_causing", False), ("entry_pain", False), ("damage_per_sec", 0.0)):
                try: vol.set_editor_property(_pn, _pv)
                except Exception as _ex: m("  WARN %s not set on the water stand-in '%s' (%r)" % (_pn, e.get("Name"), _ex))
            made["standin_no_pain"] = made.get("standin_no_pain", 0) + 1
            m("water stand-in '%s': bPainCausing False, damage 0, no entry pain (the author's class %s has no pain)" % (e.get("Name"), e.get("Type")))
        set_author_water_flag(vol, e)
        made["brush_fallback"] += 1
        m("built brush-fallback UTPainVolume '%s' (UTBoxWaterVolume unavailable)" % e.get("Name"))

# --- KillZVolume ---
for (e, center, size, rot) in vols["KillZVolume"]:
    if str(e.get("Name")) in _parts:
        exact_items.append((e, "kill", 0.0))
        continue
    vol = spawn_box_volume(unreal.KillZVolume, center, size, "Recon_Vol_" + str(e.get("Name")), rot)
    if vol is not None:
        made["KillZVolume"] += 1
        m("built KillZVolume '%s' center=(%.0f,%.0f,%.0f)" % (e.get("Name"), center.x, center.y, center.z))

# --- the other classes that the level lacks ---
made["other"] = 0
for (e, center, size, rot) in extra_vols:
    t = e.get("Type"); cls = getattr(unreal, t, None)
    if cls is None:
        m("SKIP %s %s: this editor has no class %s" % (t, e.get("Name"), t)); continue
    vol = spawn_box_volume(cls, center, size, "Recon_Vol_" + str(e.get("Name")), rot)
    if vol is None: continue
    P_ = e.get("Properties", {}) or {}
    if P_.get("DamagePerSec") is not None:
        try: vol.set_editor_property("damage_per_sec", float(P_["DamagePerSec"]))
        except Exception: pass
    if t == "PainCausingVolume":
        try: vol.set_editor_property("pain_causing", True)
        except Exception: pass
    set_author_water_flag(vol, e)       # Canyon_MMT PainCausingVolume_3: the author's bWaterVolume True, the engine class default False
    made["other"] += 1
    m("built missing %s '%s' center=(%.0f,%.0f,%.0f) box %.0f x %.0f x %.0f yaw %.1f dmg=%s (oriented box of the author's hull; properties from the dump by the volume-body leg)" % (
        t, e.get("Name"), center.x, center.y, center.z, size[0], size[1], size[2], (rot or (0, 0, 0))[1], P_.get("DamagePerSec")))

# --- doubled volumes: the author's data decides how many copies stay (volume_dedupe.py); afterwards the count per class must equal the author's ---
try:
    import volume_dedupe as _vd
    _author = []
    for _e in exports:
        if _e.get("Type") in OTHER_CLASSES and str(_e.get("Name")) != "DefaultPhysicsVolume":
            _bb = world_bbox(_e)
            _author.append((str(_e.get("Name")), _e.get("Type"), (_bb[0].x, _bb[0].y, _bb[0].z) if _bb else None, tuple(v / 2.0 for v in _bb[1]) if _bb else None))
    _items = []; _byk = {}
    for _a in eas.get_all_level_actors():
        try:
            _c = _a.get_class().get_name()
            if _c not in OTHER_CLASSES or _a.get_actor_label() == "DefaultPhysicsVolume": continue
            _o, _x = _a.get_actor_bounds(False)
            _items.append((len(_items), _a.get_actor_label(), _c, (_o.x, _o.y, _o.z), (_x.x, _x.y, _x.z))); _byk[len(_items) - 1] = _a
        except Exception:
            pass
    _gone = _vd.surplus(_items, _author)
    for _k in _gone:
        m("VOLUME-DEDUPE removed %s (the author's name is represented by another actor, or the box exceeds the author's count)" % _items[_k][1])
        loss_ok.removed(_byk[_k], 'reconstruct_volumes', 'VOLUME-DEDUPE: author name represented by another actor or above the author count'); eas.destroy_actor(_byk[_k])
    _left = [it for it in _items if it[0] not in set(_gone)]
    _bad = ["%s %d in the level, %d in the author's data" % (k, v[0], v[1]) for k, v in sorted(_vd.counts(_left, _author).items()) if v[0] != v[1]]
    # "<NAME>-CHECK FAIL" is the form buildwarn_lines.sh holds a map on (and a later OK clears)
    m("VOLUME-DEDUPE-CHECK %s volumes_checked=%d removed=%d%s" % ("FAIL" if _bad else "OK", len(_items), len(_gone), (": " + "; ".join(_bad)) if _bad else ""))
except Exception as _ex:
    m("VOLUME-DEDUPE-CHECK FAIL not run: %r" % (_ex,))

# --- VOLUME-BOX-CHECK: each built box against the source brush (centre, oriented extent, rotation); volume_box_check.py ---
try:
    import volume_box_check as _vbc
    _bad = []; _n = 0
    for _lab, (_c, _sz, _rot) in _expect.items():
        _a = next((a for a in eas.get_all_level_actors() if a.get_actor_label() == _lab), None)
        if _a is None: continue
        _o, _x = _a.get_actor_bounds(False); _r = _a.get_actor_rotation(); _n += 1
        _bad += _vbc.problems(_lab, (_c.x, _c.y, _c.z), _sz, _rot, (_o.x, _o.y, _o.z), (_x.x, _x.y, _x.z), (_r.pitch, _r.yaw, _r.roll))
    m("VOLUME-BOX-CHECK %s volumes=%d%s" % ("FAIL" if _bad else "OK", _n, (": " + "; ".join(_bad[:8])) if _bad else ""))
except Exception as _ex:
    m("VOLUME-BOX-CHECK INFO not run: %r" % (_ex,))

# --- volumes whose shape is not a box: a brush of the author's exact parts (volume_parts.py), checked against the author's parts ---
def import_exact():
    global world, eas
    CP = {"water": "/Script/UnrealTournament.UTPainVolume", "pain": "/Script/UnrealTournament.UTPainVolume", "kill": "/Script/Engine.KillZVolume", "pcv": "/Script/Engine.PainCausingVolume"}
    blocks, meta = [], {}
    for (e, kind, dmg) in exact_items:
        nm = str(e.get("Name")); loc, rot, parts = _parts[nm]
        blk = VP.t3d_block(CP[kind], "Recon_Vol_" + nm, "Recon_Vol_" + nm, parts, loc, rot)
        if blk is None:
            m("PARTS-SKIP %s: the parts give no closed brush" % nm); continue
        blocks.append(blk); meta[nm] = (e, kind, dmg)
    if not blocks: return
    txt = ue.fix_t3d_classes("Begin Map Name=MapportVolParts\n   Begin Level\n" + "\n".join(blocks) + "\n   End Level\nBegin Surface\nEnd Surface\nEnd Map\n")[0]
    out = os.environ.get("MAPPORT_STATUS", "/tmp/volrec") + ".parts.t3d"
    open(out, "w").write(txt)
    unreal.SystemLibrary.execute_console_command(world, "MAP IMPORTADD FILE=" + out)
    ue.save_map(world, PKG); world = ue.load_map(PKG); eas = ue.actors()      # the import leaves the world cleaned up: save + reload
    by = {}
    for a in eas.get_all_level_actors():
        try: by[a.get_actor_label()] = a
        except Exception: pass
    for nm, (e, kind, dmg) in meta.items():
        a = by.get("Recon_Vol_" + nm)
        if a is None:
            m("PARTS-FAIL %s: not in the level after the import" % nm); continue
        if kind != "kill":
            try: a.set_editor_property("damage_per_sec", float(dmg))
            except Exception: pass
            set_author_water_flag(a, e)
        if kind == "pcv":
            try: a.set_editor_property("pain_causing", True)
            except Exception: pass
        if kind == "water":
            for _pn, _pv in (("pain_causing", False), ("entry_pain", False), ("damage_per_sec", 0.0)):
                try: a.set_editor_property(_pn, _pv)
                except Exception as _ex: m("  WARN %s not set on the water stand-in '%s' (%r)" % (_pn, nm, _ex))
            made["standin_no_pain"] = made.get("standin_no_pain", 0) + 1
        made["exact_parts"] = made.get("exact_parts", 0) + 1
        m("built %s '%s' from %d exact convex part(s) (brush of the author's parts, not a box)" % ({"water": "water stand-in", "pain": "UTPainVolume", "kill": "KillZVolume", "pcv": "PainCausingVolume"}[kind], nm, len(_parts[nm][2])))
    unreal.SystemLibrary.execute_console_command(world, "MAP REBUILD")          # BSP nodes from the polygons, then the body (REBUILDVOLUMES leaves a node-less brush empty)
    # VOLUME-PARTS-CHECK: points of the author's world (path nodes, part centres, the corners of the bounding box) are inside our body exactly when they are inside the author's parts
    try:
        import killz_rule as K
        pts = [("node", (x, y, z + 108.0)) for x, y, z in K.path_node_floors(exports)]
    except Exception as _ex:
        pts = []; m("VOLUME-PARTS-CHECK: no path nodes (%r)" % (_ex,))
    OBJ = []
    for _i in range(1, 33):
        _v = getattr(unreal.ObjectTypeQuery, "OBJECT_TYPE_QUERY%d" % _i, None)
        if isinstance(_v, unreal.ObjectTypeQuery): OBJ.append(_v)
    def body_hit(a, p):
        got = unreal.SystemLibrary.sphere_overlap_actors(world, unreal.Vector(*p), 2.0, OBJ, unreal.Volume, [])
        if isinstance(got, tuple): got = got[-1]
        return any(g.get_path_name() == a.get_path_name() for g in (got or []))
    bad, warn, nchk = [], [], 0
    for nm, (e, kind, dmg) in meta.items():
        a = by.get("Recon_Vol_" + nm)
        if a is None: continue
        loc, rot, parts = _parts[nm]; pl = VP.planes_of(parts)
        allp = [q for h in parts for q in h]
        mn = [min(q[i] for q in allp) for i in range(3)]; mx = [max(q[i] for q in allp) for i in range(3)]
        samp = list(pts)
        for h in parts:                                    # a point inside every part (its centre) and the 8 corners of the bounding box
            c = tuple(sum(q[i] for q in h) / len(h) for i in range(3))
            samp.append(("centre", tuple(VP._rot_fwd(c, rot, loc))))
        import itertools as _it
        for cx, cy, cz in _it.product((0, 1), repeat=3):
            samp.append(("corner", tuple(VP._rot_fwd((mn[0] if not cx else mx[0], mn[1] if not cy else mx[1], mn[2] if not cz else mx[2]), rot, loc))))
        wrong, lost = [], []
        for lab, p in samp:
            want = VP.in_parts(pl, loc, rot, p)
            try: got = body_hit(a, p)
            except Exception as _ex:
                m("VOLUME-PARTS-CHECK probe error: %r" % (_ex,)); got = want
            nchk += 1
            if got and not want: wrong.append(lab)
            elif want and not got: lost.append(lab)
        if wrong or lost:
            (warn if kind == "water" else bad).append("%s: %d point(s) covered that the author's parts do not cover%s, %d author point(s) not covered" % (nm, len(wrong), " [%s]" % ",".join(sorted(set(wrong))), len(lost)))
    m("VOLUME-PARTS-CHECK %s volumes=%d points=%d%s" % ("FAIL" if bad else ("WARN" if warn else "OK"), len(meta), nchk, (": " + "; ".join((bad + warn)[:8])) if (bad or warn) else ""))

if exact_items:
    try: import_exact()
    except Exception as _ex:
        m("VOLUME-PARTS-CHECK FAIL the exact-parts import raised %r" % (_ex,))
ok = ue.save_map(world, PKG)
m("reconstructed volumes: %s  map saved=%s" % (made, ok))
m("done")
