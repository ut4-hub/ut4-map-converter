"""rebuild_bv_from_hulls.py - rebuild SM_<Map>_BlockingVols from the map's
BAKED convex hulls instead of plane-grouped brush points.

BUG THIS FIXES: the old BV assembly collected ALL brush-model points lying on
each node plane and angular-sorted them into a single polygon.  For brushes
with multiple lobes / concave outlines that MERGES separate faces into one
phantom convex face spanning space the volume never occupied - e.g. an
invisible ramp hovering 66-105uu above the central staircase treads
(the "float going down the middle stairs" bug).  The cooked pak's
BrushBodySetup ConvexElems are the авторitative collision geometry; convex
face extraction from a hull's own vertex set is correct by construction.

Keeps the proven shipping mechanics: ONE double-sided complex-as-simple
trisoup mesh + the existing COLLISION_BlockingVolumes actor.

env: MAPPORT_OUTPKG, MAPPORT_JSON, MAPPORT_STATUS
"""
import unreal, os, json, math
import sys as _sys, os as _os
_f = globals().get('__file__') or ''
for _p in (_os.environ.get('MAPPORT_WORK', ''), _os.path.dirname(_os.path.abspath(_f)) if _f else '', _os.path.dirname(_os.path.dirname(_os.path.abspath(_f))) if _f else ''):
    if _p and _p not in _sys.path: _sys.path.insert(0, _p)
import ue_compat as ue

PKG = os.environ.get("MAPPORT_OUTPKG", "/Game/RecoveredMaps/FR-Horus_WIP03")
JSON_IN = os.environ.get("MAPPORT_JSON", "/mnt/vms/work-mapport/FR-Horus_WIP03-actors.json")
SF = os.environ.get("MAPPORT_STATUS", "/mnt/vms/work-mapport/rebuild_bv.txt")
open(SF, "w").close()
def m(s):
    open(SF, "a").write(str(s) + "\n"); unreal.log("BVH: " + str(s))

exports = json.load(open(JSON_IN, encoding="utf-8"))
by_name = {}
for e in exports:
    by_name.setdefault(e.get("Name"), []).append(e)
bv_actors = set(a["Name"] for a in exports if a.get("Type") == "BlockingVolume")

# Cooked BodySetup NAMES COLLIDE across brushes (Horus: 28 duplicated names,
# e.g. 15 distinct exports all called "BodySetup_635").  Resolving the
# BrushBodySetup ref by name-first-match hands a brush ANOTHER brush's hulls,
# planted at this brush's transform = phantom invisible walls (the right-side
# staircase blocker: 74/157 Horus BVs mis-resolved).  The dump array is in
# export order, so the ref's ObjectPath index ("<pkg>.<idx>") is authoritative.
_resolve_stats = {"index": 0, "fallback": 0, "miss": 0}
def resolve_ref(ref, want_type=None):
    """ref = {'ObjectName':..., 'ObjectPath': '<pkg>.<exportIndex>'} -> export dict."""
    if not isinstance(ref, dict):
        return None
    name = (ref.get("ObjectName") or "").split(".")[-1].rstrip("'")
    path = ref.get("ObjectPath") or ""
    if "." in path:
        try:
            idx = int(path.rsplit(".", 1)[1])
        except ValueError:
            idx = -1
        if 0 <= idx < len(exports):
            e = exports[idx]
            if e.get("Name") == name and (want_type is None or e.get("Type") == want_type):
                _resolve_stats["index"] += 1
                return e
    # fallback: name match, but ONLY if unambiguous
    cands = [c for c in (by_name.get(name) or [])
             if want_type is None or c.get("Type") == want_type]
    if len(cands) == 1:
        _resolve_stats["fallback"] += 1
        return cands[0]
    _resolve_stats["miss"] += 1
    m("WARN unresolvable ref %s (%d name candidates)" % (name, len(cands)))
    return None

def rot_pt(pitch, yaw, roll, x, y, z):
    if not (pitch or yaw or roll):
        return x, y, z
    q = unreal.Rotator(roll=roll, pitch=pitch, yaw=yaw).quaternion()
    v = q.rotate_vector(unreal.Vector(x, y, z))
    return v.x, v.y, v.z

