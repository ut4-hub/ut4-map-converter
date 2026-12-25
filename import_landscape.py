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

Each component stands under its OWN Landscape actor's root transform (location,
rotation, scale; class default scale 128,128,256 when the root has none), read
from the level dump MAPPORT_JSON through landscape_xform.py; the landheights
root is only the fallback (LANDSCAPE-CHECK FAIL then).  Verdict line:
LANDSCAPE-CHECK OK|FAIL|INFO.  MAPPORT_LAND_ONE_ROOT=1 = the old single root.

Builds ONE static mesh PER LANDSCAPE ACTOR (its components welded into a shared
vertex grid so there are no seams or T-junctions), CTF_UseComplexAsSimple (heightfield
trimesh = both render and pawn floor), sand-textured via an instance of the
generated PBR parent (ships in the map pak - never touches base-pak assets).

env: MAPPORT_OUTPKG, MAPPORT_LANDJSON, MAPPORT_JSON, MAPPORT_STATUS,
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
comps = d["comps"]
loc = d.get("rootLoc") or [0.0, 0.0, 0.0]; scl = d.get("rootScale") or [100.0, 100.0, 100.0]
m("landscape comps=%d landheights rootLoc=%s rootScale=%s" % (len(comps), loc, scl))

# ---- where each component stands: its OWN actor's root transform, from the level dump ------------------------
# (HANDOFF "landscape root transform lost": the landheights json has one root for the whole map, no rotation, and
# scale 100 where the root has the class default 128,128,256.)  groups = [(actor name, transform, [(rel, comp)])]
import landscape_xform as lx
verdict = None
groups = []
DJ = os.environ.get("MAPPORT_JSON", "")
OLD_XF = (tuple(float(v) for v in loc), (0.0, 0.0, 0.0, 1.0), tuple(float(v) for v in scl))
if os.environ.get("MAPPORT_LAND_ONE_ROOT", "0") == "1":
    verdict = "LANDSCAPE-CHECK INFO MAPPORT_LAND_ONE_ROOT=1: every component under the landheights root (old behaviour)"
elif not (DJ and os.path.exists(DJ)):
    verdict = "LANDSCAPE-CHECK FAIL no level dump (MAPPORT_JSON): every component under the landheights root, transform unverified"
else:
    acts = lx.landscape_actors(json.load(open(DJ, encoding="utf-8")))
    placed, unmatched = lx.assign(comps, acts)
    for ai, act in enumerate(acts):
        mine = [(placed[i][1]["rel"], c) for i, c in enumerate(comps) if placed[i] is not None and placed[i][0] == ai]
        if not mine:
            continue
        groups.append((act["name"], act["xf"], mine))
        t, q, s = act["xf"]
        m("LANDSCAPE %s comps=%d loc=(%.1f,%.1f,%.1f) rot(pitch,yaw,roll)=(%.4f,%.4f,%.4f) scale=(%g,%g,%g)%s%s" % (
            act["name"], len(mine), t[0], t[1], t[2], act["rot"][0], act["rot"][1], act["rot"][2], s[0], s[1], s[2],
            " [class default: root has no RelativeScale3D]" if act["scale_defaulted"] else "",
            "" if act["has_root"] else " [NO ROOT COMPONENT IN THE DUMP]"))
    if unmatched:
        # a height grid that is no LandscapeComponent of the dump: kept under the landheights root, and said so
        groups.append(("unmatched", OLD_XF, [((float(comps[i]["bx"]), float(comps[i]["by"]), 0.0), comps[i]) for i in unmatched]))
        verdict = "LANDSCAPE-CHECK FAIL %d of %d height grids belong to no LandscapeComponent of the dump (placed under the landheights root)" % (len(unmatched), len(comps))
    elif any(not a["has_root"] for a in acts if a["comps"]):
        verdict = "LANDSCAPE-CHECK FAIL a Landscape actor has no root component in the dump (identity transform used)"
    else:
        verdict = "LANDSCAPE-CHECK OK actors=%d comps=%d transform=per actor from the dump" % (len(groups), len(comps))
if not groups:
    groups = [("landheights-root", OLD_XF, [((float(c["bx"]), float(c["by"]), 0.0), c) for c in comps])]

