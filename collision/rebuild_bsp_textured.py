"""TEXTURED world-shell rebuild for the UT4 map-reconstruction batch.

Rebuilds the world-BSP collision StaticMesh with PER-SURFACE MATERIALS and the
original BSP UVs (both fully present in the CUE4Parse dump: Surfs[].Material +
per-vertex TexCoord), replacing the flat single-material grey shell. Also keeps
the out-of-world z-filter. Material resolution, generic:
  1. by name against the shipped base-pak listing (stock materials)
  2. by name against extra project dirs (MAPPORT_MATERIAL_DIRS, e.g. the RK set
     that gets cooked into the map pak via the dependency-closure step)
  3. fallback: MAPPORT_BSP_MATERIAL (default: M_MissingMaterialGrey, a plain mid grey)

env: MAPPORT_OUTPKG, MAPPORT_JSON, MAPPORT_BASEPAK_LIST, MAPPORT_WORLD_MIN_Z,
     MAPPORT_MATERIAL_DIRS (colon-separated /Game dirs), MAPPORT_STATUS
"""
import unreal, os, json, re, math
import sys as _sys, os as _os
_f = globals().get('__file__') or ''
for _p in (_os.environ.get('MAPPORT_SCRIPTS') or _os.environ.get('MAPPORT_WORK', ''), _os.path.dirname(_os.path.abspath(_f)) if _f else '', _os.path.dirname(_os.path.dirname(_os.path.abspath(_f))) if _f else ''):
    if _p and _p not in _sys.path: _sys.path.insert(0, _p)
import ue_compat as ue

def _finite_pos(p):
    # reject NaN/inf AND extreme-but-finite coords: a vertex at |coord| > 1e6 is
    # a corrupt BSP-plane intersection that passes isfinite() in the editor but
    # makes the COOKED FStaticMeshRenderData bounds serialize as NaN (the DDC
    # trap: editor bounds clean, cooked bounds NaN -> renderer culls = invisible
    # BSP chunk).  1e6uu is far beyond any real UT map extent.
    try:
        return all(math.isfinite(float(c)) and abs(float(c)) <= 1.0e6 for c in (p[0], p[1], p[2]))
    except Exception:
        return False

PKG = os.environ.get("MAPPORT_OUTPKG", "/Game/RecoveredMaps/FR-Morbias")
JSON_IN = os.environ["MAPPORT_JSON"]
BASEPAK = os.environ.get("MAPPORT_BASEPAK_LIST", (__import__("os").environ.get("MAPPORT_WORK") or "/path/to/work-mapport") + "/basepak-mac.list")
_min_z_env = os.environ.get("MAPPORT_WORLD_MIN_Z")
MIN_Z = float(_min_z_env) if _min_z_env not in (None, "") else None  # dynamic below
MAT_DIRS = [p for p in os.environ.get(
    "MAPPORT_MATERIAL_DIRS",
    "/Game/RestrictedAssets/Environments/Liandri/Materials/RK").split(":") if p]
OLD_FALLBACK = "/Game/RestrictedAssets/Environments/ShellResources/Materials/Ancient/M_Shell_Anc_DesertWall_A"
# An author material that is lost gets a plain mid grey that cannot be taken for a real wall (the old fallback, a desert wall, hid the loss from the eye: FR-Chopse,
# FR-Grim).  The build counts it by this name (BSP-MATERIAL-CHECK).  MAPPORT_BSP_MATERIAL overrides; the grey is an instance of our flat parent, made on first use.
FALLBACK_GREY = "/Game/RecoveredMaps/M_MissingMaterialGrey"
PBR_PARENT = "/Game/RecoveredMaps/M_RecoveredPBR"
FALLBACK = os.environ.get("MAPPORT_BSP_MATERIAL", FALLBACK_GREY)
SF = os.environ.get("MAPPORT_STATUS", (__import__("os").environ.get("MAPPORT_WORK") or "/path/to/work-mapport") + "/bsp_textured_status.txt")
COLL_DIR = PKG.rsplit("/", 1)[0]
MESH_NAME = "SM_%s_Collision" % PKG.rsplit("/", 1)[1].replace("-", "_")
open(SF, "w").close()
def m(s):
    with open(SF, "a") as f:
        f.write(str(s) + "\n"); f.flush()
    unreal.log("BSPTEX: " + str(s))

