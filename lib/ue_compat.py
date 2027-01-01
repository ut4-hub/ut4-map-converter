"""ue_compat.py -- the ONE place the mapport legs touch version-sensitive editor API.

Every leg does `import ue_compat as ue` and goes through it for the calls
whose home has moved between engine releases (editor subsystems vs the older
script libraries, map load/save, asset library, static-mesh build settings).
Supported: UE 5.8 (Python 3.11) and UE 5.9 (Python 3.13).  A source-level diff
of the two trees (tools/apiscan.sh) found no declaration changes in the API
the legs use, so today both versions take the same branch; the indirection is
what lets a 5.9/6.0 difference found at runtime be fixed here once instead of
in ~45 legs.  Keep this module free of map logic.

  ue.VERSION            (major, minor) of the running editor
  ue.at_least(5, 9)     version gate for call sites that must differ
  ue.actors()           EditorActorSubsystem (or the EditorLevelLibrary shim)
  ue.assets             EditorAssetLibrary
  ue.asset_exists(p)    existence check for legs (never does_asset_exist: see the note at the function)
  ue.scan_map_folders() registry scan of /Game/Maps, /Game/maps and the map-local folders (once per session)
  ue.load_map / save_map / new_blank_map
  ue.static_mesh_lib()  StaticMeshEditorSubsystem, else EditorStaticMeshLibrary
                        (editor subsystems do not exist in a commandlet)
  ue.editor_world()
"""
import os, re, sys
import unreal

def _detect():
    try:
        s = str(unreal.SystemLibrary.get_engine_version())
        m = re.match(r"(\d+)\.(\d+)", s)
        if m:
            return (int(m.group(1)), int(m.group(2)))
    except Exception:
        pass
    m = re.match(r"(\d+)\.(\d+)", os.environ.get("MAPPORT_UE_VERSION", ""))
    return (int(m.group(1)), int(m.group(2))) if m else (5, 8)

VERSION = _detect()
PYTHON = sys.version_info[:2]

def at_least(major, minor):
    return VERSION >= (major, minor)

class _LevelLibraryActors(object):
    """EditorActorSubsystem surface on top of the deprecated EditorLevelLibrary,
    for an engine/run mode where the subsystem is unavailable."""
    def get_all_level_actors(self):
        return unreal.EditorLevelLibrary.get_all_level_actors()
    def spawn_actor_from_class(self, cls, location=unreal.Vector(0, 0, 0), rotation=unreal.Rotator(0, 0, 0), *a, **k):
        return unreal.EditorLevelLibrary.spawn_actor_from_class(cls, location, rotation)
    def destroy_actor(self, actor):
        return unreal.EditorLevelLibrary.destroy_actor(actor)

_actors = None
def actors():
    global _actors
    if _actors is None:
        sub = None
        try:
            sub = unreal.get_editor_subsystem(unreal.EditorActorSubsystem)
        except Exception:
            sub = None
        _actors = sub if sub is not None else _LevelLibraryActors()
    return _actors

assets = unreal.EditorAssetLibrary

# ---- asset existence ---------------------------------------------------------
# NEVER call does_asset_exist directly in a leg: it answers from the asset registry, and in a commandlet the registry does
# not know (a) folders it has not scanned and (b) anything under /Game/maps when the tree also has /Game/Maps (names are
# case-blind, the Linux disk is not): an asset there reads as absent until something loads it.  That silently skipped
# relocations (FR-8-Ball-v02), material upgrades (FR-D-Day-v3) and is how import_map2 drops an override without a line.
# asset_exists() = registry, then a one-time scan of the map's folders, then a registry lookup, then the file on disk
# (case-blind per folder) plus a load.  scan_map_folders() is the prelude; asset_exists() runs it by itself once.
_scan_state = {"done": False, "paths": []}

def _content_dir():
    return str(unreal.Paths.convert_relative_path_to_full(unreal.Paths.project_content_dir()))

