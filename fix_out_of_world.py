"""Out-of-world fix for reconstructed maps (headless editor leg).

Reconstructed BSP hulls include sub-floor slabs a player can land on after
slipping through a seam ("phantom basement"), and the reconstruction loses the
sealed-BSP guarantee the original had. Fix, generic:
  1. rebuild the world-BSP collision StaticMesh EXCLUDING polys entirely below
     MAPPORT_WORLD_MIN_Z (removes phantom floors + their navmesh tiles; walls
     spanning the cutoff are kept)
  2. set WorldSettings KillZ = MAPPORT_KILL_Z so any remaining seam-fall is a
     normal out-of-world death+respawn

env: MAPPORT_OUTPKG, MAPPORT_JSON, MAPPORT_WORLD_MIN_Z, MAPPORT_KILL_Z, MAPPORT_STATUS
"""
import unreal, os, json, math
import sys as _sys, os as _os
_f = globals().get('__file__') or ''
for _p in (_os.environ.get('MAPPORT_SCRIPTS') or _os.environ.get('MAPPORT_WORK', ''), _os.path.dirname(_os.path.abspath(_f)) if _f else '', _os.path.dirname(_os.path.dirname(_os.path.abspath(_f))) if _f else ''):
    if _p and _p not in _sys.path: _sys.path.insert(0, _p)
import ue_compat as ue

def _finite_xyz(v):
    try:
        return math.isfinite(float(v[0])) and math.isfinite(float(v[1])) and math.isfinite(float(v[2]))
    except Exception:
        return False

PKG = os.environ.get("MAPPORT_OUTPKG", "/Game/RecoveredMaps/FR-Morbias")
JSON_IN = os.environ["MAPPORT_JSON"]
# MIN_Z / KILL_Z are DYNAMIC by default (computed below from the map's own
# geometry) so multi-level maps whose floors sit below z=0 are not (a) stripped
# of their lower BSP collision nor (b) placed below a z=0 kill plane -> the
# "died walking on a lower floor" bug.  Explicit env values still win (e.g. a
# space arena that needs a phantom-floor cull can set MAPPORT_WORLD_MIN_Z).
_min_z_env = os.environ.get("MAPPORT_WORLD_MIN_Z")
_kill_z_env = os.environ.get("MAPPORT_KILL_Z")
MIN_Z = float(_min_z_env) if _min_z_env not in (None, "") else None
KILL_Z = float(_kill_z_env) if _kill_z_env not in (None, "") else None
SF = os.environ.get("MAPPORT_STATUS", (__import__("os").environ.get("MAPPORT_WORK") or "/path/to/work-mapport") + "/fix_oow_status.txt")
COLL_DIR = PKG.rsplit("/", 1)[0]
MESH_NAME = "SM_%s_Collision" % PKG.rsplit("/", 1)[1].replace("-", "_")
open(SF, "w").close()
def m(s):
    with open(SF, "a") as f:
        f.write(str(s) + "\n"); f.flush()
    unreal.log("OOWFIX: " + str(s))

# --- collect world-model polys from the dump (same walk as import_map2) ---
exports = json.load(open(JSON_IN, encoding="utf-8"))
world_model = None
for e in exports:
    if e.get("Type") == "Model" and (e.get("VertexBuffer") or {}).get("Vertices"):
        if world_model is None or len(e["VertexBuffer"]["Vertices"]) > len(world_model["VertexBuffer"]["Vertices"]):
            world_model = e
# a map built from meshes and landscape only has no BSP polygon at all (FR-Platforms 2026-12-25; same class as FR-MoonPatrol in
# rebuild_bsp_textured.py): there is no BSP collision to rebuild, the kill height still has to be set.  A dump without ANY
# Model is not such a map but a broken dump.
if not world_model and not any(e.get("Type") == "Model" for e in exports):
    raise RuntimeError("no Model export in the dump: not a level dump")
verts = world_model["VertexBuffer"]["Vertices"] if world_model else []
bsp_min_z = min((v["Position"]["Z"] for v in verts), default=0.0)
if not world_model: m("NO-BSP: the source has no BSP polygon; no BSP collision to rebuild")
# dynamic default: keep ALL real BSP (only ever drop polys below the lowest BSP
# vertex, i.e. nothing) unless an explicit MIN_Z was given
if MIN_Z is None:
    MIN_Z = bsp_min_z - 100.0
m("bsp_min_z=%.0f  effective MIN_Z=%.0f (%s)"
  % (bsp_min_z, MIN_Z, "env" if _min_z_env else "dynamic"))
off = 0
polys, dropped = [], 0
for nd in (world_model["Nodes"] if world_model else []):
    n = nd["NumVertices"]
    if n >= 3:
        poly = [(verts[off + i]["Position"]["X"], verts[off + i]["Position"]["Y"],
                 verts[off + i]["Position"]["Z"]) for i in range(n)]
        if max(p[2] for p in poly) < MIN_Z:
            dropped += 1        # entirely below the playable world
        else:
            polys.append(poly)
    off += n
