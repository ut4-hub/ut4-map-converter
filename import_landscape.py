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
for _p in (_os.environ.get('MAPPORT_SCRIPTS') or _os.environ.get('MAPPORT_WORK', ''), _os.path.dirname(_os.path.abspath(_f)) if _f else '', _os.path.dirname(_os.path.dirname(_os.path.abspath(_f))) if _f else ''):
    if _p and _p not in _sys.path: _sys.path.insert(0, _p)
import ue_compat as ue
try:
    import landscape_color as lcol, matcolor_landscape
except Exception as _lex:                 # old work dir without the module: the sand stand-in as before
    lcol = None

PKG = os.environ.get("MAPPORT_OUTPKG", "/Game/RecoveredMaps/FR-Horus_WIP03")
LJ = os.environ.get("MAPPORT_LANDJSON", (__import__("os").environ.get("MAPPORT_WORK") or "/path/to/work-mapport") + "/FR-Horus_WIP03-landheights.json")
SF = os.environ.get("MAPPORT_STATUS", (__import__("os").environ.get("MAPPORT_WORK") or "/path/to/work-mapport") + "/import_landscape.txt")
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
ACT_MAT = {}                     # Landscape actor -> its LandscapeMaterial (from the level dump)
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
        for i, c in enumerate(comps):
            if placed[i] is not None and placed[i][0] == ai:
                c["_name"] = placed[i][1]["name"]; c["_layers"] = placed[i][1].get("layers") or []
        ACT_MAT[act["name"]] = act.get("material")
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

def build_mesh(MESH, xf, mine, slot_of=lambda c: "SAND", shared=False):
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
    grps = {}; slot_keys = []
    vid_of = {}; pos_of = {}; inst_of = {}
    lo = [1e30] * 3; hi = [-1e30] * 3
    def vid(k, side=0):
        # shared mode: the back side has its OWN vertices at the same positions.  Vertex instances alone are not enough: the engine's normal
        # computation groups the triangles of one POSITION, front and back (opposite faces) cancel to a zero-length normal, and the mesh then
        # needed ue_compat._unshared_copy (one vertex per corner, 3 GB per block of 1.6 M triangles, the editor killed at 8 GB: FR-U-Party x3,
        # FR-Mars).  Two vertices per grid point cost nothing against that and clone_with_normals gets normals at the first clone (measured).
        kk = (k, side) if shared else k
        v = vid_of.get(kk)
        if v is None:
            v = desc.create_vertex()
            p = pos_of.get(k) or lx.world_point(xf, k[0], k[1], zmap[k])
            desc.set_vertex_position(v, unreal.Vector(p[0], p[1], p[2]))
            vid_of[kk] = v; pos_of[k] = p
            for i in range(3):
                lo[i] = min(lo[i], p[i]); hi[i] = max(hi[i], p[i])
        return v
    ntris = 0
    for rel, c in mine:
        bx, by, size = int(round(rel[0])), int(round(rel[1])), c["size"]
        sk = slot_of(c)
        if sk not in grps:
            grps[sk] = desc.create_polygon_group(); slot_keys.append(sk)
        grp = grps[sk]
        for y in range(size):
            for x in range(size):
                g = [(bx + x, by + y), (bx + x + 1, by + y),
                     (bx + x + 1, by + y + 1), (bx + x, by + y + 1)]
                corners = {k: vid(k) for k in g}
                corners_back = {k: vid(k, 1) for k in g} if shared else corners
                # double-sided (matches the proven BSP-shell approach: source
                # winding is untrustworthy; coplanar reversed copies cannot
                # z-fight - culling picks exactly one per side)
                tris = (
                    (g[0], g[3], g[1]), (g[1], g[3], g[2]),
                    (g[0], g[1], g[3]), (g[1], g[2], g[3]),
                )
                for ti, tri in enumerate(tris):
                    inst = []
                    for k in tri:
                        if shared:
                            # one vertex instance per grid point and side (front: first two triangles, back: last two): a terrain of millions of
                            # quads held 12 instances per quad (FR-Mars: 1.3 GB per block of 1.6 M triangles stayed resident); the two sides keep
                            # their own instances, so front and back normals do not average out
                            ik = (k, ti >> 1)
                            vi = inst_of.get(ik)
                            if vi is None:
                                vi = desc.create_vertex_instance((corners_back if ti >> 1 else corners)[k]); inst_of[ik] = vi
                                try:
                                    desc.set_vertex_instance_uv(vi, unreal.Vector2D(pos_of[k][0] * UVS, pos_of[k][1] * UVS), 0)
                                except Exception:
                                    pass
                        else:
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
    m("mesh %s slots=%d tris=%d verts=%d world (%.0f,%.0f,%.0f)..(%.0f,%.0f,%.0f)" % (FULL, len(slot_keys), ntris, len(vid_of), lo[0], lo[1], lo[2], hi[0], hi[1], hi[2]))
    return FULL, slot_keys