def map_local_folders():
    """/Game/Maps/<folder> and /Game/maps/<folder> (both spellings) for every map-local folder the map's dump references
    (MAPPORT_JSON) and for the map itself (MAPPORT_OUTPKG); community paks keep their assets under /Game/maps/<other name>/."""
    names = []
    short = os.environ.get("MAPPORT_OUTPKG", "").rsplit("/", 1)[-1]
    if short:
        names.append(short)
    try:
        jp = os.environ.get("MAPPORT_JSON", "")
        if jp and os.path.exists(jp):
            txt = open(jp, encoding="utf-8", errors="replace").read()
            for d in set(re.findall(r'(?:UnrealTournament/Content|/Game)/[Mm]aps/([^/"\\.]+)/', txt)):
                if d.lower() not in [x.lower() for x in names]:
                    names.append(d)
    except Exception:
        pass
    out = []
    for n in names:
        out += ["/Game/Maps/" + n, "/Game/maps/" + n]
    return out

def scan_map_folders(extra=(), force=False):
    """Once per editor session: scan into the asset registry every top-level content folder whose name collides with
    another one when case is ignored (Maps / maps), the map-local folders (map_local_folders) and `extra`.
    -> the list of scanned paths."""
    if _scan_state["done"] and not force and not extra:
        return _scan_state["paths"]
    paths = list(extra)
    try:
        tops = [d for d in os.listdir(_content_dir()) if os.path.isdir(os.path.join(_content_dir(), d))]
        low = {}
        for d in tops:
            low.setdefault(d.lower(), []).append(d)
        for k, ds in low.items():
            if len(ds) > 1 or k == "maps":
                paths += ["/Game/" + d for d in ds]
    except Exception:
        pass
    paths += map_local_folders()
    paths = sorted(set(paths))
    try:
        unreal.AssetRegistryHelpers.get_asset_registry().scan_paths_synchronous(paths, True)
        unreal.log("UE_COMPAT: asset registry scanned: %s" % ", ".join(paths))
    except Exception as ex:
        unreal.log_warning("UE_COMPAT: asset registry scan failed %r" % (ex,))
    _scan_state["done"] = True; _scan_state["paths"] = paths
    return paths

def _disk_file(pkg):
    """file of a /Game package; a folder or file name that is not there in this spelling is matched ignoring case, and
    every spelling of a folder is tried (Maps and maps both exist) -> path or None"""
    parts = pkg[len("/Game/"):].split("/")
    def walk(cur, i):
        last = i == len(parts) - 1
        want = [parts[i] + ".uasset", parts[i] + ".umap"] if last else [parts[i]]
        cands = [c for c in want if os.path.exists(os.path.join(cur, c))]
        try:
            lc = [c.lower() for c in want]
            cands += [n for n in os.listdir(cur) if n.lower() in lc and n not in cands]
        except Exception:
            pass
        for c in cands:
            nxt = os.path.join(cur, c)
            if last:
                if os.path.isfile(nxt): return nxt
            elif os.path.isdir(nxt):
                r = walk(nxt, i + 1)
                if r: return r
        return None
    return walk(_content_dir(), 0)

def asset_exists(path):
    """does this asset exist?  Use this in every leg instead of does_asset_exist (see above)."""
    path = str(path or "")
    if not path:
        return False
    try:
        if assets.does_asset_exist(path):
            return True
    except Exception:
        pass
    d, _, n = path.rpartition("/")
    pkg = (d + "/" if d else "") + n.split(".")[0].split(":")[0]
    if not pkg.startswith("/Game/"):
        return False
    try:
        if not _scan_state["done"]:
            scan_map_folders()
            if assets.does_asset_exist(path):
                return True
        if len(unreal.AssetRegistryHelpers.get_asset_registry().get_assets_by_package_name(pkg)) > 0:
            return True
        if _disk_file(pkg) is not None:
            return unreal.load_asset(pkg) is not None
    except Exception:
        pass
    return False

def compile_material(mat, log=None):
    """MaterialEditingLibrary.recompile_material for legs that may run without a renderer (-nullrhi).  The engine passes the graph edits on to
    the material BEFORE it refuses ("this editor has no renderer"), so only the shader compile is missing and the bake and the cook do that.
    Exactly this refusal is accepted; every other error is raised.  Uncaught it ended the liquid/glass leg and the visible-mesh check of every map that needed a new material."""
    try:
        unreal.MaterialEditingLibrary.recompile_material(mat)
    except RuntimeError as ex:
        if "no renderer" not in str(ex):
            raise
        if log: log("  shader compile of %s left to the bake/cook (no renderer in this editor)" % mat.get_name())