m("world model polys=%d dropped-below-z%d=%d" % (len(polys) + dropped, int(MIN_Z), dropped))

# --- rebuild the collision mesh asset in place (actor references keep working) ---
world = ue.load_map(PKG)
at = unreal.AssetToolsHelpers.get_asset_tools()
full = COLL_DIR + "/" + MESH_NAME

def build_sm_from_tris(tri_polys, asset_name):
    if ue.asset_exists(COLL_DIR + "/" + asset_name):
        ue.assets.delete_asset(COLL_DIR + "/" + asset_name)
    sm = at.create_asset(asset_name, COLL_DIR, unreal.StaticMesh, None)
    desc = sm.create_static_mesh_description()
    grp = desc.create_polygon_group()
    ntris = 0
    for poly in tri_polys:
        if not all(_finite_xyz(v) for v in poly):
            continue    # drop NaN/inf polys -> keep serialized Bounds finite
        vids = []
        for (x, y, z) in poly:
            vid = desc.create_vertex()
            desc.set_vertex_position(vid, unreal.Vector(x, y, z))
            vids.append(vid)
        for k in range(1, len(vids) - 1):
            tri = []
            for vid in (vids[0], vids[k], vids[k + 1]):
                vi = desc.create_vertex_instance(vid)
                try:
                    desc.set_vertex_instance_uv(vi, unreal.Vector2D(0.0, 0.0), 0)
                except Exception:
                    pass
                tri.append(vi)
            desc.create_triangle(grp, tri)
            ntris += 1
    sm.build_from_static_mesh_descriptions([desc])
    bs = sm.get_editor_property("body_setup")
    if bs is None:
        sm.set_editor_property("body_setup", unreal.BodySetup())
        bs = sm.get_editor_property("body_setup")
    bs.set_editor_property("collision_trace_flag", unreal.CollisionTraceFlag.CTF_USE_COMPLEX_AS_SIMPLE)
    ue.assets.save_asset(COLL_DIR + "/" + asset_name)
    return sm, ntris

sm = None
if polys:
    sm, ntris = build_sm_from_tris(polys, MESH_NAME)
    m("rebuilt %s tris=%d" % (MESH_NAME, ntris))

# re-point the collision actor's component at the rebuilt asset (delete_asset
# cleared the old reference) and restore its floor-material override
eas = ue.actors()
mat = unreal.load_asset(os.environ.get(
    "MAPPORT_BSP_MATERIAL",
    "/Game/RestrictedAssets/Environments/Liandri/Materials/RK/M_Grey_Floor2"))
for a in eas.get_all_level_actors():
    if a.get_actor_label() == "COLLISION_WorldBSP" and sm:
        for c in a.get_components_by_class(unreal.StaticMeshComponent):
            c.set_static_mesh(sm)
            if mat:
                c.set_material(0, mat)
            m("collision actor re-pointed at rebuilt mesh (+material)")
    elif a.get_actor_label() == "COLLISION_BlockingVolumes":
        # invisible boundary mesh must not generate navmesh tiles (bots would
        # path onto invisible geometry / phantom floors)
        for c in a.get_components_by_class(unreal.StaticMeshComponent):
            try:
                c.set_editor_property("can_ever_affect_navigation", False)
                m("nav generation disabled on COLLISION_BlockingVolumes")
            except Exception as ex:
                m("nav-off failed on blocking vols: %r" % ex)

# --- KillZ ---
ws = None
try:
    ws = ue.editor_world().get_world_settings()
except Exception as ex:
    m("get_world_settings() unavailable: %r" % ex)
if ws is None:
    for a in unreal.EditorLevelLibrary.get_all_level_actors_of_class(unreal.WorldSettings) or []:
        ws = a
if ws is None:
    try:
        ws = unreal.load_object(None, "%s.%s:PersistentLevel.WorldSettings" % (PKG, PKG.rsplit("/", 1)[1]))
    except Exception:
        pass
if KILL_Z is None:
    # below the LOWEST reachable floor: min of BSP verts AND every placed
    # static-mesh actor (UT4 floors are frequently static meshes below z=0)
    sm_min_z = bsp_min_z
    try:
        for a in ue.actors().get_all_level_actors():
            for c in a.get_components_by_class(unreal.StaticMeshComponent):
                if c.get_editor_property("static_mesh"):
                    z = c.get_world_location().z
                    if z < sm_min_z:
                        sm_min_z = z
    except Exception as ex:
        m("static-mesh z scan failed: %r" % ex)
    KILL_Z = sm_min_z - 1000.0
    m("dynamic KillZ: lowest geometry z=%.0f -> KillZ=%.0f" % (sm_min_z, KILL_Z))
if ws:
    try:
        ws.set_editor_property("kill_z", KILL_Z)
        m("KillZ set to %.0f on %s" % (KILL_Z, ws.get_name()))
    except Exception as ex:
        m("kill_z set failed %r" % ex)
else:
    m("WorldSettings NOT FOUND - KillZ not set")

ok = ue.save_map(world, PKG)
m("save_map ok=%s" % ok)
m("done")