# --- material name -> package path index ---
name_index = {}
for line in open(BASEPAK, encoding="utf-8", errors="replace"):
    line = line.strip()
    if not line.endswith(".uasset"):
        continue
    base = line.rsplit("/", 1)[1][:-len(".uasset")]
    if line.startswith("UnrealTournament/Content/"):
        name_index.setdefault(base, []).append("/Game/" + line[len("UnrealTournament/Content/"):-len(".uasset")])
    elif line.startswith("Engine/Content/"):
        name_index.setdefault(base, []).append("/Engine/" + line[len("Engine/Content/"):-len(".uasset")])
for d in MAT_DIRS:
    try:
        for ap in ue.assets.list_assets(d, recursive=True, include_folder=False):
            pkg_path = str(ap).split(".")[0]
            name_index.setdefault(pkg_path.rsplit("/", 1)[1], []).append(pkg_path)
    except Exception as ex:
        m("list_assets %s failed %r" % (d, ex))

# 3. the stock editor tree (MAPPORT_STOCK_MATERIAL_LIST, else the list ue_compat.stock_packages() reads): stock materials that the shipped base-pak listing
# lacks (Blank_concrete3, M_StoneFloor_MASTER, M_ConcreteSlab_MASTER: the authors pak does not hold them either, the maps external list names them) fell to the
# sandstone fallback for 4700 polys of FR-Ozone.  A name that only the stock tree knows is kept apart (STOCK_ONLY) and must load as a material before it is bound.
STOCK_ONLY = set()
try:
    _sl = os.environ.get("MAPPORT_STOCK_MATERIAL_LIST")
    if _sl:
        with open(_sl, encoding="utf-8", errors="replace") as _fh:
            _stock = {l.strip() for l in _fh if l.startswith("/Game/")}
    else:
        _stock = ue.stock_packages()
    for _p in sorted(_stock):
        _lst = name_index.setdefault(_p.rsplit("/", 1)[1], [])
        if _p not in _lst:
            _lst.append(_p); STOCK_ONLY.add(_p)
    m("stock index: %d packages, %d added to the name index" % (len(_stock), len(STOCK_ONLY)))
except Exception as ex:
    m("stock index failed %r" % (ex,))

_resolved = {}
NAME_COLLISIONS = []   # a name that the index gave to something that is no material (an engine texture of the same name): logged and counted, the surface is missing

def ensure_fallback():
    """the grey fallback instance (flat parent, Tint mid grey, rough); the old desert wall when the flat parent is not in the tree"""
    global FALLBACK
    if FALLBACK != FALLBACK_GREY or unreal.EditorAssetLibrary.does_asset_exist(FALLBACK_GREY): return
    try:
        parent = unreal.load_asset(PBR_PARENT)
        if parent is None: raise RuntimeError("flat parent %s not in the tree" % PBR_PARENT)
        d, n = FALLBACK_GREY.rsplit("/", 1)
        mic = unreal.AssetToolsHelpers.get_asset_tools().create_asset(n, d, unreal.MaterialInstanceConstant, unreal.MaterialInstanceConstantFactoryNew())
        mel = unreal.MaterialEditingLibrary
        mel.set_material_instance_parent(mic, parent)
        mel.set_material_instance_vector_parameter_value(mic, "Tint", unreal.LinearColor(0.22, 0.22, 0.22, 1.0))
        mel.set_material_instance_scalar_parameter_value(mic, "Roughness", 0.8)
        try: unreal.EditorAssetLibrary.set_metadata_tag(mic, "MapportFlatColor", "missing author material: plain grey fallback")
        except Exception: pass
        unreal.EditorAssetLibrary.save_asset(FALLBACK_GREY)
        m("fallback material made: %s" % FALLBACK_GREY)
    except Exception as ex:
        FALLBACK = OLD_FALLBACK
        m("fallback grey not possible (%r): the desert wall stays the fallback" % (ex,))