def expected_sampler_type(tex):
    """The sampler type the engine wants on a TextureSample of this texture (UMaterialExpressionTextureBase::GetSamplerTypeForTexture), or None
    when the texture class / compression is one this does not judge.  UE 4.15 let a wrong sampler type through; 5.x refuses to compile the
    material ("Sampler type is Normal, should be Color for <tex>"): the cooked client then draws the default material."""
    if tex is None: return None
    try:
        comp = str(tex.get_editor_property("compression_settings")).rsplit(".", 1)[-1].split(":")[0].strip("<> ")
        srgb = bool(tex.get_editor_property("srgb"))
    except Exception:
        return None
    T = unreal.MaterialSamplerType
    if comp == "TC_NORMALMAP": return T.SAMPLERTYPE_NORMAL
    if comp == "TC_GRAYSCALE": return T.SAMPLERTYPE_GRAYSCALE if srgb else T.SAMPLERTYPE_LINEAR_GRAYSCALE
    if comp in ("TC_ALPHA", "TC_DISTANCE_FIELD_FONT"): return T.SAMPLERTYPE_ALPHA
    if comp == "TC_MASKS": return T.SAMPLERTYPE_MASKS
    if comp in ("TC_DEFAULT", "TC_HDR", "TC_HDR_COMPRESSED", "TC_BC7", "TC_LOW_QUALITY", "TC_EDITOR_ICON"):
        return T.SAMPLERTYPE_COLOR if srgb else T.SAMPLERTYPE_LINEAR_COLOR
    return None

def sampler_mismatches(material):
    """[(expression, texture path, wrong type, wanted type)] of the Material's own TextureSample / TextureSampleParameter nodes (not those inside
    called material functions).  A node that takes its texture from an input (texture is None) is skipped."""
    out = []
    try: exprs = unreal.MaterialEditingLibrary.get_material_expressions(material)
    except Exception: return out
    for e in exprs:
        try:
            if "Texture" not in e.get_class().get_name(): continue
            tex = e.get_editor_property("texture"); cur = e.get_editor_property("sampler_type")
        except Exception:
            continue
        want = expected_sampler_type(tex)
        if want is not None and cur != want:
            out.append((e, tex.get_path_name(), cur, want))
    return out

def fix_sampler_types(material, log=None):
    """Set the sampler type of every mismatching node of the material to what its texture needs; -> number changed.  Only for a COPY (a stock
    material is shipped by the base pak and is never edited in place).  The caller saves the asset."""
    n = 0
    for e, tp, cur, want in sampler_mismatches(material):
        e.set_editor_property("sampler_type", want); n += 1
        if log: log("  sampler type of %s.%s %s -> %s for %s" % (material.get_name(), e.get_name(), str(cur).rsplit(".", 1)[-1], str(want).rsplit(".", 1)[-1], tp))
    return n

RELOC_TAG = "MatFixSrc"

def reloc_target(src, folder="/Game/RecoveredMaps/MatFix"):
    """-> (package for the shippable copy of src, does a copy of THIS src exist there already).  The folder is shared by all maps and the copies
    keep the short name, so two sources with one short name (a texture and a material 'graf01' of one map; 'Streetlamp' of two maps) got one
    copy: the second user was bound to the first one's asset, or the leg died on the wrong type.  A copy carries its source in a tag; another source gets its own name."""
    src = str(src).split(".")[0]; leaf = src.rsplit("/", 1)[-1]
    want = "%s/%s" % (folder, leaf); alt = reloc_alt_name(src, folder)
    for dst in (want, alt):
        if not asset_exists(dst):
            continue
        a = unreal.load_asset(dst); s = unreal.load_asset(src)
        tag = str(assets.get_metadata_tag(a, RELOC_TAG) or "") if a is not None else ""
        if tag.lower() == src.lower():
            return dst, True
        if not tag and dst == want and a is not None and (s is None or a.get_class() == s.get_class()):
            return dst, True                      # a copy from before the tag: same name and same class
        if dst == alt:
            return dst, True
    return (alt if asset_exists(want) else want), False

def reloc_alt_name(src, folder="/Game/RecoveredMaps/MatFix"):
    import hashlib
    src = str(src).split(".")[0]
    return "%s/%s_%s" % (folder, src.rsplit("/", 1)[-1], hashlib.sha1(src.lower().encode()).hexdigest()[:8])