# ---- materials -------------------------------------------------------------------------------------------------------
mel = unreal.MaterialEditingLibrary
PBR = "/Game/RecoveredMaps/M_RecoveredPBR"       # the generic parent lives there whatever package the leg writes to (a scratch copy too)
EAL = unreal.EditorAssetLibrary

def sand_material():
    """the old stand-in: Tuba sand on the generic PBR parent (map-pak-shipping MI)"""
    MAT = DIR + "/MI_%s_Sand" % MAP_BASE
    if not ue.asset_exists(MAT):
        parent = unreal.load_asset(PBR) if ue.asset_exists(PBR) else None
        mic = at.create_asset(MAT.rsplit("/", 1)[1], DIR, unreal.MaterialInstanceConstant, unreal.MaterialInstanceConstantFactoryNew())
        if parent:
            mel.set_material_instance_parent(mic, parent)
            td = unreal.load_asset(SAND_D); tn = unreal.load_asset(SAND_N)
            if td: mel.set_material_instance_texture_parameter_value(mic, "BaseColor", td)
            if tn: mel.set_material_instance_texture_parameter_value(mic, "Normal", tn)
            m("sand MI %s base=%s(%s) normal=%s(%s)" % (MAT, SAND_D, td is not None, SAND_N, tn is not None))
        else:
            m("LAND-WARN %s does not exist: the sand MI has no parent and shows the default checker" % PBR)
        ue.assets.save_asset(MAT)
    return unreal.load_asset(MAT)

# the recovered (mapsrc) material files of this map: package -> JSON (MAPPORT_RECOVER_DIR of the convert; absent = tree only)
REC = {}
_rd = os.environ.get("MAPPORT_RECOVER_DIR", "")
if _rd and os.path.exists(os.path.join(_rd, "manifest.json")):
    for e in json.load(open(os.path.join(_rd, "manifest.json"))):
        if e.get("kind") == "material" and e.get("path") and e.get("file"):
            try: REC[e["path"]] = json.load(open(os.path.join(_rd, e["file"])))
            except Exception: pass

def layer_material(layer, tex, nrm):
    """MI of the generic PBR parent wearing one terrain layer's colour texture"""
    MAT = DIR + "/MI_%s_Land_%s" % (MAP_BASE, "".join(ch if ch.isalnum() or ch == "_" else "_" for ch in lcol.layer_key(layer) or "Layer"))
    if ue.asset_exists(MAT): ue.assets.delete_asset(MAT)
    parent = unreal.load_asset(PBR) if ue.asset_exists(PBR) else None
    t = unreal.load_asset(tex) if ue.asset_exists(tex) else None
    if parent is None or t is None:
        m("LAND-WARN layer %s: parent %s texture %s (%s) -> not built" % (layer, parent is not None, tex, t is not None)); return None
    mic = at.create_asset(MAT.rsplit("/", 1)[1], DIR, unreal.MaterialInstanceConstant, unreal.MaterialInstanceConstantFactoryNew())
    mel.set_material_instance_parent(mic, parent)
    mel.set_material_instance_texture_parameter_value(mic, "BaseColor", t)
    if nrm and ue.asset_exists(nrm):
        nt = unreal.load_asset(nrm)
        if nt: mel.set_material_instance_texture_parameter_value(mic, "Normal", nt)
    mel.set_material_instance_scalar_parameter_value(mic, "Roughness", 0.9)
    ue.assets.save_asset(MAT)
    m("layer MI %s base=%s normal=%s" % (MAT, tex, nrm))
    return unreal.load_asset(MAT)

def has_static_lighting(mt):
    """a material used on a static mesh needs bUsedWithStaticLighting, else the cook falls back to the grey default"""
    try:
        base = mt.get_base_material() if hasattr(mt, "get_base_material") else mt
        return bool(base.get_editor_property("used_with_static_lighting"))
    except Exception:
        return False