def resolve(mat_ref):
    name = None
    if isinstance(mat_ref, dict):
        mm = re.search(r"'([^.']+)'$", mat_ref.get("ObjectName", ""))
        if mm:
            name = mm.group(1)
    # A short name is not unique: FR-TheObservatory has a material AND a texture of one name, the texture was bound and the step died.  The dump's own path
    # comes first, then the index in its old order; only something that loads as a material counts (one load per name, cached).
    if name not in _resolved:
        cand = list(name_index.get(name) or []) if name else []
        own = str((mat_ref or {}).get("ObjectPath") or "").split(".")[0] if isinstance(mat_ref, dict) else ""
        own = own.replace("UnrealTournament/Content/", "/Game/", 1) if own.startswith("UnrealTournament/Content/") else own.replace("Engine/Content/", "/Engine/", 1) if own.startswith("Engine/Content/") else own
        # a map-local material the import step made at the dump's own path (FR-Hill M_Tut_Environemnt_Detail_BS: not in the base list, so it fell back to the
        # sandstone wall for 3100 polys): the own path is a candidate when it loads as a material
        if own and own not in cand and own.startswith("/") and isinstance(unreal.load_asset(own), unreal.MaterialInterface): cand.append(own)
        cand.sort(key=lambda c: c != own)
        def _ok(c):
            a = unreal.load_asset(c)
            if isinstance(a, unreal.MaterialInterface): return True
            # a lone name-index entry that does not load stays (a base-pak material that is not in the editor tree); one that loads as something else is
            # no material (FR-TheObservatory 'Black': /Engine/EngineResources/Black is a Texture2D; it was taken, the bucket fell back later, and the check never counted it)
            if a is not None: NAME_COLLISIONS.append("%s -> %s is a %s, not a material" % (name, c, type(a).__name__))
            return a is None and len(cand) == 1 and c not in STOCK_ONLY
        good = [c for c in cand if _ok(c)]
        if len(cand) > 1 and cand[0] not in good: m("material %s: %s is no material, using %s" % (name, cand[0], good[0] if good else FALLBACK))
        _resolved[name] = good[0] if good else None
    return name or "None", _resolved[name] or FALLBACK

# --- parse model ---
ensure_fallback()
exports = json.load(open(JSON_IN, encoding="utf-8"))
wm = None
for e in exports:
    if e.get("Type") == "Model" and (e.get("VertexBuffer") or {}).get("Vertices"):
        if wm is None or len(e["VertexBuffer"]["Vertices"]) > len(wm["VertexBuffer"]["Vertices"]):
            wm = e
if wm is None:
    # A map built from meshes and landscape only: its level model is empty and it has no ModelComponent (FR-MoonPatrol,
    # FR-Kingscoast01, FR-Flux_UT4 died here).  Nothing to rebuild.  With ModelComponents there IS BSP and the dump lost it.
    _mc = sum(1 for e in exports if e.get("Type") == "ModelComponent")
    if _mc:
        m("FATAL no level model vertices in the dump, but %d ModelComponents: the BSP is missing from the dump" % _mc)
        raise RuntimeError("BSP missing from the dump")
    m("BSP-NONE the map has no BSP (empty level model, 0 ModelComponents)")
    wm = {"VertexBuffer": {"Vertices": []}, "Surfs": [], "Nodes": []}