def reloc_mark(dst, src):
    try: assets.set_metadata_tag(unreal.load_asset(dst), RELOC_TAG, str(src).split(".")[0])
    except Exception: pass

def load_map(pkg):
    return unreal.EditorLoadingAndSavingUtils.load_map(pkg)

def save_map(world, pkg):
    return unreal.EditorLoadingAndSavingUtils.save_map(world, pkg)

def new_blank_map(save_existing=False):
    return unreal.EditorLoadingAndSavingUtils.new_blank_map(save_existing)

def static_mesh_lib():
    """StaticMeshEditorSubsystem that WORKS under -run=pythonscript.
    In a commandlet get_editor_subsystem() returns None, and the deprecated
    EditorStaticMeshLibrary forwards to that same missing subsystem: every call
    is then a silent no-op (getters return defaults, setters change nothing --
    this is how recovered meshes never got a lightmap UV channel and baked
    black).  A directly constructed subsystem object has no such dependency."""
    try:
        s = unreal.get_editor_subsystem(unreal.StaticMeshEditorSubsystem)
        if s is not None:
            return s
    except Exception:
        pass
    try:
        return unreal.new_object(unreal.StaticMeshEditorSubsystem)
    except Exception:
        return unreal.EditorStaticMeshLibrary

def zero_normal_fraction(sm):
    """Share of a mesh's vertex normals that are zero-length, read from the
    built render data (the mesh description has no normal accessors in script).
    Vertices that only belong to zero-area triangles are left out: they have no
    normal by construction and cover no texel (an 8-triangle BSP bucket with a
    few sliver faces read 29 % zero after a correct rebuild)."""
    tot = zero = 0
    for sec in range(max(1, sm.get_num_sections(0))):
        try:
            verts, tris, normals, _u, _tg = unreal.ProceduralMeshLibrary.get_section_from_static_mesh(sm, 0, sec)
        except Exception:
            continue
        real = None
        try:
            real = [False] * len(verts)
            for i in range(0, len(tris) - 2, 3):
                a, b, c = verts[tris[i]], verts[tris[i + 1]], verts[tris[i + 2]]
                ux, uy, uz = b.x - a.x, b.y - a.y, b.z - a.z; vx, vy, vz = c.x - a.x, c.y - a.y, c.z - a.z
                cx, cy, cz = uy * vz - uz * vy, uz * vx - ux * vz, ux * vy - uy * vx
                if cx * cx + cy * cy + cz * cz > 4.0:          # triangle area > 1 uu^2
                    real[tris[i]] = real[tris[i + 1]] = real[tris[i + 2]] = True
        except Exception:
            real = None
        for k, n in enumerate(normals):
            if real is not None and k < len(real) and not real[k]:
                continue
            tot += 1
            if n.x * n.x + n.y * n.y + n.z * n.z < 0.25:
                zero += 1
    return (zero / float(tot)) if tot else 0.0

# ---- whose asset is it? ------------------------------------------------------
# The editor content tree is SHARED by every map on a build host, and the client's base pak ships the stock assets.
# A leg may write an asset in place only when the converter built it; a change one of our legs needs on an original
# of the tree has to become a map-local copy under /Game/RecoveredMaps/ with the map's components repointed
# (collision_localize.py does that), never an edit of the tree file.  2026-12-24: the author-UV leg, bake prep behind
# it and force_collision rewrote several hundred stock meshes in place; every later map on the host inherited them.
_stock_pkgs = None
def stock_packages():
    """Packages of the stock editor tree: MAPPORT_TREE_STOCK_LIST or $MAPPORT_WORK/tree_stock_packages.txt, one
    /Game/... package per line (made from the pristine snapshot of the tree; tools/batch59/tree_guard.py notes).
    Empty when the file is absent: then only the import-source test below applies."""
    global _stock_pkgs
    if _stock_pkgs is None:
        _stock_pkgs = set()
        f = os.environ.get("MAPPORT_TREE_STOCK_LIST") or os.path.join(os.environ.get("MAPPORT_WORK", ""), "tree_stock_packages.txt")
        try:
            with open(f, encoding="utf-8", errors="replace") as fh:
                _stock_pkgs = {l.strip() for l in fh if l.startswith("/Game/")}
        except Exception:
            pass
    return _stock_pkgs