def hull_faces(pts):
    """Faces of the convex hull of pts (pts assumed to BE the hull's verts).
    For each supporting plane (all points on one side), gather coplanar points
    and wind them around the face centroid, normal outward."""
    n = len(pts)
    faces = []
    seen = set()
    EPS = 0.5
    for i in range(n):
        for j in range(i + 1, n):
            for k in range(j + 1, n):
                ax, ay, az = pts[i]
                bx, by, bz = pts[j]
                cx, cy, cz = pts[k]
                ux, uy, uz = bx - ax, by - ay, bz - az
                vx, vy, vz = cx - ax, cy - ay, cz - az
                nx, ny, nz = uy * vz - uz * vy, uz * vx - ux * vz, ux * vy - uy * vx
                ln = math.sqrt(nx * nx + ny * ny + nz * nz)
                if ln < 1e-4:
                    continue
                nx, ny, nz = nx / ln, ny / ln, nz / ln
                w = nx * ax + ny * ay + nz * az
                ds = [nx * p[0] + ny * p[1] + nz * p[2] - w for p in pts]
                if max(ds) > EPS and min(ds) < -EPS:
                    continue   # not a supporting plane
                if max(ds) > EPS:   # points on positive side -> flip outward
                    nx, ny, nz, w = -nx, -ny, -nz, -w
                key = (round(nx, 3), round(ny, 3), round(nz, 3), round(w, 1))
                if key in seen:
                    continue
                seen.add(key)
                onpl = [p for p in pts if abs(nx * p[0] + ny * p[1] + nz * p[2] - w) <= EPS]
                if len(onpl) < 3:
                    continue
                gx = sum(p[0] for p in onpl) / len(onpl)
                gy = sum(p[1] for p in onpl) / len(onpl)
                gz = sum(p[2] for p in onpl) / len(onpl)
                ux, uy, uz = onpl[0][0] - gx, onpl[0][1] - gy, onpl[0][2] - gz
                ul = math.sqrt(ux * ux + uy * uy + uz * uz) or 1.0
                ux, uy, uz = ux / ul, uy / ul, uz / ul
                vx2, vy2, vz2 = ny * uz - nz * uy, nz * ux - nx * uz, nx * uy - ny * ux
                def ang(p):
                    dx, dy, dz = p[0] - gx, p[1] - gy, p[2] - gz
                    return math.atan2(dx * vx2 + dy * vy2 + dz * vz2, dx * ux + dy * uy + dz * uz)
                faces.append(sorted(onpl, key=ang))
    return faces

polys = []
vols = 0
hulls = 0
for a in exports:
    if a.get("Type") != "BrushComponent" or a.get("Outer") not in bv_actors:
        continue
    P = a.get("Properties", {}) or {}
    L = P.get("RelativeLocation", {}) or {}
    S = P.get("RelativeScale3D", {}) or {}
    R = P.get("RelativeRotation", {}) or {}
    lx, ly, lz = L.get("X", 0.0), L.get("Y", 0.0), L.get("Z", 0.0)
    sx, sy, sz = S.get("X", 1.0), S.get("Y", 1.0), S.get("Z", 1.0)
    rp, ry, rr = R.get("Pitch", 0.0), R.get("Yaw", 0.0), R.get("Roll", 0.0)
    bs = resolve_ref(P.get("BrushBodySetup"), want_type="BodySetup")
    if not bs:
        continue
    ag = (bs.get("Properties") or {}).get("AggGeom") or {}
    used = False
    for ce in (ag.get("ConvexElems") or []):
        vs = ce.get("VertexData") or []
        pts = []
        ok = True
        for v in vs:
            x, y, z = float(v.get("X", 0)) * sx, float(v.get("Y", 0)) * sy, float(v.get("Z", 0)) * sz
            x, y, z = rot_pt(rp, ry, rr, x, y, z)
            x, y, z = x + lx, y + ly, z + lz
            if not (math.isfinite(x) and math.isfinite(y) and math.isfinite(z)):
                ok = False; break
            pts.append((x, y, z))
        if not ok or len(pts) < 4:
            continue
        fs = hull_faces(pts)
        if fs:
            polys.extend(fs)
            hulls += 1
            used = True
    if used:
        vols += 1
m("blocking volumes=%d hulls=%d faces=%d (from BAKED ConvexElems)" % (vols, hulls, len(polys)))
m("bodysetup resolution: by-index=%d unique-name-fallback=%d unresolved=%d"
  % (_resolve_stats["index"], _resolve_stats["fallback"], _resolve_stats["miss"]))

world = ue.load_map(PKG)
at = unreal.AssetToolsHelpers.get_asset_tools()
eas = ue.actors()
MAP_BASE = PKG.rsplit("/", 1)[1].replace("-", "_")
DIR = PKG.rsplit("/", 1)[0]
NAME = "SM_%s_BlockingVols" % MAP_BASE
FULL = DIR + "/" + NAME

if ue.assets.does_asset_exist(FULL):
    ue.assets.delete_asset(FULL)
sm = at.create_asset(NAME, DIR, unreal.StaticMesh, None)
desc = sm.create_static_mesh_description()
grp = desc.create_polygon_group()
ntris = 0
for poly in polys:
    vids = [desc.create_vertex() for _ in poly]
    for vid, p in zip(vids, poly):
        desc.set_vertex_position(vid, unreal.Vector(*p))
    for a2 in range(1, len(vids) - 1):
        for order in ((0, a2, a2 + 1), (0, a2 + 1, a2)):   # double-sided
            inst = [desc.create_vertex_instance(vids[o]) for o in order]
            desc.create_triangle(grp, inst)
            ntris += 1
sm.build_from_static_mesh_descriptions([desc])
bs2 = sm.get_editor_property("body_setup")
if bs2 is None:
    sm.set_editor_property("body_setup", unreal.BodySetup())
    bs2 = sm.get_editor_property("body_setup")
bs2.set_editor_property("collision_trace_flag", unreal.CollisionTraceFlag.CTF_USE_COMPLEX_AS_SIMPLE)
ue.assets.save_asset(FULL)
m("mesh rebuilt: %s tris=%d" % (FULL, ntris))

found = False
for a in eas.get_all_level_actors():
    if a.get_actor_label() == "COLLISION_BlockingVolumes":
        c = a.get_editor_property("static_mesh_component")
        c.set_editor_property("static_mesh", unreal.load_asset(FULL))
        found = True
m("actor repointed=%s" % found)
ok = ue.save_map(world, PKG)
m("save_map ok=%s" % ok)
m("done")
