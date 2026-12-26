"""import_baked_collision.py - EXTRACT the map's real baked collision instead of
regenerating it.

The cooked 4.15 pak carries the ACTUAL collision the author shipped:
  1. every BlockingVolume/brush BodySetup with its convex hulls (AggGeom
     ConvexElems, brush-local space) - the hand-placed collision that made
     custom-mesh areas (buildings, stairs surrounds) solid in the original;
  2. every static mesh package's authored BodySetup (hulls + trace flag).

The old approach re-generated collision (complex-as-simple trisoup from brush
polys) - a lossy approximation (step lips, NaN-prone, sweep cost).  This leg
imports the baked truth:
  A. rebuilds SM_<Map>_BlockingVols' BodySetup as TRUE simple collision from
     the dumped brush ConvexElems (world-transformed), trace flag default;
  B. applies authored hulls from the 4.15 dumppkg JSONs to recovered custom
     meshes that have them (mesh-local, no transform), switching those meshes
     off complex-as-simple to their authored behavior.  Meshes the author
     shipped with NO collision keep our CAS (safety-over-authenticity: the
     author's BVs are supposed to cover them, but CAS costs nothing and
     prevents void traps if BV coverage has gaps).

KConvexElem.VertexData is not script-exposed; struct import_text() is used.

env: MAPPORT_OUTPKG, MAPPORT_JSON (actor dump), MAPPORT_TRUTH_DIR (dumppkg
     JSONs from the source pak), MAPPORT_STATUS
"""
import unreal, os, json, math
import sys as _sys, os as _os
_f = globals().get('__file__') or ''
for _p in (_os.environ.get('MAPPORT_SCRIPTS') or _os.environ.get('MAPPORT_WORK', ''), _os.path.dirname(_os.path.abspath(_f)) if _f else '', _os.path.dirname(_os.path.dirname(_os.path.abspath(_f))) if _f else ''):
    if _p and _p not in _sys.path: _sys.path.insert(0, _p)
import ue_compat as ue

PKG = os.environ.get("MAPPORT_OUTPKG", "/Game/RecoveredMaps/FR-Horus_WIP03")
JSON_IN = os.environ.get("MAPPORT_JSON", (__import__("os").environ.get("MAPPORT_WORK") or "/path/to/work-mapport") + "/FR-Horus_WIP03-actors.json")
TRUTH = os.environ.get("MAPPORT_TRUTH_DIR", "")
SF = os.environ.get("MAPPORT_STATUS", (__import__("os").environ.get("MAPPORT_WORK") or "/path/to/work-mapport") + "/baked_collision.txt")
open(SF, "w").close()
def m(s):
    open(SF, "a").write(str(s) + "\n"); unreal.log("BAKC: " + str(s))

MAP_BASE = PKG.rsplit("/", 1)[1].replace("-", "_")
BV_MESH = PKG.rsplit("/", 1)[0] + "/SM_%s_BlockingVols" % MAP_BASE

exports = json.load(open(JSON_IN, encoding="utf-8"))

# ---- index exports ----------------------------------------------------------
by_name = {}
for e in exports:
    by_name.setdefault(e.get("Name"), []).append(e)

def finite(v):
    return all(math.isfinite(float(x)) for x in v)

def hull_txt(verts):
    vs = ",".join("(X=%.6f,Y=%.6f,Z=%.6f)" % (v[0], v[1], v[2]) for v in verts)
    return "(VertexData=(%s))" % vs

def make_convex(verts):
    k = unreal.KConvexElem()
    if not k.import_text(hull_txt(verts)):
        return None
    return k

# ---- A. baked brush hulls -> BlockingVols simple collision ------------------
# BrushComponent exports carry BrushBodySetup refs + the actor transform lives
# on the actor/component RelativeLocation (brush hull verts are actor-local).
brush_actors = {}   # actor name -> dict(loc, rot, scale, bodysetup_name)
for e in exports:
    if e.get("Type") != "BrushComponent":
        continue
    actor = e.get("Outer")
    p = e.get("Properties", {}) or {}
    bsref = (p.get("BrushBodySetup") or {}).get("ObjectName", "")
    bsname = bsref.split(".")[-1].rstrip("'") if bsref else None
    bspath = (p.get("BrushBodySetup") or {}).get("ObjectPath", "")
    loc = p.get("RelativeLocation", {}) or {}
    rot = p.get("RelativeRotation", {}) or {}
    scl = p.get("RelativeScale3D", {}) or {}
    brush_actors[actor] = dict(
        loc=(loc.get("X", 0.0), loc.get("Y", 0.0), loc.get("Z", 0.0)),
        rot=(rot.get("Pitch", 0.0), rot.get("Yaw", 0.0), rot.get("Roll", 0.0)),
        scl=(scl.get("X", 1.0), scl.get("Y", 1.0), scl.get("Z", 1.0)),
        bs=bsname, bspath=bspath)

# which brush actors are BLOCKING volumes? (skip trigger/post-process/etc.)
blocking = set()
for e in exports:
    if e.get("Type") == "BlockingVolume":
        blocking.add(e.get("Name"))

def rot_quat(pitch, yaw, roll):
    return unreal.Rotator(roll=roll, pitch=pitch, yaw=yaw).quaternion()