def with_static_lighting(mt, gname):
    """-> mt when it has the flag, else a map-local copy that has it (the stock asset is never edited); None when that fails"""
    if has_static_lighting(mt): return mt
    base = mt.get_base_material() if hasattr(mt, "get_base_material") else mt
    tag = "".join(ch if ch.isalnum() else "_" for ch in gname)
    bpath = DIR + "/ML_%s_%s_Base" % (MAP_BASE, tag)
    try:
        if ue.asset_exists(bpath): ue.assets.delete_asset(bpath)
        if not EAL.duplicate_asset(base.get_path_name().split(".")[0], bpath): raise RuntimeError("duplicate_asset")
        nb = unreal.load_asset(bpath)
        nb.set_editor_property("used_with_static_lighting", True)
        try: unreal.MaterialEditingLibrary.recompile_material(nb)
        except Exception: pass
        ue.assets.save_asset(bpath)
        if mt is base:
            m("LAND-MAT copy %s with used_with_static_lighting (the stock material has none)" % bpath); return nb
        ipath = DIR + "/MI_%s_%s_Mat" % (MAP_BASE, tag)
        if ue.asset_exists(ipath): ue.assets.delete_asset(ipath)
        mic = at.create_asset(ipath.rsplit("/", 1)[1], DIR, unreal.MaterialInstanceConstant, unreal.MaterialInstanceConstantFactoryNew())
        mel.set_material_instance_parent(mic, nb)
        for n in mel.get_scalar_parameter_names(mt): mel.set_material_instance_scalar_parameter_value(mic, n, mel.get_material_instance_scalar_parameter_value(mt, n))
        for n in mel.get_vector_parameter_names(mt): mel.set_material_instance_vector_parameter_value(mic, n, mel.get_material_instance_vector_parameter_value(mt, n))
        for n in mel.get_texture_parameter_names(mt): mel.set_material_instance_texture_parameter_value(mic, n, mel.get_material_instance_texture_parameter_value(mt, n))
        ue.assets.save_asset(ipath)
        m("LAND-MAT instance %s of the flagged copy %s (the stock material has no used_with_static_lighting)" % (ipath, bpath))
        return unreal.load_asset(ipath)
    except Exception as ex:
        m("LAND-WARN static-lighting copy of %s failed: %r" % (mt.get_path_name(), ex)); return None

def actor_materials(gname, mine):
    """-> (plan, {slot key: material}, slot_of(c)); a failed plan or material falls back to the sand stand-in"""
    plan = None
    if lcol is not None:
        try:
            cl = {c.get("_name") or str(i): c.get("_layers") or [] for i, (rel, c) in enumerate(mine)}
            plan = lcol.plan(ACT_MAT.get(gname), cl, lambda p: REC.get(p), ue.asset_exists, matcolor_landscape.LAYERED)
        except Exception as ex:
            m("LAND-WARN material plan failed for %s: %r (sand stand-in)" % (gname, ex))
    if plan is None or plan["kind"] == "SAND":
        m("LANDSCAPE-MATERIAL %s kind=SAND material=%s [%s]" % (gname, ACT_MAT.get(gname), plan["why"] if plan else "no plan"))
        return plan or {"kind": "SAND"}, {"SAND": sand_material()}, (lambda c: "SAND")
    if plan["kind"] in ("PLAIN-TREE", "PLAIN-AUTHOR"):
        mt = unreal.load_asset(plan["material"])
        if mt is not None:
            mt = with_static_lighting(mt, gname)
        if mt is not None:
            m("LANDSCAPE-MATERIAL %s kind=%s material=%s" % (gname, plan["kind"], plan["material"]))
            return plan, {"M": mt}, (lambda c: "M")
        m("LAND-WARN %s: %s does not load" % (gname, plan["material"]))
        plan = dict(plan, kind="SAND"); return plan, {"SAND": sand_material()}, (lambda c: "SAND")
    mats = {}
    for ly, (tex, nrm) in plan["layer_tex"].items():
        mt = layer_material(ly, tex, nrm)
        if mt is not None: mats[ly] = mt
    if not mats:
        plan = dict(plan, kind="SAND"); return plan, {"SAND": sand_material()}, (lambda c: "SAND")
    first = sorted(mats)[0]
    m("LANDSCAPE-MATERIAL %s kind=LAYERS material=%s layers=%s [%s]" % (gname, ACT_MAT.get(gname), sorted(mats), plan["why"]))
    return plan, mats, (lambda c: plan["comp_layer"].get(c.get("_name") or "", first) if plan["comp_layer"].get(c.get("_name") or "", first) in mats else first)

