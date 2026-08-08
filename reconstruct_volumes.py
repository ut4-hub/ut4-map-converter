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

made = {k: 0 for k in VOL_CLASSES}
for e in exports:
    t = e.get("Type")
    cls = VOL_CLASSES.get(t)
    if cls is None:
        continue
    bb_res = world_bbox(e)
    if bb_res is None:
        m("SKIP %s %s: no recoverable brush hull" % (t, e.get("Name")))
        continue
    center, size = bb_res
    vol = eas.spawn_actor_from_class(cls, center)
    if vol is None:
        m("FAIL spawn %s %s" % (t, e.get("Name")))
        continue
    vol.set_actor_label("Recon_Vol_" + str(e.get("Name")))
    # A spawned volume carries a default cube brush of a FIXED (build-dependent)
    # size and BrushBuilder has no python build().  Measure that default cube's
    # world half-extents, then scale the actor so the brush collision matches the
    # target AABB exactly -- robust regardless of the default cube size.
    vol.set_actor_scale3d(unreal.Vector(1, 1, 1))
    b0 = vol.get_actor_bounds(False)
    e0 = b0[1]
    sx = size[0] / (2.0 * e0.x) if e0.x > 1.0 else 1.0
    sy = size[1] / (2.0 * e0.y) if e0.y > 1.0 else 1.0
    sz = size[2] / (2.0 * e0.z) if e0.z > 1.0 else 1.0
    vol.set_actor_scale3d(unreal.Vector(sx, sy, sz))
    vol.set_actor_location(center, False, False)
    # gameplay properties
    P = e.get("Properties", {}) or {}
    if t == "UTPainVolume":
        for src, dst in (("DamagePerSec", "damage_per_sec"), ("PainInterval", "pain_interval")):
            if src in P:
                try: vol.set_editor_property(dst, float(P[src]))
                except Exception as ex: m("  set %s err %r" % (dst, ex))
        dt = load_dmgtype(P.get("DamageType"))
        if dt is not None:
            try: vol.set_editor_property("damage_type", dt)
            except Exception as ex: m("  set damage_type err %r" % ex)
    if t == "UTWaterVolume":
        for src, dst in (("FluidFriction", "fluid_friction"), ("TerminalVelocity", "terminal_velocity"),
                         ("Priority", "priority")):
            if src in P:
                try: vol.set_editor_property(dst, P[src])
                except Exception: pass
    b = vol.get_actor_bounds(False)
    made[t] += 1
    m("built %s '%s' center=(%.0f,%.0f,%.0f) size=(%.0f,%.0f,%.0f) -> bounds extent=%s"
      % (t, e.get("Name"), center.x, center.y, center.z, size[0], size[1], size[2], b[1]))

ok = unreal.EditorLoadingAndSavingUtils.save_map(world, PKG)
m("reconstructed volumes: %s  map saved=%s" % (made, ok))
m("done")