def visible_zero_normal_meshes(actors=None, log=None):
    """[(package path, zero-normal share)] of every VISIBLE static mesh in use (components of the loaded level's actors) whose share of zero-length normals is above
    25 %.  The one test of rebake_prep.py (PREP-CHECK / ZN-LEFT) and of zn_precheck.py (the early WRONG-HOST check of a host with read-only content)."""
    out = []; seen = set()
    for a in (actors if actors is not None else globals()["actors"]().get_all_level_actors()):
        for c in a.get_components_by_class(unreal.StaticMeshComponent):
            mm = c.static_mesh
            if not mm: continue
            pp = mm.get_path_name()
            if pp in seen: continue
            seen.add(pp)
            try:
                if not (c.is_visible() and not c.get_editor_property("hidden_in_game")): continue
                zf = zero_normal_fraction(mm)
                if zf > 0.25: out.append((pp.split(".")[0], zf))
            except Exception as ex:
                if log: log("normal check error %s %r" % (pp, ex))
    return out

def asset_unwritable(pkg):
    """"" when the asset's file can be rewritten here, else the reason (a read-only mount accepts no write at all, not even a temporary file next to it)."""
    import tempfile
    _root = unreal.Paths.convert_relative_path_to_full(unreal.Paths.project_content_dir())
    f = os.path.join(_root, str(pkg).split(".")[0][len("/Game/"):] + ".uasset")
    try:
        import case_fold; f = case_fold.asset_file(_root, str(pkg).split(".")[0])
    except ImportError: pass
    if not os.path.isfile(f): return "its file is not on disk"
    try:
        with tempfile.TemporaryFile(dir=os.path.dirname(f)): pass
        with open(f, "r+b"): pass
    except OSError as ex: return "read-only content here (%s)" % (ex.strerror or ex)
    return ""

def converter_built(pkg, asset=None):
    """May a leg write this asset in place?  True only for an asset the converter built:
      * under /Game/RecoveredMaps/, or
      * not a stock package (stock_packages()) and without an import source file.  Every imported original of the
        tree names its source (asset_import_data, an .FBX path); a mesh the pipeline built from a description has
        none (probe: host-a takeover/usage/own_probe.txt).  Six stock meshes without import data exist
        (SM_LiftBasic, SM_TeamDeco_BoostPad, crown, ...): the stock list covers those.
    pkg is the package path (/Game/X/Y; an object path is accepted).  Anything unreadable counts as NOT ours."""
    pkg = str(pkg).split(".")[0]
    if pkg.startswith("/Game/RecoveredMaps/"): return True
    if not pkg.startswith("/Game/"): return False
    if pkg in stock_packages(): return False
    try:
        if asset is None: asset = unreal.load_asset(pkg)
        if asset is None: return False
        try:
            d = asset.get_editor_property("asset_import_data")
        except Exception:
            return True                      # a class without import data (materials): the stock list is the only test
        return not (d is not None and d.get_first_filename())
    except Exception:
        return False

def _unshared_copy(sm, folder, name):
    """Temporary copy of a mesh with one vertex per triangle corner, keeping UV channels."""
    sms = static_mesh_lib()
    if asset_exists(folder + "/" + name):
        assets.delete_asset(folder + "/" + name)
    u = unreal.AssetToolsHelpers.get_asset_tools().create_asset(name, folder, unreal.StaticMesh, None)
    d = sm.get_static_mesh_description(0); nuv = sms.get_num_uv_channels(sm, 0)
    g = u.create_static_mesh_description(); grp = g.create_polygon_group()
    src_tris = []; nt = d.get_triangle_count(); t = 0; seen = 0
    while seen < nt and t < nt * 4 + 16:
        tid = unreal.TriangleID(t); t += 1
        if not d.is_triangle_valid(tid):
            continue
        seen += 1
        vis = list(d.get_triangle_vertex_instances(tid)); ins = []
        for vi in vis:
            nv = g.create_vertex(); g.set_vertex_position(nv, d.get_vertex_position(d.get_vertex_instance_vertex(vi)))
            ni = g.create_vertex_instance(nv); g.set_vertex_instance_uv(ni, d.get_vertex_instance_uv(vi, 0), 0); ins.append(ni)
        g.create_triangle(grp, ins); src_tris.append(vis)
    u.build_from_static_mesh_descriptions([g])
    if nuv >= 2:
        while sms.get_num_uv_channels(u, 0) < nuv:
            if not sms.add_uv_channel(u, 0):
                break
        g2 = u.get_static_mesh_description(0)
        for i, vis in enumerate(src_tris):                 # triangle ids of the copy follow creation order
            tgt = list(g2.get_triangle_vertex_instances(unreal.TriangleID(i)))
            for ch in range(1, nuv):
                for a, b in zip(vis, tgt):
                    g2.set_vertex_instance_uv(b, d.get_vertex_instance_uv(a, ch), ch)
        u.build_from_static_mesh_descriptions([g2])
    return u