# MAPPORT_LAND_SLOTS_ONLY=1 (REPAIR_ONLY=slots): a level built before the slot binding above has landscape meshes with no material slot.  Nothing is
# rebuilt and the map is not saved: each COLLISION_Landscape[_n] actor's mesh (n-th Landscape actor of the dump) gets its slots, in the order the build gave
# its polygon groups (first use over the actor's components), and the mesh asset is saved.  The level, its lights and its built data stay byte for byte.
if os.environ.get("MAPPORT_LAND_SLOTS_ONLY") == "1":
    def _num(a):
        t = a.get_actor_label().rsplit("_", 1)[-1]
        return int(t) if t.isdigit() else 1
    acts_l = sorted([a for a in eas.get_all_level_actors() if a.get_actor_label() == "COLLISION_Landscape" or a.get_actor_label().startswith("COLLISION_Landscape_")], key=_num)
    fixed = same = 0; bad = []
    if len(acts_l) != len(groups): bad.append("%d landscape actors in the level, %d in the dump" % (len(acts_l), len(groups)))
    for gi, (gname, xf, mine) in enumerate(groups):
        if gi >= len(acts_l): break
        plan, mats, slot_of = actor_materials(gname, mine)
        keys = []
        for rel, c in mine:
            k = slot_of(c)
            if k not in keys: keys.append(k)
        slot_mats = [mats.get(k) or next(iter(mats.values())) for k in keys]
        sm = acts_l[gi].get_editor_property("static_mesh_component").get_editor_property("static_mesh")
        try: nsec = unreal.EditorStaticMeshLibrary.get_number_sections(sm, 0)
        except Exception: nsec = len(slot_mats)
        if nsec != len(slot_mats): bad.append("%s: mesh has %d sections, the plan has %d slots" % (acts_l[gi].get_actor_label(), nsec, len(slot_mats))); continue
        have = sm.get_editor_property("static_materials")
        if len(have) == len(slot_mats) and all(x.material_interface is not None for x in have): same += 1; continue
        sm.set_editor_property("static_materials", [unreal.StaticMaterial(material_interface=mt, material_slot_name="Slot%d" % si) for si, mt in enumerate(slot_mats)])
        ue.assets.save_asset(sm.get_path_name().split(".")[0]); fixed += 1
        m("slots bound: %s -> %s (%d slots)" % (acts_l[gi].get_actor_label(), sm.get_path_name().split(".")[0], len(slot_mats)))
    m("LAND-SLOTS %s fixed=%d already_ok=%d actors=%d%s" % ("FAIL" if bad else "OK", fixed, same, len(acts_l), (": " + "; ".join(bad)) if bad else ""))
    m("done")
    raise SystemExit

# one mesh per Landscape actor: SM_<Map>_Landscape, SM_<Map>_Landscape_2, ...  (the first keeps the old name)
built = []
nmesh = 0
RSS = []
def rss_mb():
    try:
        for l in open("/proc/self/status"):
            if l.startswith("VmRSS:"): return int(l.split()[1]) // 1024
    except Exception: pass
    return 0
BIG = sum(int(c["size"]) ** 2 for _g, _x, _m in groups for _r, c in _m) > lx.BIG_TERRAIN_QUADS      # a terrain this size is built with shared vertex instances
if BIG: m("LANDSCAPE big terrain: shared vertex instances (smooth shading), blocks of at most %d quads" % lx.MAX_BLOCK_QUADS)
if BIG: m("landscape normals: split back vertices (no unshared copy needed in bake prep)")
def by_path(ps):
    """the materials of these paths, loaded now.  Paths are kept, not objects: the collection after each block frees a material nothing references any more, and
    its Python object is then dead ("ObjectInstance is null", FR-Double_Loh_Heaven 2026-12-26: the actor spawn after the last block raised, no landscape)."""
    out = [unreal.load_asset(p) if p else None for p in ps]
    for p, x in zip(ps, out):
        if p and x is None: m("LAND-WARN material %s does not load again" % p)
    return out