verts = wm["VertexBuffer"]["Vertices"]
# dynamic floor cutoff: keep ALL real BSP floors (multi-level maps have courtyard
# / lower floors below z=100; the old fixed MIN_Z=100 deleted them = "missing
# floor in the middle").  Only ever drop polys below the lowest BSP vertex.
if MIN_Z is None:
    _bmz = min((v["Position"]["Z"] for v in verts), default=0.0)
    MIN_Z = _bmz - 100.0
surfs = wm["Surfs"]
NAMED_POLYS = 0   # polys whose surface names an author material (denominator of BSP-MATERIAL-CHECK)
FELL_BACK = {}    # source material name -> polys that ended on the sandstone fallback because the name did not resolve
by_mat = {}     # material path -> list of polys [(pos, uv), ...]
PLANE_N = {}    # id(poly) -> the node plane normal = the vertex normal every corner of the face gets
FACING = {}     # id(poly) -> Newell normal . plane normal (>0: stored order is counter-clockwise seen from the front)
# MAPPORT_BSP_TWOSIDED=1 restores the old behaviour (every face emitted with both
# windings).  That was a workaround for "inconsistent winding", but measured on
# the dumps the node order ALWAYS agrees with the plane normal; and coincident
# reversed twins make Lightmass shadow every shell texel with its own back face
# (the whole shell bakes black), so the default is one-sided with real facing.
TWOSIDED = os.environ.get("MAPPORT_BSP_TWOSIDED", "0") == "1"
off = 0
dropped = 0
for nd in wm["Nodes"]:
    n = nd["NumVertices"]
    if n >= 3:
        poly = []
        for i in range(n):
            v = verts[off + i]
            p = v["Position"]
            uv = v.get("TexCoord") or {}
            poly.append(((p["X"], p["Y"], p["Z"]), (uv.get("X", 0.0), uv.get("Y", 0.0))))
        # facing: the node's plane normal is the side the surface is seen from.
        # Record whether the stored vertex order agrees with it (Newell normal),
        # so the mesh can be emitted ONE-sided with the right winding.
        pl = nd.get("Plane") or {}
        nx = ny = nz = 0.0
        for i in range(n):
            a = poly[i][0]; b = poly[(i + 1) % n][0]
            nx += (a[1] - b[1]) * (a[2] + b[2]); ny += (a[2] - b[2]) * (a[0] + b[0]); nz += (a[0] - b[0]) * (a[1] + b[1])
        facing = nx * pl.get("X", 0.0) + ny * pl.get("Y", 0.0) + nz * pl.get("Z", 0.0)
        FACING[id(poly)] = facing
        PLANE_N[id(poly)] = (pl.get("X", 0.0), pl.get("Y", 0.0), pl.get("Z", 0.0))
        if max(p[0][2] for p in poly) < MIN_Z:
            dropped += 1
        else:
            _nm, mpath = resolve(surfs[nd["iSurf"]].get("Material") if 0 <= nd["iSurf"] < len(surfs) else None)
            if _nm not in ("None", "WorldGridMaterial"): NAMED_POLYS += 1      # the surface names an author material (the author's own grid and surfaces without a material do not count)
            if mpath == FALLBACK and _nm not in ("None", FALLBACK.rsplit("/", 1)[1]): FELL_BACK[_nm] = FELL_BACK.get(_nm, 0) + 1
            by_mat.setdefault(mpath, []).append(poly)
    off += n
m("materials used=%d dropped-below-z=%d polys=%d" %
  (len(by_mat), dropped, sum(len(v) for v in by_mat.values())))
for mp, pl in sorted(by_mat.items(), key=lambda kv: -len(kv[1])):
    m("  %4d  %s" % (len(pl), mp))