def mesh_cas_unreadable(sm):
    """True for a mesh whose collision is the render triangles only (complex-as-simple, no simple shape) and that lacks
    allow_cpu_access.  Such a mesh gives Recast no walkable surface (SteakIsland, same level and path step: unchanged 2 of 13
    starts on the nav mesh, double_sided_geometry alone 2 of 13, allow_cpu_access alone 13 of 13) and is suspected of
    letting pawns through in the cooked client (BrokenStreet Tentacle2_N: not tested).  Anything unreadable counts as fine."""
    try:
        bs = sm.get_editor_property("body_setup")
        if bs is None or "COMPLEX_AS_SIMPLE" not in str(bs.get_editor_property("collision_trace_flag")).upper(): return False
        ag = bs.get_editor_property("agg_geom")
        if sum(len(ag.get_editor_property(k)) for k in ("convex_elems", "box_elems", "sphere_elems", "sphyl_elems")): return False
        return not sm.get_editor_property("allow_cpu_access")
    except Exception:
        return False

def set_cas_readable(sm):
    """Set allow_cpu_access on a complex-only mesh (see mesh_cas_unreadable); True if changed.  The caller saves the asset.
    The flag touches no UVs or lightmap data."""
    if not mesh_cas_unreadable(sm): return False
    sm.set_editor_property("allow_cpu_access", True)
    return True

def clone_with_normals(sm, suffix="_N"):
    """A mesh built with build_from_static_mesh_descriptions has ZERO-LENGTH
    vertex normals (no script API sets them, and no rebuild of that asset
    recomputes them): it rasterises, but Lightmass shades with N.L = 0 and
    bakes it black.  The one route that works from script: copy its LOD into
    a FRESH static mesh asset (set_lod_from_static_mesh), whose default build
    settings recompute normals.  Returns the new mesh (same folder, name +
    suffix) carrying the material slots, lightmap fields and the
    complex-collision flags; the caller repoints components and saves."""
    sms = static_mesh_lib()
    path = sm.get_path_name().split(".")[0]; folder, name = path.rsplit("/", 1)
    new_path = folder + "/" + name + suffix
    if asset_exists(new_path):
        assets.delete_asset(new_path)
    f = unreal.AssetToolsHelpers.get_asset_tools().create_asset(name + suffix, folder, unreal.StaticMesh, None)
    sms.set_lod_from_static_mesh(f, 0, sm, 0, True)
    left = zero_normal_fraction(f)          # a few per cent stay zero: corners of zero-area triangles
    if left > 0.25:
        # Meshes whose triangles SHARE vertices (the landscape grid) keep zero normals even in a
        # fresh clone; the same geometry with one vertex per corner does not (measured).  Build
        # that unshared copy (all UV channels carried over) and clone from it instead.
        u = _unshared_copy(sm, folder, name + "_U")
        sms.set_lod_from_static_mesh(f, 0, u, 0, True)
        assets.delete_asset(folder + "/" + name + "_U")
        left = zero_normal_fraction(f)
        if left > 0.25:
            raise RuntimeError("clone still has %.0f%% zero normals" % (100 * left))
    try:
        if len(f.static_materials) != len(sm.static_materials):
            f.set_editor_property("static_materials", list(sm.static_materials))
    except Exception:
        pass
    for k in ("light_map_coordinate_index", "light_map_resolution", "allow_cpu_access"):
        try: f.set_editor_property(k, sm.get_editor_property(k))
        except Exception: pass
    try:
        b0 = sm.get_editor_property("body_setup")
        if f.get_editor_property("body_setup") is None:
            f.set_editor_property("body_setup", unreal.BodySetup())
        b1 = f.get_editor_property("body_setup")
        for k in ("collision_trace_flag", "double_sided_geometry"):
            b1.set_editor_property(k, b0.get_editor_property(k))
    except Exception:
        pass
    set_cas_readable(f)         # complex-only clone: nav mesh and cooked pawn collision need both flags
    return f

