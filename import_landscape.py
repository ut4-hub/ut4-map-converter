"""import_landscape.py - rebuild the map's LANDSCAPE (terrain) as a walkable
static mesh.

Community maps use a Landscape actor for their ground (FR-Horus: 54 components
of sand dunes covering the whole footprint).  The reconstruction pipeline
skipped Landscape entirely -> no render, no collision: players fall straight
through "where the sand should be", and the collision grid QA saw NOTHING
there (no complex hit -> no see-vs-sweep comparison), which is how it shipped.

Input: MAPPORT_LANDJSON produced by the dumper's `landheights` mode - true
per-component 16-bit height grids decoded from the cooked pak's heightmap
textures + the landscape root transform.  World z = (h-32768)/128*scaleZ+locZ
(LandscapeDataAccess convention).

Builds ONE static mesh (all components welded into a shared vertex grid so
there are no seams or T-junctions), CTF_UseComplexAsSimple (heightfield
trimesh = both render and pawn floor), sand-textured via an instance of the
generated PBR parent (ships in the map pak - never touches base-pak assets).

env: MAPPORT_OUTPKG, MAPPORT_LANDJSON, MAPPORT_STATUS,
     MAPPORT_SAND_TEXTURE (default Tuba T_Sand_01_D),
     MAPPORT_SAND_NORMAL  (default Tuba T_Sand_01Tile_N)
"""
import unreal, os, json, math
import sys as _sys, os as _os
_f = globals().get('__file__') or ''
for _p in (_os.environ.get('MAPPORT_WORK', ''), _os.path.dirname(_os.path.abspath(_f)) if _f else '', _os.path.dirname(_os.path.dirname(_os.path.abspath(_f))) if _f else ''):
    if _p and _p not in _sys.path: _sys.path.insert(0, _p)
import ue_compat as ue

PKG = os.environ.get("MAPPORT_OUTPKG", "/Game/RecoveredMaps/FR-Horus_WIP03")
LJ = os.environ.get("MAPPORT_LANDJSON", "/mnt/vms/work-mapport/FR-Horus_WIP03-landheights.json")
SF = os.environ.get("MAPPORT_STATUS", "/mnt/vms/work-mapport/import_landscape.txt")
SAND_D = os.environ.get("MAPPORT_SAND_TEXTURE", "/Game/RestrictedAssets/Environments/Tuba/Textures/T_Sand_01_D")
SAND_N = os.environ.get("MAPPORT_SAND_NORMAL", "/Game/RestrictedAssets/Environments/Tuba/Textures/T_Sand_01Tile_N")
open(SF, "w").close()
def m(s):
    open(SF, "a").write(str(s) + "\n"); unreal.log("LAND: " + str(s))

if not os.path.exists(LJ):
    m("no landheights json (%s) - map has no landscape; done" % LJ)
    m("done")
    raise SystemExit

d = json.load(open(LJ))
loc = d["rootLoc"]; scl = d["rootScale"]; comps = d["comps"]
m("landscape comps=%d rootLoc=%s rootScale=%s" % (len(comps), loc, scl))

# ---- weld all components into one global vertex grid ------------------------
# key: (gx, gy) in quad coordinates -> world z  (shared edges overwrite equal)
zmap = {}
for c in comps:
    bx, by, size = c["bx"], c["by"], c["size"]
    H = c["heights"]
    for y in range(size + 1):
        for x in range(size + 1):
            h = H[y][x]
            wz = (h - 32768) / 128.0 * scl[2] + loc[2]
            if math.isfinite(wz):
                zmap[(bx + x, by + y)] = wz
m("welded grid verts=%d" % len(zmap))

MAP_BASE = PKG.rsplit("/", 1)[1].replace("-", "_")
DIR = PKG.rsplit("/", 1)[0]
MESH = "SM_%s_Landscape" % MAP_BASE
FULL = DIR + "/" + MESH

world = ue.load_map(PKG)
at = unreal.AssetToolsHelpers.get_asset_tools()
eas = ue.actors()

if ue.assets.does_asset_exist(FULL):
    ue.assets.delete_asset(FULL)
sm = at.create_asset(MESH, DIR, unreal.StaticMesh, None)
desc = sm.create_static_mesh_description()
grp = desc.create_polygon_group()