# BSP-MATERIAL-CHECK: a source material the surface names that did not resolve = the surface shows the fallback, not its material (FR-Hill 7430 polys, FR-Grim 35929:
# a stock material of the base list resolves, a map-local one only through the dump's own path).  FAIL when more than MAPPORT_BSP_MATERIAL_FAIL_SHARE (default 0.02)
# of the polys that name an author material ended on the fallback: 21 public maps shipped walls of one sandstone texture and passed every check (the look
# check only knows grid, black and grey).  Runs in convert_map.sh leg [8/16], which every game type goes through (CTF, DM too).  qa_findings.py reads the line.
_fb = sorted(FELL_BACK.items(), key=lambda kv: -kv[1])
_nfb = sum(FELL_BACK.values())
try: _lim = float(os.environ.get("MAPPORT_BSP_MATERIAL_FAIL_SHARE", "0.02"))
except ValueError: _lim = 0.02
_share = (_nfb / float(NAMED_POLYS)) if NAMED_POLYS else 0.0
m("BSP-MATERIAL-CHECK %s %d of %d polys that name an author material (%.1f%%, limit %.1f%%) fell back to %s%s" % (
  "FAIL" if _share > _lim else ("WARN" if _fb else "OK"), _nfb, NAMED_POLYS, 100.0 * _share, 100.0 * _lim, FALLBACK.rsplit("/", 1)[1],
  (": " + " ".join("%s=%d" % kv for kv in _fb[:6])) if _fb else ""))
# the share the release text needs (main's rule): from 5 % some, from 76 % many walls and floors show a stand-in material.  This is the lost-material part (polys on the
# fallback, by name); stand-in materials that exist under the right name (plain-colour or textured instances on the sandstone default) are counted by matstandin.py, not here.
_pct = 100.0 * _share
m("STANDIN-SHARE bsp-fallback %.1f%% of %d named polys%s" % (_pct, NAMED_POLYS,
  (" SENTENCE: many walls and floors show a stand-in material." if _pct >= 76.0 else " SENTENCE: some walls and floors show a stand-in material.") if _pct >= 5.0 else ""))
m("BSP-NAME-COLLISION %s %d names went to an asset that is no material (treated as missing)%s" % (
  "WARN" if NAME_COLLISIONS else "OK", len(set(NAME_COLLISIONS)), (": " + "; ".join(sorted(set(NAME_COLLISIONS))[:5])) if NAME_COLLISIONS else ""))

# --- rebuild as ONE MESH PER MATERIAL + per-actor override materials ---
# (post-build material-slot arrays do NOT survive the cook -> invisible shell;
#  component override materials are the path proven to ship correctly)
world = ue.load_map(PKG)
at = unreal.AssetToolsHelpers.get_asset_tools()
eas = ue.actors()

# --- STAIR-DECONFLICT (OFF by default since the FR-D-Day-v3 hole).  It dropped
# every floor-like BSP poly whose centroid lies in the bounding box (+170 up) of
# a static mesh whose asset NAME contains stairs/stair/ramp/step, on the theory
# that such a face is a CSG ramp core that makes the pawn hover over the treads.
# Two things were wrong with it: (1) the source collides on EVERY node of the
# level model, both sides (each ModelComponent's BodySetup in the dump:
# CTF_UseComplexAsSimple, bDoubleSidedGeometry) - a face dropped here is
# collision AND render geometry the 4.15 map has; (2) the name is no evidence
# of a stair: FR-D-Day-v3 has 23 `SM_WR_StraightRampCap_500` wall caps scaled up
# to 48x, one of them over the "Storage" room, whose two floor polys (nodes
# 1934, 1936, z 1000) went away - pawn falls to KillZ at the armor pickup.
# MAPPORT_STAIR_DECONFLICT=1 restores the old drop; in both modes every poly
# the rule matches is reported, so a convert shows what the rule would cost.
STAIR_SLICES = []
STAIR_DROP = os.environ.get("MAPPORT_STAIR_DECONFLICT", "0") == "1"
STAIR_HITS = []   # (area, centroid, nz, nverts) of every poly the rule matches
_keys = ("stairs", "stair", "ramp", "step")
for _a in eas.get_all_level_actors():
    for _c in _a.get_components_by_class(unreal.StaticMeshComponent):
        _sm = _c.get_editor_property("static_mesh")
        if not _sm:
            continue
        _n = _sm.get_path_name().split("/")[-1].lower()
        if not any(k in _n for k in _keys):
            continue
        _o, _e, _r = unreal.SystemLibrary.get_component_bounds(_c)
        STAIR_SLICES.append((_o.x - _e.x + 20, _o.x + _e.x - 20,
                             _o.y - _e.y + 20, _o.y + _e.y - 20,
                             _o.z - _e.z + 20, _o.z + _e.z + 170))