def author_lightmap_uvs(sm, res, pad=2):
    """Give a converter-built static mesh a real lightmap UV channel (index 1).
    The engine generator cannot do it for these meshes (no source model; see
    lightmap_unwrap.py), so the charts are computed here and written into the
    mesh description.  Returns a stats dict; raises on failure.  The caller
    saves the asset."""
    import lightmap_unwrap
    sms = static_mesh_lib()
    while sms.get_num_uv_channels(sm, 0) < 2:
        if not sms.add_uv_channel(sm, 0):
            raise RuntimeError("add_uv_channel failed")
    d = sm.get_static_mesh_description(0)
    tris, corners = [], []
    nt = d.get_triangle_count(); t = 0; seen = 0
    while seen < nt and t < nt * 4 + 16:           # triangle ids can be sparse
        tid = unreal.TriangleID(t); t += 1
        if not d.is_triangle_valid(tid):
            continue
        seen += 1
        vis = list(d.get_triangle_vertex_instances(tid))
        ps = []
        for vi in vis:
            v = d.get_vertex_position(d.get_vertex_instance_vertex(vi)); ps.append((v.x, v.y, v.z))
        tris.append(tuple(ps)); corners.append(vis)
    while True:
        try:
            uvs, st = lightmap_unwrap.unwrap(tris, int(res), pad); break
        except ValueError:                         # more charts than texels: a bigger lightmap, up to 2048
            if int(res) >= 2048: raise
            res = int(res) * 2
    done = {}; conflicts = 0
    for vis, tuv in zip(corners, uvs):
        for vi, (u, v) in zip(vis, tuv):
            k = vi.id_value
            if k in done and (abs(done[k][0] - u) > 1e-6 or abs(done[k][1] - v) > 1e-6):
                conflicts += 1                     # corner shared by two charts: last one wins (a seam artefact)
            done[k] = (u, v)
            d.set_vertex_instance_uv(vi, unreal.Vector2D(u, v), 1)
    sm.build_from_static_mesh_descriptions([d])
    sm.set_editor_property("light_map_coordinate_index", 1)
    sm.set_editor_property("light_map_resolution", int(res))
    n = sms.get_num_uv_channels(sm, 0)
    if n < 2:
        raise RuntimeError("mesh still has %d uv channel(s) after rebuild" % n)
    st.update({"tris": len(tris), "shared_corner_conflicts": conflicts, "uv_channels": n})
    return st

def editor_world():
    try:
        s = unreal.get_editor_subsystem(unreal.UnrealEditorSubsystem)
        if s is not None:
            return s.get_editor_world()
    except Exception:
        pass
    return unreal.EditorLevelLibrary.get_editor_world()

# ---- physics scene in a commandlet -------------------------------------------
# A `-run=pythonscript` commandlet never ticks, so the asset compilation a map load starts is never finished on the game
# thread and the level's StaticMeshComponents have NO physics body: line traces, sweeps and overlap queries return
# nothing for them (FR-BrokenStreet: 0 of 400 StaticMeshActors answered a trace through their own bounds; a second
# load_map changed nothing; after the flush below 396 of 400).  Call this after EVERY load_map and before the first
# query of a leg that runs under run_editor.sh.  Returns (answering, tested): tested = up to `sample` StaticMeshActors
# with collision enabled, answering = how many a complex line trace through their bounds hits.  It changes no asset.
PROBE_OFFSETS = ((0.0, 0.0), (0.5, 0.5), (-0.5, -0.5), (0.5, -0.5), (-0.5, 0.5))

def _collides(a):
    # an actor or component with collision switched off never answers a trace: not evidence that the scene is missing
    try:
        if not a.get_actor_enable_collision(): return False
        c = a.get_editor_property("static_mesh_component")
        return "NO_COLLISION" not in str(c.get_collision_enabled())
    except Exception:
        return True

