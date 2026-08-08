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
    """World AABB of a volume brush from its baked ConvexElems. -> (center, size) or None."""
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
            x, y, z = rot_pt(rp, ry, rr, x, y, z)
            x, y, z = x + lx, y + ly, z + lz
            if math.isfinite(x) and math.isfinite(y) and math.isfinite(z):
                pts.append((x, y, z))
    if len(pts) < 4:
        return None
    xs = [p[0] for p in pts]; ys = [p[1] for p in pts]; zs = [p[2] for p in pts]
    center = unreal.Vector((min(xs)+max(xs))/2, (min(ys)+max(ys))/2, (min(zs)+max(zs))/2)
    size = (max(1.0, max(xs)-min(xs)), max(1.0, max(ys)-min(ys)), max(1.0, max(zs)-min(zs)))
    return center, size

world = unreal.EditorLoadingAndSavingUtils.load_map(PKG)
eas = unreal.get_editor_subsystem(unreal.EditorActorSubsystem)

# idempotency
for a in list(eas.get_all_level_actors()):
    try:
        if a.get_actor_label().startswith("Recon_Vol_"):
            eas.destroy_actor(a)
    except Exception:
        pass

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

def spawn_box_volume(cls, center, size, label):
    """Spawn a volume and size its default cube brush to the target AABB via
    actor scale (BrushBuilder has no python build(); the default cube is a
    fixed build-dependent size, so measure-then-scale)."""
    vol = eas.spawn_actor_from_class(cls, center)
    if vol is None:
        return None
    vol.set_actor_label(label)
    vol.set_actor_scale3d(unreal.Vector(1, 1, 1))
    e0 = vol.get_actor_bounds(False)[1]
    sx = size[0] / (2.0 * e0.x) if e0.x > 1.0 else 1.0
    sy = size[1] / (2.0 * e0.y) if e0.y > 1.0 else 1.0
    sz = size[2] / (2.0 * e0.z) if e0.z > 1.0 else 1.0
    vol.set_actor_scale3d(unreal.Vector(sx, sy, sz))
    vol.set_actor_location(center, False, False)
    return vol

# --- walkable-surface scan: the pawn stands ON the chocolate surface, so its
# capsule sits ABOVE a volume whose top only reaches the liquid region -> never
# registers inside -> no swim/sound/pain.  Find the FLAT liquid-surface mesh
# (SM_WaterPlane / SM_Chocolate...) over each pool and extend the volume top up
# past it so a pawn entering the chocolate is inside the volume.  Detect the
# surface by MESH NAME (not material -- pickups carry liquid materials) + a small
# Z extent (excludes the tall vertical waterfall) + XY overlap.
SURF_MARGIN = float(os.environ.get("MAPPORT_VOLUME_SURFACE_MARGIN", "140"))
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
    """Raise the volume TOP to (highest overlapping flat liquid surface + margin)
    so a pawn standing in the chocolate is inside the volume.  Keeps the floor."""
    cur_top = center.z + size[2] / 2.0
    floor = center.z - size[2] / 2.0
    surf = None
    for (sx, sy, stopz, sex, sey) in _surfaces:
        if abs(sx - center.x) <= size[0] / 2.0 + sex and abs(sy - center.y) <= size[1] / 2.0 + sey:
            surf = stopz if surf is None else max(surf, stopz)
    if surf is None:
        return center, size, None
    target_top = surf + SURF_MARGIN
    if target_top <= cur_top:
        return center, size, surf
    new_size_z = target_top - floor
    new_center = unreal.Vector(center.x, center.y, (target_top + floor) / 2.0)
    return new_center, (size[0], size[1], new_size_z), surf

# --- collect volume AABBs by class ---
vols = {"UTWaterVolume": [], "UTPainVolume": [], "KillZVolume": []}
for e in exports:
    t = e.get("Type")
    if t not in vols:
        continue
    bb = world_bbox(e)
    if bb is None:
        m("SKIP %s %s: no recoverable brush hull" % (t, e.get("Name")))
        continue
    vols[t].append((e, bb[0], bb[1]))

def covered_by_pain(wc, we):
    """A water volume is redundant if a pain volume's centre sits inside it --
    UTPainVolume is BOTH a water volume (bWaterVolume=true in its ctor -> swim)
    AND a damage volume (PainTimer), so it alone gives sink+hurt; the co-located
    plain UTWaterVolume would only compete for the pawn's current physics volume
    and (winning on priority) suppress the pain -> pawn takes damage but never
    sinks.  So drop the water and let the pain volume own the region."""
    for (pe, pc, pex) in vols["UTPainVolume"]:
        if (abs(pc.x - wc.x) <= we[0] and abs(pc.y - wc.y) <= we[1]
                and abs(pc.z - wc.z) <= we[2]):
            return pe
    return None