m("STAIR-DECONFLICT slices=%d drop=%s" % (len(STAIR_SLICES), STAIR_DROP))

def _poly_area(poly):
    ax = ay = az = 0.0
    p0 = poly[0][0]
    for k in range(1, len(poly) - 1):
        u = [poly[k][0][i] - p0[i] for i in range(3)]; v = [poly[k + 1][0][i] - p0[i] for i in range(3)]
        ax += u[1] * v[2] - u[2] * v[1]; ay += u[2] * v[0] - u[0] * v[2]; az += u[0] * v[1] - u[1] * v[0]
    return 0.5 * math.sqrt(ax * ax + ay * ay + az * az)

def _poly_in_stair_slice(poly):
    if not STAIR_SLICES or len(poly) < 3:
        return False
    n = len(poly)
    cx = sum(p[0][0] for p in poly) / n
    cy = sum(p[0][1] for p in poly) / n
    cz = sum(p[0][2] for p in poly) / n
    hit = None
    for (x0, x1, y0, y1, z0, z1) in STAIR_SLICES:
        if x0 <= cx <= x1 and y0 <= cy <= y1 and z0 <= cz <= z1:
            hit = True; break
    if not hit:
        return False
    # floor-like only (walls flanking the stairs must survive)
    ax, ay, az = poly[0][0]; bx, by, bz = poly[1][0]; cx2, cy2, cz2 = poly[2][0]
    ux, uy, uz = bx - ax, by - ay, bz - az
    vx, vy, vz = cx2 - ax, cy2 - ay, cz2 - az
    nx, ny, nz = uy * vz - uz * vy, uz * vx - ux * vz, ux * vy - uy * vx
    import math as _math
    ln = _math.sqrt(nx * nx + ny * ny + nz * nz) or 1.0
    if abs(nz / ln) <= 0.35:
        return False
    STAIR_HITS.append((_poly_area(poly), (cx, cy, cz), nz / ln, n))
    return STAIR_DROP

SKIPPED = {"nan": 0, "stair": 0}   # polys left out of the meshes, by reason (BSP-CHECK below)

