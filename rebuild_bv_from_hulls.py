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
for _p in (_os.environ.get('MAPPORT_SCRIPTS') or _os.environ.get('MAPPORT_WORK', ''), _os.path.dirname(_os.path.abspath(_f)) if _f else '', _os.path.dirname(_os.path.dirname(_os.path.abspath(_f))) if _f else ''):
    if _p and _p not in _sys.path: _sys.path.insert(0, _p)
import ue_compat as ue

PKG = os.environ.get("MAPPORT_OUTPKG", "/Game/RecoveredMaps/FR-Horus_WIP03")
JSON_IN = os.environ.get("MAPPORT_JSON", (__import__("os").environ.get("MAPPORT_WORK") or "/path/to/work-mapport") + "/FR-Horus_WIP03-actors.json")
SF = os.environ.get("MAPPORT_STATUS", (__import__("os").environ.get("MAPPORT_WORK") or "/path/to/work-mapport") + "/rebuild_bv.txt")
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

# Face extraction = hull_geom.hull_faces (incremental, checked), as faithful_restore.py.  The O(n^4) triple test that
# lived here ran 15 h without an end on FR-Downtown-v02 (one 1238-vertex hull: 4e11 plane tests).
import hull_geom
HULL_STATS = {}
def hull_faces(pts):
    return [poly for _nrm, poly in hull_geom.hull_faces(pts, stats=HULL_STATS)]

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
    elems = []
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
        elems.append(pts)
    redundant = set(hull_geom.redundant_hulls(elems, stats=HULL_STATS))      # within 32 uu of a larger hull of the same volume (see hull_geom)
    HULL_STATS["redundant_dropped"] = HULL_STATS.get("redundant_dropped", 0) + len(redundant)
    for ei, pts in enumerate(elems):
        if ei in redundant:
            continue
        fs = hull_faces(pts)
        if fs:
            polys.extend(fs)
            hulls += 1
            used = True
    if used:
        vols += 1
m("blocking volumes=%d hulls=%d faces=%d (from BAKED ConvexElems)" % (vols, hulls, len(polys)))
m("hull extraction: %s" % HULL_STATS)
if HULL_STATS.get("failed"):
    m("BVHULL-CHECK FAIL %d blocking hull(s) gave no faces: their collision is missing" % HULL_STATS["failed"])
m("bodysetup resolution: by-index=%d unique-name-fallback=%d unresolved=%d"
  % (_resolve_stats["index"], _resolve_stats["fallback"], _resolve_stats["miss"]))

world = ue.load_map(PKG)
at = unreal.AssetToolsHelpers.get_asset_tools()
eas = ue.actors()
MAP_BASE = PKG.rsplit("/", 1)[1].replace("-", "_")
DIR = PKG.rsplit("/", 1)[0]
NAME = "SM_%s_BlockingVols" % MAP_BASE
FULL = DIR + "/" + NAME

if ue.asset_exists(FULL):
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