vid_of = {}
def vid(gx, gy):
    k = (gx, gy)
    v = vid_of.get(k)
    if v is None:
        v = desc.create_vertex()
        wx = loc[0] + gx * scl[0]
        wy = loc[1] + gy * scl[1]
        desc.set_vertex_position(v, unreal.Vector(wx, wy, zmap[k]))
        vid_of[k] = v
    return v

UVS = 1.0 / 1024.0   # world-space tiling
ntris = 0
for c in comps:
    bx, by, size = c["bx"], c["by"], c["size"]
    for y in range(size):
        for x in range(size):
            g = [(bx + x, by + y), (bx + x + 1, by + y),
                 (bx + x + 1, by + y + 1), (bx + x, by + y + 1)]
            if any(k not in zmap for k in g):
                continue
            corners = {k: vid(*k) for k in g}
            # double-sided (matches the proven BSP-shell approach: source
            # winding is untrustworthy; coplanar reversed copies cannot
            # z-fight - culling picks exactly one per side)
            tris = (
                (g[0], g[3], g[1]), (g[1], g[3], g[2]),
                (g[0], g[1], g[3]), (g[1], g[2], g[3]),
            )
            for tri in tris:
                inst = []
                for k in tri:
                    vi = desc.create_vertex_instance(corners[k])
                    wx = loc[0] + k[0] * scl[0]; wy = loc[1] + k[1] * scl[1]
                    try:
                        desc.set_vertex_instance_uv(vi, unreal.Vector2D(wx * UVS, wy * UVS), 0)
                    except Exception:
                        pass
                    inst.append(vi)
                desc.create_triangle(grp, inst)
                ntris += 1
sm.build_from_static_mesh_descriptions([desc])
bs = sm.get_editor_property("body_setup")
if bs is None:
    sm.set_editor_property("body_setup", unreal.BodySetup())
    bs = sm.get_editor_property("body_setup")
bs.set_editor_property("collision_trace_flag", unreal.CollisionTraceFlag.CTF_USE_COMPLEX_AS_SIMPLE)
ue.assets.save_asset(FULL)
m("mesh %s tris=%d verts=%d" % (FULL, ntris, len(vid_of)))

# ---- sand material (map-pak-shipping MI of the PBR parent) ------------------
MAT = DIR + "/MI_%s_Sand" % MAP_BASE
mel = unreal.MaterialEditingLibrary
if not ue.assets.does_asset_exist(MAT):
    parent = None
    PBR = DIR + "/M_RecoveredPBR"
    if ue.assets.does_asset_exist(PBR):
        parent = unreal.load_asset(PBR)
    mic = at.create_asset(MAT.rsplit("/", 1)[1], DIR, unreal.MaterialInstanceConstant,
                          unreal.MaterialInstanceConstantFactoryNew())
    if parent:
        mel.set_material_instance_parent(mic, parent)
        td = unreal.load_asset(SAND_D)
        tn = unreal.load_asset(SAND_N)
        if td:
            mel.set_material_instance_texture_parameter_value(mic, "BaseColor", td)
        if tn:
            mel.set_material_instance_texture_parameter_value(mic, "Normal", tn)
        m("sand MI %s base=%s(%s) normal=%s(%s)" % (MAT, SAND_D, td is not None, SAND_N, tn is not None))
    ue.assets.save_asset(MAT)
mat = unreal.load_asset(MAT)

# ---- spawn/replace the actor ------------------------------------------------
for a in list(eas.get_all_level_actors()):
    if a.get_actor_label() == "COLLISION_Landscape":
        eas.destroy_actor(a)
a = eas.spawn_actor_from_class(unreal.StaticMeshActor, unreal.Vector(0, 0, 0), unreal.Rotator(0, 0, 0))
a.set_actor_label("COLLISION_Landscape")
a.set_mobility(unreal.ComponentMobility.STATIC)
c = a.get_editor_property("static_mesh_component")
c.set_editor_property("static_mesh", unreal.load_asset(FULL))
if mat:
    c.set_material(0, mat)
try:
    c.set_editor_property("collision_enabled", unreal.CollisionEnabled.QUERY_AND_PHYSICS)
    c.set_collision_profile_name("BlockAll")
except Exception:
    pass
ok = ue.save_map(world, PKG)
m("actor COLLISION_Landscape spawned; save_map ok=%s" % ok)
m("done")