def build_bucket_mesh(name, polys):
    full = COLL_DIR + "/" + name
    if ue.asset_exists(full):
        ue.assets.delete_asset(full)
    sm = at.create_asset(name, COLL_DIR, unreal.StaticMesh, None)
    desc = sm.create_static_mesh_description()
    grp = desc.create_polygon_group()
    ntris = 0
    skipped = 0
    for poly in polys:
        # drop any polygon carrying a NaN/inf vertex -> otherwise a single bad
        # coord makes the whole mesh's serialized Bounds NaN, which breaks
        # collision registration (fall-through) AND render culling at runtime
        if not all(_finite_pos(pos) for (pos, uv) in poly):
            skipped += 1; SKIPPED["nan"] += 1
            continue
        if _poly_in_stair_slice(poly):
            skipped += 1; SKIPPED["stair"] += 1
            continue
        vids = []
        for (pos, uv) in poly:
            vid = desc.create_vertex()
            desc.set_vertex_position(vid, unreal.Vector(*pos))
            vids.append((vid, uv))
        for k in range(1, len(vids) - 1):
            # source BSP faces have inconsistent winding (whole room floors were
            # backface-culled -> starfield void); emit BOTH windings. Coplanar
            # reversed copies cannot z-fight: culling picks exactly one per side.
            f = FACING.get(id(poly), 0.0)
            if TWOSIDED or f == 0.0:
                orders = ((vids[0], vids[k], vids[k + 1]), (vids[0], vids[k + 1], vids[k]))
            elif f > 0.0:      # engine front face is the reverse of the right-handed order (UModel indexes 0,i,i-1)
                orders = ((vids[0], vids[k + 1], vids[k]),)
            else:
                orders = ((vids[0], vids[k], vids[k + 1]),)
            for order in orders:
                tri = []
                for (vid, uv) in order:
                    vi = desc.create_vertex_instance(vid)
                    # Explicit vertex normal.  Without it the built mesh has ZERO-LENGTH
                    # normals (measured: 10659 of 10659 triangles): Lightmass then computes
                    # N.L = 0 for every light and the whole shell bakes black.
                    pn = PLANE_N.get(id(poly))
                    if pn and (pn[0] or pn[1] or pn[2]):
                        sgn = -1.0 if (TWOSIDED and order is orders[0] and len(orders) == 2) else 1.0
                        try:
                            desc.set_vertex_instance_normal(vi, unreal.Vector(sgn * pn[0], sgn * pn[1], sgn * pn[2]))
                        except Exception:
                            pass
                    try:
                        desc.set_vertex_instance_uv(vi, unreal.Vector2D(uv[0], uv[1]), 0)
                    except Exception:
                        pass
                    tri.append(vi)
                desc.create_triangle(grp, tri)
                ntris += 1
    if ntris == 0:
        # every poly of this bucket was dropped (NaN/extreme/stair-slice) -> an
        # EMPTY mesh whose serialized bounds are NaN and which renders nothing.
        # Don't ship it: delete the asset + signal the caller to skip its actor.
        try:
            ue.assets.delete_asset(full)
        except Exception:
            pass
        m("skip empty bucket %s (0 tris -> would ship NaN bounds)" % full)
        return None, 0
    sm.build_from_static_mesh_descriptions([desc])
    # allow_cpu_access keeps the vertex/index buffers resident so the COOKED
    # render data serializes finite bounds and downstream section reads work.
    try:
        sm.set_editor_property("allow_cpu_access", True)
    except Exception:
        pass
    bs = sm.get_editor_property("body_setup")
    if bs is None:
        sm.set_editor_property("body_setup", unreal.BodySetup())
        bs = sm.get_editor_property("body_setup")
    bs.set_editor_property("collision_trace_flag", unreal.CollisionTraceFlag.CTF_USE_COMPLEX_AS_SIMPLE)
    try:
        # the render mesh is one-sided now; keep the collision behaviour the
        # two-winding mesh had (blocks from both sides)
        bs.set_editor_property("double_sided_geometry", True)
    except Exception as ex:
        m("double_sided_geometry not set: %r" % ex)
    # build once more now that the body setup is as it ships: a new body guid, so the navigation collision (cached under that guid) is
    # made from a body that has its triangles (FR-Lucalis BSP_45, FR-TheObservatory BSP_3/6: EMPTY nav, the guard refused the pak)
    sm.build_from_static_mesh_descriptions([desc])
    ue.assets.save_asset(full)
    return sm, ntris

# remove the old single shell actor + old split actors (idempotent reruns)
for a in list(eas.get_all_level_actors()):
    if a.get_actor_label() == "COLLISION_WorldBSP" or a.get_actor_label().startswith("COLLISION_BSP_"):
        eas.destroy_actor(a)