for gi, (gname, xf, mine) in enumerate(groups):
    plan, mats, slot_of = actor_materials(gname, mine)
    mats = {k: v.get_path_name().split(".")[0] for k, v in mats.items() if v is not None}
    parts = lx.blocks(mine)
    if len(parts) > 1:
        m("LANDSCAPE %s: %d components in %d blocks of at most %d quads (one mesh each, built and freed one after the other)" % (gname, len(mine), len(parts), lx.MAX_BLOCK_QUADS))
    for part in parts:
        MESH = "SM_%s_Landscape" % MAP_BASE + ("" if nmesh == 0 else "_%d" % (nmesh + 1)); nmesh += 1
        FULL, slot_keys = build_mesh(MESH, xf, part, slot_of, shared=BIG)
        slot_mats = [mats.get(k) or next(iter(mats.values()), None) for k in slot_keys]
        try:                                                   # the mesh carries its own slot materials (they survive a clone / repoint)
            sm = unreal.load_asset(FULL)
            # The built mesh has a section but NO material slot (probe of the published FR-Invictus-Beta009W: 0 slots on the landscape actor, 1 on
            # every BSP bucket), so set_material(si, ...) had nothing to set.  Bind real slots, as rebuild_bsp_textured.py does.
            sm.set_editor_property("static_materials", [unreal.StaticMaterial(material_interface=mt, material_slot_name="Slot%d" % si) for si, mt in enumerate(by_path(slot_mats))])
            ue.assets.save_asset(FULL)
            if len(sm.get_editor_property("static_materials")) != len(slot_mats):
                m("LAND-WARN %s has %d material slots, expected %d" % (FULL, len(sm.get_editor_property("static_materials")), len(slot_mats)))
        except Exception as ex:
            m("LAND-WARN set_material on %s: %r" % (FULL, ex))
        built.append((gname, FULL, slot_mats, plan))
        # The saved block stays loaded with its mesh description (about 1 GB for 1.6 M triangles) however often the garbage is collected: 12 blocks of
        # FR-TheObservatory went from 5.2 GB to over the 12 GB cap (killed by the host's out-of-memory killer at block 11, every build).  Its package
        # is unloaded now; the next steps load what they need from disk.
        try:
            pk = sm.get_package() if sm is not None else None
            sm = None
            if pk is not None: unreal.EditorLoadingAndSavingUtils.unload_packages([pk])
        except Exception as ex_u:
            m("LAND-WARN unload of block %d: %r" % (nmesh, ex_u))
        sm = None
        try: unreal.SystemLibrary.collect_garbage()        # the description of this block is gone before the next one is built
        except Exception: pass
        RSS.append(rss_mb()); m("LAND-MEM block=%d rss_mb=%d" % (nmesh, RSS[-1]))
if len(RSS) > 2:         # the guard: the resident size must not grow with the number of blocks (a leak of ~1 GB per block killed FR-TheObservatory)
    g = (RSS[-1] - RSS[0]) / float(len(RSS) - 1)
    m("LAND-MEM-CHECK %s blocks=%d rss_first_mb=%d rss_last_mb=%d growth_mb_per_block=%.0f (limit 300)" % ("OK" if g <= 300 else "FAIL", len(RSS), RSS[0], RSS[-1], g))
k = len(built) + 1
while ue.asset_exists(DIR + "/SM_%s_Landscape_%d" % (MAP_BASE, k)):       # left over from a build with more actors
    ue.assets.delete_asset(DIR + "/SM_%s_Landscape_%d" % (MAP_BASE, k)); k += 1

# ---- spawn/replace the actors ------------------------------------------------
for a in list(eas.get_all_level_actors()):
    lb = a.get_actor_label()
    if lb == "COLLISION_Landscape" or lb.startswith("COLLISION_Landscape_"):
        eas.destroy_actor(a)
for gi, (gname, FULL, slot_mats, plan) in enumerate(built):
    a = eas.spawn_actor_from_class(unreal.StaticMeshActor, unreal.Vector(0, 0, 0), unreal.Rotator(0, 0, 0))
    a.set_actor_label("COLLISION_Landscape" + ("" if gi == 0 else "_%d" % (gi + 1)))
    a.set_mobility(unreal.ComponentMobility.STATIC)
    c = a.get_editor_property("static_mesh_component")
    c.set_editor_property("static_mesh", unreal.load_asset(FULL))
    for si, mt in enumerate(by_path(slot_mats)):
        if mt: c.set_material(si, mt)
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
# report only: landscapes whose terrain ended on the sand stand-in (not the author's colour at all); LAYERS is the author's
# layer textures but the weights are not in the source (dominant layer per component)
nsand = sorted({g for (g, _f, _s, p) in built if (p or {}).get("kind", "SAND") == "SAND"})
nlay = sorted({g for (g, _f, _s, p) in built if (p or {}).get("kind") == "LAYERS"})
m("MATERIAL-COLOR-CHECK %s %d landscapes without a colour source%s%s" % ("FAIL" if nsand else "OK", len(nsand),
  (": " + ", ".join(nsand)) if nsand else "", ("; %d with the author's layer textures, layer weights not in the source (dominant layer per component): %s" % (len(nlay), ", ".join(nlay))) if nlay else ""))
m("done")