MAP_BASE = PKG.rsplit("/", 1)[1].replace("-", "_")
DIR = PKG.rsplit("/", 1)[0]
world = ue.load_map(PKG)
at = unreal.AssetToolsHelpers.get_asset_tools()
eas = ue.actors()
UVS = 1.0 / 1024.0   # world-space tiling

def build_mesh(MESH, xf, mine):
    """one static mesh for one Landscape actor: its components welded into a shared vertex grid (no seams or
    T-junctions), vertices in WORLD space (the actor is spawned at the origin)"""
    FULL = DIR + "/" + MESH
    zmap = {}                                 # (gx, gy) in the actor's quad coordinates -> 16-bit height
    for rel, c in mine:
        bx, by, size = int(round(rel[0])), int(round(rel[1])), c["size"]
        H = c["heights"]
        for y in range(size + 1):
            for x in range(size + 1):
                zmap[(bx + x, by + y)] = H[y][x]
    if ue.asset_exists(FULL):
        ue.assets.delete_asset(FULL)
    sm = at.create_asset(MESH, DIR, unreal.StaticMesh, None)
    desc = sm.create_static_mesh_description()
    grp = desc.create_polygon_group()
    vid_of = {}; pos_of = {}
    lo = [1e30] * 3; hi = [-1e30] * 3
    def vid(k):
        v = vid_of.get(k)
        if v is None:
            v = desc.create_vertex()
            p = lx.world_point(xf, k[0], k[1], zmap[k])
            desc.set_vertex_position(v, unreal.Vector(p[0], p[1], p[2]))
            vid_of[k] = v; pos_of[k] = p
            for i in range(3):
                lo[i] = min(lo[i], p[i]); hi[i] = max(hi[i], p[i])
        return v
    ntris = 0
    for rel, c in mine:
        bx, by, size = int(round(rel[0])), int(round(rel[1])), c["size"]
        for y in range(size):
            for x in range(size):
                g = [(bx + x, by + y), (bx + x + 1, by + y),
                     (bx + x + 1, by + y + 1), (bx + x, by + y + 1)]
                corners = {k: vid(k) for k in g}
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
                        try:
                            desc.set_vertex_instance_uv(vi, unreal.Vector2D(pos_of[k][0] * UVS, pos_of[k][1] * UVS), 0)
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
    m("mesh %s tris=%d verts=%d world (%.0f,%.0f,%.0f)..(%.0f,%.0f,%.0f)" % (FULL, ntris, len(vid_of), lo[0], lo[1], lo[2], hi[0], hi[1], hi[2]))
    return FULL

# one mesh per Landscape actor: SM_<Map>_Landscape, SM_<Map>_Landscape_2, ...  (the first keeps the old name)
built = []
for gi, (gname, xf, mine) in enumerate(groups):
    MESH = "SM_%s_Landscape" % MAP_BASE + ("" if gi == 0 else "_%d" % (gi + 1))
    built.append((gname, build_mesh(MESH, xf, mine)))
k = len(groups) + 1
while ue.asset_exists(DIR + "/SM_%s_Landscape_%d" % (MAP_BASE, k)):       # left over from a build with more actors
    ue.assets.delete_asset(DIR + "/SM_%s_Landscape_%d" % (MAP_BASE, k)); k += 1

# ---- sand material (map-pak-shipping MI of the PBR parent) ------------------
MAT = DIR + "/MI_%s_Sand" % MAP_BASE
mel = unreal.MaterialEditingLibrary
if not ue.asset_exists(MAT):
    parent = None
    PBR = DIR + "/M_RecoveredPBR"
    if ue.asset_exists(PBR):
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

# ---- spawn/replace the actors ------------------------------------------------
for a in list(eas.get_all_level_actors()):
    lb = a.get_actor_label()
    if lb == "COLLISION_Landscape" or lb.startswith("COLLISION_Landscape_"):
        eas.destroy_actor(a)
for gi, (gname, FULL) in enumerate(built):
    a = eas.spawn_actor_from_class(unreal.StaticMeshActor, unreal.Vector(0, 0, 0), unreal.Rotator(0, 0, 0))
    a.set_actor_label("COLLISION_Landscape" + ("" if gi == 0 else "_%d" % (gi + 1)))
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
    m("actor %s <- %s (%s)" % (a.get_actor_label(), FULL.rsplit("/", 1)[1], gname))
ok = ue.save_map(world, PKG)
m("landscape actors=%d; save_map ok=%s" % (len(built), ok))
if verdict:
    m(verdict)
m("done")
