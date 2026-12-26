"""RESULT (2026-12-26, do not try again without a second proof): counted over 64 maps, the records say NONE for 213 meshes with 2958
placements, and those include walls, pillars, towers, houses, temples, rails and panels (SM_Castle_Pillar01, SM_Temple1, House_02,
SM_Chill_Castle_Tower_03, SM_LI_TechWallA); so "no shape in the community record" does not prove "no collision in the original". The rule
stays unmerged and OFF; it needs a second proof (e.g. the same mesh has shapes in a stock original).

mesh_records.py - what the AUTHOR-ERA copies of a stock mesh say about its collision (pure Python, no Unreal).

The community packs carry their own copy of some base-game meshes (bundle/meshes/<Mesh>.json, key "collision": the BodySetup).  A copy
with no simple shape (AggGeom) and no trace flag gave pawns nothing to hit in the original game.  collision_localize.py uses that:

  NONE     every record has no simple shape and no trace flag  -> the component gets no pawn collision, no complex-as-simple copy is made
  SOME     at least one record has a shape or a trace flag      -> as before (copy)
  UNKNOWN  no record                                            -> as before (copy); a GRASS-UNKNOWN line counts them

The author's own setting on the component beats the records (author_collision_actors), and a mesh an author path node stands on is
never changed (node_stands_on).  Index file: JSON {"<MeshName>": [<collision record>, ...]} written by build_index()."""
import glob, json, os

def has_shape(rec):
    ag = (rec or {}).get("AggGeom") or {}
    return any(len(ag.get(k) or []) for k in ("ConvexElems", "BoxElems", "SphereElems", "SphylElems", "TaperedCapsuleElems"))

def has_trace_flag(rec):
    f = str((rec or {}).get("CollisionTraceFlag") or "None")
    return f not in ("None", "", "CTF_UseDefault", "ECollisionTraceFlag::CTF_UseDefault")

def verdict(records):
    if not records: return "UNKNOWN"
    return "SOME" if any(has_shape(r) or has_trace_flag(r) for r in records) else "NONE"

def build_index(bundle_root, out=None, names=None):
    """bundle_root/<Map>/bundle/meshes/<Mesh>.json (all maps) -> index; names (optional) limits the meshes."""
    idx = {}
    for f in glob.glob(os.path.join(bundle_root, "*", "bundle", "meshes", "*.json")):
        n = os.path.basename(f)[:-5]
        if names and n not in names: continue
        try: c = json.load(open(f)).get("collision")
        except Exception: continue
        if isinstance(c, dict):       # only what the verdict reads: a record is a few bytes, the whole index a few hundred KB
            r = {}
            if has_shape(c): r["AggGeom"] = {"ConvexElems": [1]}
            if has_trace_flag(c): r["CollisionTraceFlag"] = str(c.get("CollisionTraceFlag"))
            idx.setdefault(n, []).append(r)
    if out: json.dump(idx, open(out, "w"))
    return idx

def author_collision_actors(actors):
    """Names of the StaticMeshActors whose own StaticMeshComponent carries a collision setting in the author's dump (CollisionEnabled,
    BodyInstance, any Collision*/Block* property): the author decided, the mesh records do not override him.  actors = the dump list."""
    own = set()
    for e in actors or []:
        if e.get("Type") != "StaticMeshComponent": continue
        p = e.get("Properties") or {}
        if any(k == "BodyInstance" or k.startswith("Collision") or k.startswith("bGenerateOverlap") for k in p): own.add(e.get("Outer"))
    return own

def node_stands_on(bounds, nodes, pad_xy=100.0, below=80.0, above=120.0):
    """bounds = (minx,miny,minz,maxx,maxy,maxz) of the actor; nodes = [(x,y,z)] of the author's path nodes: True if one stands on or in it."""
    x0, y0, z0, x1, y1, z1 = bounds
    return any(x0 - pad_xy <= x <= x1 + pad_xy and y0 - pad_xy <= y <= y1 + pad_xy and z0 - below <= z <= z1 + above for x, y, z in nodes)