MAP_BASE = PKG.rsplit("/", 1)[1].replace("-", "_")
total = 0
for i, (mpath, polys) in enumerate(sorted(by_mat.items(), key=lambda kv: -len(kv[1]))):
    name = "SM_%s_BSP_%d" % (MAP_BASE, i)
    sm, ntris = build_bucket_mesh(name, polys)
    total += ntris
    if sm is None:
        continue   # empty bucket (all polys dropped) -> no actor, no NaN mesh
    a = eas.spawn_actor_from_class(unreal.StaticMeshActor, unreal.Vector(0, 0, 0), unreal.Rotator(0, 0, 0))
    a.set_actor_label("COLLISION_BSP_%d" % i)
    a.set_mobility(unreal.ComponentMobility.STATIC)
    c = a.get_editor_property("static_mesh_component")
    c.set_editor_property("static_mesh", sm)
    mat = unreal.load_asset(mpath)
    if mat is not None and not isinstance(mat, unreal.MaterialInterface):
        m("bucket %d: '%s' is a %s, not a material" % (i, mpath, mat.get_class().get_name())); mat = None
    if mat is None:
        # resolved name matched a path that does not actually load -> without a
        # material the surface renders as WorldGridMaterial (checkerboard); use
        # the sandstone fallback instead so no surface is ever a checkerboard.
        mat = unreal.load_asset(FALLBACK)
        m("bucket %d: '%s' failed to load -> FALLBACK %s" % (i, mpath, FALLBACK))
    if mat:
        # The built mesh has a section but NO material slot.  A component
        # override alone does not survive: overrides beyond the mesh's slot
        # count are dropped on load, and the cooked client then draws the
        # section with the default material.  Bind a real slot on the mesh.
        try:
            sm.set_editor_property("static_materials", [unreal.StaticMaterial(material_interface=mat, material_slot_name="Slot0")])
            ue.assets.save_asset(sm.get_path_name().split(".")[0])
        except Exception as ex:
            m("bucket %d: could not bind material slot: %r" % (i, ex))
        c.set_material(0, mat)
        if len(sm.get_editor_property("static_materials")) != 1:
            m("bucket %d: WARNING mesh has %d material slots" % (i, len(sm.get_editor_property("static_materials"))))
    m("bucket %d: %s tris=%d mat=%s (loaded=%s)" % (i, name, ntris, mpath, mat is not None))
m("total tris=%d buckets=%d" % (total, len(by_mat)))
# BSP-CHECK: every poly of the level model is in a bucket mesh.  A poly left out is a piece of floor or wall the source has (FR-LavaGiant: the old
# stair rule took 2969 of 16483 triangles, among them the floor under 5 player starts; the pawn fell).  A few NaN polys are tolerated (0.5 %).
_np = sum(len(v) for v in by_mat.values())
_bad = SKIPPED["stair"] > 0 or SKIPPED["nan"] > max(2, int(0.005 * _np))
m("BSP-CHECK %s polys=%d skipped_nan=%d skipped_stair=%d" % ("FAIL" if _bad else "OK", _np, SKIPPED["nan"], SKIPPED["stair"]))
if STAIR_HITS:
    STAIR_HITS.sort(reverse=True)
    m("STAIR-DECONFLICT %s %d floor-like polys in the box of a stair/ramp/step-named mesh, area %.0f uu2, largest: %s" % (
        "DROPPED" if STAIR_DROP else "kept", len(STAIR_HITS), sum(h[0] for h in STAIR_HITS),
        " ".join("(%.0f,%.0f,%.0f)a=%.0f,nz=%.2f" % (h[1][0], h[1][1], h[1][2], h[0], h[2]) for h in STAIR_HITS[:8])))
_f = list(FACING.values())
m("facing: front=%d reversed=%d degenerate=%d twosided=%s" % (sum(1 for v in _f if v > 0), sum(1 for v in _f if v < 0), sum(1 for v in _f if v == 0), TWOSIDED))

# retire the old single collision mesh asset (superseded by the buckets)
old = COLL_DIR + "/" + MESH_NAME
if ue.asset_exists(old):
    ue.assets.delete_asset(old)
    m("deleted superseded %s" % MESH_NAME)

ok = ue.save_map(world, PKG)
m("save_map ok=%s" % ok)
m("done")