def world_ready_for_traces(world, log=None, sample=400):
    def census():
        n = hit = 0
        for a in actors().get_all_level_actors():
            if a.get_class().get_name() != "StaticMeshActor": continue
            try:
                o, e = a.get_actor_bounds(True)
            except Exception:
                continue
            if e.x < 1.0 and e.y < 1.0: continue
            if not _collides(a): continue
            n += 1
            # the centre line misses a ring, an arch or a frame: four more lines at half the extent, each way
            if any(unreal.SystemLibrary.line_trace_single(world, unreal.Vector(o.x + dx * e.x, o.y + dy * e.y, o.z + e.z + 50.0),
                                                          unreal.Vector(o.x + dx * e.x, o.y + dy * e.y, o.z - e.z - 50.0),
                                                          unreal.TraceTypeQuery.TRACE_TYPE_QUERY1, True, [], unreal.DrawDebugTrace.NONE, False)
                   for dx, dy in PROBE_OFFSETS):
                hit += 1
            if n >= sample: break
        return hit, n
    def vol_census():
        # brush bodies (volumes): how many are found by an overlap query at their own bounds centre
        n = hit = 0
        ot = [unreal.ObjectTypeQuery.OBJECT_TYPE_QUERY1, unreal.ObjectTypeQuery.OBJECT_TYPE_QUERY2]
        for a in actors().get_all_level_actors():
            if not isinstance(a, unreal.Volume): continue
            try:
                o, e = a.get_actor_bounds(False)
                got = unreal.SystemLibrary.sphere_overlap_actors(world, o, 1.0, ot, unreal.Volume, []) or []
            except Exception:
                continue
            n += 1
            if a in got: hit += 1
        return hit, n
    v0 = vol_census()
    h0, n0 = census()
    err = ""
    try:
        unreal.AutomationLibrary.finish_loading_before_screenshot()   # flushes async loading and FAssetCompilingManager
    except Exception as ex:
        err = " (flush failed: %r)" % (ex,)
    h1, n1 = census(); v1 = vol_census()
    if log:
        log("collision scene: %d of %d colliding StaticMeshActors answer a trace through their bounds after load, %d of %d after the compile flush%s; volumes found by an overlap at their centre %d of %d -> %d of %d" % (h0, n0, h1, n1, err, v0[0], v0[1], v1[0], v1[1]))
    return h1, n1

# ---- class paths ------------------------------------------------------------
# Native classes move between modules across engine releases (5.9 moved the
# Cascade classes out of Engine: /Script/Engine.Emitter is now
# /Script/CascadeRuntime.Emitter).  Package loading follows core redirects, but
# load_class() and T3D "Class=" text do not, so every class path taken from a
# dump or from mapsrc goes through here.
_cls_path = {}
def resolve_class_path(cp):
    """-> a class path that loads in THIS engine (unchanged when it already does,
    or when nothing better is known)."""
    if not cp or not cp.startswith("/Script/"):
        return cp
    r = _cls_path.get(cp)
    if r is not None:
        return r
    r = cp
    try:
        ok = unreal.load_class(None, cp) is not None
    except Exception:
        ok = False
    if not ok:
        name = cp.rsplit(".", 1)[-1]
        c = getattr(unreal, name, None)
        try:
            if c is not None:
                r = c.static_class().get_path_name()
        except Exception:
            r = cp
    _cls_path[cp] = r
    return r

def load_class(cp):
    try:
        return unreal.load_class(None, resolve_class_path(cp))
    except Exception:
        return None

def fix_t3d_classes(text):
    """rewrite every `Class=/Script/Module.Name` in T3D text to the path that
    exists in this engine; returns (text, {old: new})"""
    changed = {}
    for cp in set(re.findall(r"Class=(/Script/[A-Za-z0-9_]+\.[A-Za-z0-9_]+)", text)):
        n = resolve_class_path(cp)
        if n != cp:
            changed[cp] = n
    for a, b in changed.items():
        text = re.sub(r"Class=" + re.escape(a) + r"(?![A-Za-z0-9_])", "Class=" + b, text)
    return text, changed

def banner():
    return "engine %d.%d python %d.%d" % (VERSION[0], VERSION[1], PYTHON[0], PYTHON[1])