hulls = []
skipped = 0
for actor, info in brush_actors.items():
    if actor not in blocking or not info["bs"]:
        continue
    # BodySetup names COLLIDE across brushes: resolve by export index (dump is
    # in export order), never by first-name-match (phantom-hull bug).
    bs = None
    bp = info.get("bspath") or ""
    if "." in bp:
        try:
            idx = int(bp.rsplit(".", 1)[1])
        except ValueError:
            idx = -1
        if 0 <= idx < len(exports) and exports[idx].get("Name") == info["bs"] \
           and exports[idx].get("Type") == "BodySetup":
            bs = exports[idx]
    if bs is None:
        cands = [c for c in by_name.get(info["bs"], []) if c.get("Type") == "BodySetup"]
        bs = cands[0] if len(cands) == 1 else None
    if not bs:
        skipped += 1
        continue
    ag = ((bs.get("Properties") or {}).get("AggGeom") or {})
    q = rot_quat(*info["rot"])
    L = info["loc"]; S = info["scl"]
    for ce in (ag.get("ConvexElems") or []):
        verts = []
        ok = True
        for v in (ce.get("VertexData") or []):
            p0 = (float(v.get("X", 0)) * S[0], float(v.get("Y", 0)) * S[1], float(v.get("Z", 0)) * S[2])
            if not finite(p0):
                ok = False; break
            wv = q.rotate_vector(unreal.Vector(*p0))
            verts.append((wv.x + L[0], wv.y + L[1], wv.z + L[2]))
        if ok and len(verts) >= 4:
            hulls.append(verts)
        else:
            skipped += 1
m("baked BlockingVolume hulls extracted=%d skipped=%d (blocking actors=%d)"
  % (len(hulls), skipped, len(blocking)))

sm = ue.assets.load_asset(BV_MESH)
if sm is None:
    m("WARN no BlockingVols mesh %s - skipping part A" % BV_MESH)
else:
    bs = sm.get_editor_property("body_setup")
    if bs is None:
        sm.set_editor_property("body_setup", unreal.BodySetup())
        bs = sm.get_editor_property("body_setup")
    agg = unreal.KAggregateGeom()
    elems = []
    for verts in hulls:
        k = make_convex(verts)
        if k:
            elems.append(k)
    agg.set_editor_property("convex_elems", elems)
    bs.set_editor_property("agg_geom", agg)
    # authored behavior: simple hulls for sweeps; keep complex available
    bs.set_editor_property("collision_trace_flag", unreal.CollisionTraceFlag.CTF_USE_DEFAULT)
    ue.assets.save_asset(BV_MESH)
    m("A: %s now has %d TRUE simple convex hulls (flag=UseDefault, was CAS trisoup)"
      % (BV_MESH, len(elems)))

# ---- B. authored mesh hulls from the source pak -----------------------------
applied = 0
if TRUTH and os.path.isdir(TRUTH):
    for f in sorted(os.listdir(TRUTH)):
        if not f.endswith(".json"):
            continue
        try:
            d = json.load(open(os.path.join(TRUTH, f)))
        except Exception:
            continue
        target = None
        conv = []
        flag = None
        for e in d:
            if e.get("Type") == "StaticMesh":
                pass
            if e.get("Type") == "BodySetup":
                p = e.get("Properties", {}) or {}
                flag = p.get("CollisionTraceFlag")
                ag = p.get("AggGeom", {}) or {}
                for ce in (ag.get("ConvexElems") or []):
                    verts = [(float(v.get("X", 0)), float(v.get("Y", 0)), float(v.get("Z", 0)))
                             for v in (ce.get("VertexData") or [])]
                    if len(verts) >= 4 and all(finite(v) for v in verts):
                        conv.append(verts)
        if not conv:
            continue
        # dumppkg filenames are the /Game-relative path with '/' -> '_', which
        # is ambiguous to reverse (asset names contain underscores). Try the
        # known layout splits until one resolves to a StaticMesh in the tree.
        rel = f[:-5]
        trials = []
        trials.append("/Game/" + rel.replace("_", "/"))
        if "_Meshes_" in rel:
            pre, post = rel.split("_Meshes_", 1)
            trials.append("/Game/" + pre.replace("_", "/") + "/Meshes/" + post)
        if rel.startswith("Substance_"):
            trials.append("/Game/Substance/" + rel[len("Substance_"):].replace("_", "/"))
            trials.append("/Game/Substance/" + rel[len("Substance_"):])
        if rel.startswith("CustomContent_Meshes_"):
            trials.append("/Game/CustomContent/Meshes/" + rel[len("CustomContent_Meshes_"):])
        if rel.startswith("RestrictedAssets_Sand_Meshes_"):
            trials.append("/Game/RestrictedAssets/Sand/Meshes/" + rel[len("RestrictedAssets_Sand_Meshes_"):])
        tgt = None
        for t in trials:
            if ue.asset_exists(t):
                a = ue.assets.load_asset(t)
                if isinstance(a, unreal.StaticMesh):
                    tgt = t
                    break
        if not tgt:
            continue
        smx = ue.assets.load_asset(tgt)
        bsx = smx.get_editor_property("body_setup")
        if bsx is None:
            smx.set_editor_property("body_setup", unreal.BodySetup())
            bsx = smx.get_editor_property("body_setup")
        agg = unreal.KAggregateGeom()
        elems = [make_convex(v) for v in conv]
        elems = [e2 for e2 in elems if e2]
        if not elems:
            continue
        agg.set_editor_property("convex_elems", elems)
        bsx.set_editor_property("agg_geom", agg)
        bsx.set_editor_property("collision_trace_flag", unreal.CollisionTraceFlag.CTF_USE_DEFAULT)
        ue.assets.save_asset(tgt)
        applied += 1
        m("B: %s <- %d authored hulls (flag=UseDefault, source-pak truth)" % (tgt, len(elems)))
m("authored-hull meshes applied=%d" % applied)
m("done")