made = {"UTWaterVolume": 0, "UTPainVolume": 0, "KillZVolume": 0, "skipped_water": 0}

# --- UTPainVolume: the combined sink+hurt volume for chocolate pools ---
for (e, center, size) in vols["UTPainVolume"]:
    P = e.get("Properties", {}) or {}
    # priority above the co-located water it replaces (default water Priority=1)
    coloc_pri = 0
    for (we2, wc2, wex2) in vols["UTWaterVolume"]:
        if (abs(wc2.x - center.x) <= size[0] and abs(wc2.y - center.y) <= size[1]):
            coloc_pri = max(coloc_pri, int((we2.get("Properties", {}) or {}).get("Priority") or 0))
    center, size, surf = extend_to_surface(center, size)
    if surf is not None:
        m("  pain '%s' surfaceZ=%.0f -> top extended to %.0f (pawn enters -> swim+sound+pain)"
          % (e.get("Name"), surf, center.z + size[2] / 2.0))
    vol = spawn_box_volume(unreal.UTPainVolume, center, size, "Recon_Vol_" + str(e.get("Name")))
    if vol is None:
        m("FAIL spawn pain %s" % e.get("Name")); continue
    # bWaterVolume stays true (ctor default) => swim.  Damage from the dump.
    for src, dst in (("DamagePerSec", "damage_per_sec"), ("PainInterval", "pain_interval")):
        if src in P:
            try: vol.set_editor_property(dst, float(P[src]))
            except Exception as ex: m("  set %s err %r" % (dst, ex))
    dt = load_dmgtype(P.get("DamageType"))
    if dt is not None:
        try: vol.set_editor_property("damage_type", dt)
        except Exception as ex: m("  set damage_type err %r" % ex)
    try: vol.set_editor_property("priority", max(2, coloc_pri + 1))
    except Exception: pass
    made["UTPainVolume"] += 1
    m("built UTPainVolume(sink+hurt) '%s' center=(%.0f,%.0f,%.0f) size=(%.0f,%.0f,%.0f) pri=%d dmg=%s"
      % (e.get("Name"), center.x, center.y, center.z, size[0], size[1], size[2],
         max(2, coloc_pri + 1), P.get("DamagePerSec")))

# --- UTWaterVolume: only where NOT covered by a pain volume (pure water) ---
for (e, center, size) in vols["UTWaterVolume"]:
    pe = covered_by_pain(center, size)
    if pe is not None:
        made["skipped_water"] += 1
        m("skip redundant UTWaterVolume '%s' (covered by pain %s -> pain owns sink+hurt)"
          % (e.get("Name"), pe.get("Name")))
        continue
    P = e.get("Properties", {}) or {}
    center, size, surf = extend_to_surface(center, size)
    if surf is not None:
        m("  water '%s' surfaceZ=%.0f -> top extended to %.0f" % (e.get("Name"), surf, center.z + size[2] / 2.0))
    vol = spawn_box_volume(unreal.UTWaterVolume, center, size, "Recon_Vol_" + str(e.get("Name")))
    if vol is None:
        m("FAIL spawn water %s" % e.get("Name")); continue
    for src, dst in (("FluidFriction", "fluid_friction"), ("TerminalVelocity", "terminal_velocity"),
                     ("Priority", "priority")):
        if src in P:
            try: vol.set_editor_property(dst, P[src])
            except Exception: pass
    made["UTWaterVolume"] += 1
    m("built UTWaterVolume(pure) '%s' center=(%.0f,%.0f,%.0f)" % (e.get("Name"), center.x, center.y, center.z))

# --- KillZVolume ---
for (e, center, size) in vols["KillZVolume"]:
    vol = spawn_box_volume(unreal.KillZVolume, center, size, "Recon_Vol_" + str(e.get("Name")))
    if vol is not None:
        made["KillZVolume"] += 1
        m("built KillZVolume '%s' center=(%.0f,%.0f,%.0f)" % (e.get("Name"), center.x, center.y, center.z))

ok = unreal.EditorLoadingAndSavingUtils.save_map(world, PKG)
m("reconstructed volumes: %s  map saved=%s" % (made, ok))
m("done")
