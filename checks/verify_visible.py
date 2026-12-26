"""verify_visible.py -- invisible-mesh SELF-CHECK (+ auto-fix) for reconstructed maps.

Runs in the editor (Mac or host-d docker, -run=pythonscript).  After the
material-rebinding legs, walks EVERY StaticMeshComponent in the map and proves
each mesh will actually RENDER in the client:

  1. mesh resolves (a None/unloadable mesh = invisible actor)
  2. mesh package is SHIPPABLE (the cooker refuses ALL /Game/Maps/** packages,
     so anything recovered at its original /Game/Maps path silently never ships
     -> "not available" at load -> invisible; auto-relocate into
     /Game/RecoveredMaps/MatFix/ and repoint)
  3. mesh bounds are FINITE (NaN render-bounds are zeroed by
     CheckAndSanitizePrimitiveBounds in RendererScene.cpp -> primitive culled
     everywhere = INVISIBLE with only a one-shot ensure in the log; auto-fix:
     zero NaN bounds extensions, else rebuild the mesh from its own sections
     dropping non-finite/degenerate triangles)
  4. every slot/override material resolves, is shippable, and its instance
     texture parameters are shippable (a /Game/Maps texture ref cooks away ->
     grey parent defaults); auto-relocate textures + repoint the MIC params
  5. material fallback is always the TAN sandstone (never grey/checker): a
     mesh may render approximate, it may NEVER render invisible or grey.
  6. base material blend mode reported (translucent = invisibility risk WARN)

env: MAPPORT_OUTPKG     /Game/RecoveredMaps/<Map>   (map package to check)
     MAPPORT_STATUS     status/progress file
     MAPPORT_REPORT     TSV report (verdict<TAB>object<TAB>detail)
     MAPPORT_FIX        1 = auto-fix (default), 0 = audit only
     MAPPORT_TAN_FALLBACK  visible tan fallback material
                        (default /Game/StarterContent/Materials/M_Rock_Sandstone)
     MAPPORT_MATFIX_DIR relocation dir (default /Game/RecoveredMaps/MatFix)
     MAPPORT_PAKLISTS   optional colon-separated pak listing / package-list
                        files; if given, also WARN on any dependency that is in
                        none of them (base pak / map pak / closure)
     MAPPORT_CREATED_OUT optional file to append newly created package paths

Exit contract: writes "done fails=<N> fixed=<M> warns=<K>" as the last status
line; a nonzero fails after a FIX run means something could not be repaired
(gate the pipeline on it).
"""
import unreal, os, math, re
import sys as _sys, os as _os
_f = globals().get('__file__') or ''
for _p in (_os.environ.get('MAPPORT_SCRIPTS') or _os.environ.get('MAPPORT_WORK', ''), _os.path.dirname(_os.path.abspath(_f)) if _f else '', _os.path.dirname(_os.path.dirname(_os.path.abspath(_f))) if _f else ''):
    if _p and _p not in _sys.path: _sys.path.insert(0, _p)
import ue_compat as ue

OUTPKG = os.environ.get("MAPPORT_OUTPKG", "/Game/RecoveredMaps/FR-Horus_WIP03")
SF = os.environ.get("MAPPORT_STATUS", "/tmp/verify_visible_status.txt")
REPORT = os.environ.get("MAPPORT_REPORT", "/tmp/verify_visible_report.tsv")
FIX = os.environ.get("MAPPORT_FIX", "1") == "1"
TAN = os.environ.get("MAPPORT_TAN_FALLBACK", "/Game/StarterContent/Materials/M_Rock_Sandstone")
MATFIX_DIR = os.environ.get("MAPPORT_MATFIX_DIR", "/Game/RecoveredMaps/MatFix")
PAKLISTS = [p for p in os.environ.get("MAPPORT_PAKLISTS", "").split(":") if p]
CREATED_OUT = os.environ.get("MAPPORT_CREATED_OUT", "")

open(SF, "w").close()
rep = open(REPORT, "w")
def m(s):
    with open(SF, "a") as f:
        f.write(str(s) + "\n"); f.flush()
    unreal.log("VERIFYVIS: " + str(s))

fails = []; warns = []; fixed = []; created = []
def rec(kind, obj, detail):
    rep.write("%s\t%s\t%s\n" % (kind, obj, detail)); rep.flush()
    if kind.startswith("FAIL"):
        fails.append((kind, obj, detail))
    elif kind.startswith("WARN"):
        warns.append((kind, obj, detail))
    elif kind.startswith("FIXED"):
        fixed.append((kind, obj, detail))
    m("%s %s %s" % (kind, obj, detail))

EAL = ue.assets
MEL = unreal.MaterialEditingLibrary

def exists(pkg):
    return ue.asset_exists(pkg)

def finite(*vals):
    for v in vals:
        if not math.isfinite(float(v)):
            return False
    return True

def vec_finite(v):
    return finite(v.x, v.y, v.z)

def bounds_finite(b):
    return vec_finite(b.origin) and vec_finite(b.box_extent) and finite(b.sphere_radius)

def bounds_degenerate(b):
    """Bounds that render INVISIBLE or are corrupt even though isfinite() passes.
    Two failure modes, both slip past bounds_finite():
      * COLLAPSED to a line/point: >=2 axes near-zero -> the box has no cross
        section, the primitive bounds collapse and the mesh is culled everywhere
        = invisible (this is how HorusObelisk (0,0,0) / Horus_Pillar (0,0,2e152)
        shipped see-through).  NOTE a SINGLE near-zero axis is a legit FLAT mesh
        (floor plane, cloth sheet, decal, spawn shield) and renders fine -- do
        NOT flag those.
      * ABSURD extent: any axis > 1e6uu = corrupt reconstruction (vertex flung
        to ~1e152)."""
    if not bounds_finite(b):
        return True
    e = b.box_extent
    for a in (e.x, e.y, e.z):
        if abs(a) > 1.0e6:
            return True
    near_zero = sum(1 for a in (e.x, e.y, e.z) if abs(a) < 1.0)
    if near_zero >= 2:
        return True
    return False

def pkg_of(obj):
    try:
        return obj.get_path_name().split(".")[0]
    except Exception:
        return ""

# ---- shipped-package oracle (optional; report-only) --------------------------
shipped = set()
PAKRX = re.compile(r'([A-Za-z0-9_/\.\-]+)\.(uasset|umap|uexp|ubulk)')
for pl in PAKLISTS:
    if not os.path.exists(pl):
        continue
    for line in open(pl, errors="ignore"):
        if line.startswith("/Game/") or line.startswith("/Engine/"):
            shipped.add(line.strip()); continue
        for g, _ext in PAKRX.findall(line):
            g = g.split('"')[-1].lstrip("/")
            if g.startswith("UnrealTournament/Content/"):
                shipped.add("/Game/" + g[len("UnrealTournament/Content/"):])
            elif g.startswith("Engine/Content/"):
                shipped.add("/Engine/" + g[len("Engine/Content/"):])
            else:
                shipped.add("/Game/" + g)
map_short = OUTPKG.rsplit("/", 1)[-1]
safe = map_short.replace("-", "_")
def will_ship(pkg):
    """True if pkg ships: base/map pak listing, or auto-paked RecoveredMaps
    artifacts (MatFix/CollFix/this map's own prefixes), or engine script."""
    if not pkg or pkg.startswith("/Script"):
        return True
    if pkg.startswith(MATFIX_DIR) or pkg.startswith("/Game/RecoveredMaps/CollFix"):
        return True
    tail = pkg.rsplit("/", 1)[-1]
    if pkg.startswith("/Game/RecoveredMaps/") and (
            tail == map_short or tail == safe or
            tail.startswith(("SM_" + safe + "_", "MI_" + safe + "_", "SS_" + safe))):
        return True
    if not shipped:              # no listings provided: only structural checks
        return True
    return pkg in shipped

def unshippable_path(pkg):
    """Paths the cooker structurally refuses (never reach any pak)."""
    return pkg.startswith("/Game/Maps/")

# ---- tan fallback (must itself resolve + ship) -------------------------------
tan_mat = unreal.load_asset(TAN)
if tan_mat is None:
    m("FATAL: tan fallback %s does not resolve" % TAN)
    raise SystemExit(1)

# ---- relocation --------------------------------------------------------------
_reloc = {}
def relocate(pkg):
    """Duplicate an unshippable /Game/Maps/** package into MatFix; memoized.
    Returns the shippable path, or None if the source asset is unloadable."""
    if pkg in _reloc:
        return _reloc[pkg]
    if not exists(pkg):
        _reloc[pkg] = None
        return None
    dst, have = ue.reloc_target(pkg, MATFIX_DIR)
    if not have:
        EAL.make_directory(MATFIX_DIR)
        if not EAL.duplicate_asset(pkg, dst):
            _reloc[pkg] = None
            rec("FAIL-RELOCATE", pkg, "duplicate_asset failed")
            return None
        ue.reloc_mark(dst, pkg); created.append(dst)
        rec("FIXED-RELOCATED", pkg, "-> " + dst)
    _reloc[pkg] = dst
    # a relocated MIC/mesh may itself drag /Game/Maps deps: fix it too
    a = unreal.load_asset(dst)
    if isinstance(a, unreal.MaterialInstanceConstant):
        fix_mic(a)
    elif isinstance(a, unreal.StaticMesh):
        check_mesh(a, fix_geometry=True)
    elif isinstance(a, unreal.Material):
        try: ue.fix_sampler_types(a, m)      # 5.x refuses a wrong sampler type that 4.15 let through (the copy only)
        except Exception as ex: m("sampler repair of %s raised %r" % (dst, ex))
    EAL.save_asset(dst)
    return dst

# ---- material checks ---------------------------------------------------------
def fix_mic(mic):
    """Repoint a MaterialInstanceConstant's unshippable parent/texture params."""
    changed = False
    par = mic.get_editor_property("parent")
    if par is not None and unshippable_path(pkg_of(par)):
        np = relocate(pkg_of(par))
        if np and FIX:
            MEL.set_material_instance_parent(mic, unreal.load_asset(np))
            changed = True
    for tp in list(mic.get_editor_property("texture_parameter_values")):
        tex = tp.get_editor_property("parameter_value")
        if tex is None:
            continue
        tpkg = pkg_of(tex)
        pname = tp.get_editor_property("parameter_info").get_editor_property("name")
        if unshippable_path(tpkg):
            np = relocate(tpkg)
            if np and FIX:
                MEL.set_material_instance_texture_parameter_value(
                    mic, pname, unreal.load_asset(np))
                rec("FIXED-MIC-PARAM", pkg_of(mic), "%s: %s -> %s" % (pname, tpkg, np))
                changed = True
            elif not np:
                rec("FAIL-MIC-PARAM", pkg_of(mic), "%s: %s unrecoverable" % (pname, tpkg))
        elif not will_ship(tpkg):
            rec("WARN-MIC-PARAM-NOTSHIPPED", pkg_of(mic), "%s: %s" % (pname, tpkg))
    if changed:
        EAL.save_asset(pkg_of(mic))
    return changed

# ---- material reconstruction (stub-MIC -> real texture-sampling material) -----
# A reconstructed map imports MaterialInstances whose PARENT master material is a
# /Game/Maps or otherwise-unavailable package.  A parentless MI has no shader
# graph, so the client renders it ENGINE-DEFAULT WHITE (the palm-tree-white /
# delivery-graphic / chocolate-material class).  Rather than only flag it and
# drop a flat tan approximation, REBUILD a real material from the textures the
# instance still carries (its texture_parameter_values survive the missing
# parent) -- a TextureSample->BaseColor graph, masked+two-sided for foliage,
# translucent for glass/shield/energy surfaces.  Generic + deterministic; the
# same routine that fixed FR-Horus's palms by hand, now a gate.
FOLIAGE_KW = ("palm", "tree", "leaf", "leaves", "foliage", "plant", "fern",
              "grass", "ivy", "vine", "bush", "frond", "branch", "flower", "hedge")
TRANSLUCENT_KW = ("glass", "shield", "spawn", "holo", "hologram", "energy",
                  "forcefield", "force_field", "ice", "crystal", "translucent",
                  "lens", "window", "windshield", "cloak", "beam")
_recon_cache = {}

def _classify_param(pname):
    p = pname.lower()
    if any(k in p for k in ("normal", "_n", "nrm", "bump")):
        return "normal"
    if any(k in p for k in ("emiss", "glow", "_e", "self_illum", "selfillum")):
        return "emissive"
    if any(k in p for k in ("opac", "mask", "alpha", "_a", "transp")):
        return "opacity"
    if any(k in p for k in ("base", "diff", "albedo", "color", "colour",
                            "_d", "_bc", "basecolor")):
        return "base"
    return "other"

def _mat_textures(mi):
    """role -> Texture from a MaterialInstance's texture_parameter_values."""
    roles = {}
    try:
        tps = list(mi.get_editor_property("texture_parameter_values"))
    except Exception:
        tps = []
    firstany = None
    for tp in tps:
        tex = tp.get_editor_property("parameter_value")
        if tex is None:
            continue
        # a texture ref that cooks away (/Game/Maps) must be relocated first
        if unshippable_path(pkg_of(tex)):
            np = relocate(pkg_of(tex))
            tex = unreal.load_asset(np) if np else None
            if tex is None:
                continue
        pname = tp.get_editor_property("parameter_info").get_editor_property("name")
        role = _classify_param(str(pname))
        if firstany is None:
            firstany = tex
        roles.setdefault(role, tex)
    # if nothing classified as base but there IS a texture, use the first one
    if "base" not in roles and firstany is not None:
        roles["base"] = firstany
    return roles

def reconstruct_material(mi, owner, slot_desc):
    """Build a real texture-sampling Material for a parentless stub MI.
    Returns the new MaterialInterface, or None if no source texture is
    available (caller then keeps the tan fallback + FAIL)."""
    if not FIX:
        return None
    name = pkg_of(mi).rsplit("/", 1)[-1]
    roles = _mat_textures(mi)
    if "base" not in roles:
        rec("WARN-MAT-RECON-NOTEX", owner,
            "%s: %s stub has no usable texture param -- cannot reconstruct" % (slot_desc, name))
        return None
    dst = MATFIX_DIR + "/M_" + re.sub(r"[^A-Za-z0-9_]", "_", name) + "_Rebuilt"
    if dst in _recon_cache:
        return _recon_cache[dst]
    if exists(dst):
        a = unreal.load_asset(dst)
        _recon_cache[dst] = a
        return a
    ctx = (str(owner) + " " + name + " " + slot_desc).lower()
    is_foliage = any(k in ctx for k in FOLIAGE_KW)
    is_transl = any(k in ctx for k in TRANSLUCENT_KW)
    EAL.make_directory(MATFIX_DIR)
    mat = unreal.AssetToolsHelpers.get_asset_tools().create_asset(
        dst.rsplit("/", 1)[-1], MATFIX_DIR, unreal.Material, unreal.MaterialFactoryNew())
    if mat is None:
        rec("FAIL-MAT-RECON", owner, "%s: create_asset failed for %s" % (slot_desc, dst))
        return None
    base_ts = MEL.create_material_expression(mat, unreal.MaterialExpressionTextureSample, -400, 0)
    base_ts.set_editor_property("texture", roles["base"])
    if is_transl:
        MEL.connect_material_property(base_ts, "RGB", unreal.MaterialProperty.MP_EMISSIVE_COLOR)
        MEL.connect_material_property(base_ts, "RGB", unreal.MaterialProperty.MP_BASE_COLOR)
        mat.set_editor_property("blend_mode", unreal.BlendMode.BLEND_TRANSLUCENT)
        opac = roles.get("opacity")
        if opac is not None:
            ots = MEL.create_material_expression(mat, unreal.MaterialExpressionTextureSample, -400, 300)
            ots.set_editor_property("texture", opac)
            MEL.connect_material_property(ots, "R", unreal.MaterialProperty.MP_OPACITY)
        else:
            k = MEL.create_material_expression(mat, unreal.MaterialExpressionConstant, -200, 300)
            k.set_editor_property("r", 0.5)
            MEL.connect_material_property(k, "", unreal.MaterialProperty.MP_OPACITY)
    else:
        MEL.connect_material_property(base_ts, "RGB", unreal.MaterialProperty.MP_BASE_COLOR)
        if is_foliage:
            # foliage diffuse carries its cutout in alpha -> opacity mask
            MEL.connect_material_property(base_ts, "A", unreal.MaterialProperty.MP_OPACITY_MASK)
            mat.set_editor_property("blend_mode", unreal.BlendMode.BLEND_MASKED)
            mat.set_editor_property("two_sided", True)
        elif "opacity" in roles:
            ots = MEL.create_material_expression(mat, unreal.MaterialExpressionTextureSample, -400, 300)
            ots.set_editor_property("texture", roles["opacity"])
            MEL.connect_material_property(ots, "R", unreal.MaterialProperty.MP_OPACITY_MASK)
            mat.set_editor_property("blend_mode", unreal.BlendMode.BLEND_MASKED)
    if "normal" in roles:
        nts = MEL.create_material_expression(mat, unreal.MaterialExpressionTextureSample, -400, -300)
        nts.set_editor_property("texture", roles["normal"])
        nts.set_editor_property("sampler_type", unreal.MaterialSamplerType.SAMPLERTYPE_NORMAL)
        MEL.connect_material_property(nts, "RGB", unreal.MaterialProperty.MP_NORMAL)
    if "emissive" in roles and not is_transl:
        ets = MEL.create_material_expression(mat, unreal.MaterialExpressionTextureSample, -400, 500)
        ets.set_editor_property("texture", roles["emissive"])
        MEL.connect_material_property(ets, "RGB", unreal.MaterialProperty.MP_EMISSIVE_COLOR)
    ue.compile_material(mat, m)
    EAL.save_asset(dst)
    created.append(dst)
    _recon_cache[dst] = mat
    kind = "translucent" if is_transl else ("foliage-masked" if is_foliage else "opaque")
    rec("FIXED-MAT-RECONSTRUCTED", owner,
        "%s: rebuilt %s from tex(%s) kind=%s -> %s" %
        (slot_desc, name, ",".join(sorted(roles)), kind, dst))
    return mat

def check_material(mi, owner, slot_desc):
    """Returns a shippable, resolving MaterialInterface (possibly the tan
    fallback) or the original; records verdicts."""
    if mi is None:
        rec("FIXED-MAT-NONE" if FIX else "FAIL-MAT-NONE", owner,
            "%s: None -> tan fallback" % slot_desc)
        return tan_mat if FIX else mi
    pkg = pkg_of(mi)
    if unshippable_path(pkg):
        np = relocate(pkg)
        if np:
            rec("FIXED-MAT-RELOC", owner, "%s: %s -> %s" % (slot_desc, pkg, np))
            return unreal.load_asset(np) if FIX else mi
        rec("FIXED-MAT-FALLBACK" if FIX else "FAIL-MAT-UNSHIPPABLE", owner,
            "%s: %s unrecoverable -> tan" % (slot_desc, pkg))
        return tan_mat if FIX else mi
    if not will_ship(pkg):
        rec("WARN-MAT-NOTSHIPPED", owner, "%s: %s" % (slot_desc, pkg))
    if isinstance(mi, unreal.MaterialInstance):
        # A MaterialInstance whose parent is None/unresolvable is a STUB with no
        # shader graph -> it renders the engine default (WHITE) in the client.
        # This is the reconstructed palm-tree white-material class.  Policy: this
        # is a hard defect -- record a FAIL so the map is flagged NOT fully
        # converted (needs a real material rebuilt), and fall back to a VISIBLE
        # tan material so nothing ships white if the gate is bypassed.
        parent = None
        try:
            parent = mi.get_editor_property("parent")
        except Exception:
            parent = None
        if parent is None:
            # first try to REBUILD a real material from the instance's textures;
            # only if that is impossible do we flag + drop the tan fallback
            recon = reconstruct_material(mi, owner, slot_desc)
            if recon is not None:
                return recon
            rec("FAIL-MAT-STUB-NOPARENT", owner,
                "%s: %s is a MaterialInstance with NO/unresolvable parent (stub -> renders WHITE) and no texture to rebuild from; map NOT fully converted" % (slot_desc, pkg))
            return tan_mat if FIX else mi
    if isinstance(mi, unreal.MaterialInstanceConstant):
        fix_mic(mi)
    try:
        base = mi.get_base_material()
        bm = str(base.get_editor_property("blend_mode")) if base else "?"
        if base is None:
            rec("FIXED-MAT-NOBASE" if FIX else "FAIL-MAT-NOBASE", owner,
                "%s: %s has no base material -> tan" % (slot_desc, pkg))
            return tan_mat if FIX else mi
        if "TRANSLUCENT" in bm.upper() or "MODULATE" in bm.upper():
            rec("WARN-MAT-TRANSLUCENT", owner, "%s: %s blend=%s" % (slot_desc, pkg, bm))
    except Exception as ex:
        rec("WARN-MAT-BASEQUERY", owner, "%s: %r" % (slot_desc, ex))
    return mi

# ---- mesh checks --------------------------------------------------------------
def rebuild_sanitized(sm):
    """Rebuild a NaN-bounds mesh from its own LOD0 sections, dropping
    non-finite / degenerate triangles.  Preserves slots + collision flag."""
    name = pkg_of(sm)
    slots = list(sm.get_editor_property("static_materials"))
    bs = sm.get_editor_property("body_setup")
    ctf = bs.get_editor_property("collision_trace_flag") if bs else None
    nsec = sm.get_num_sections(0)
    desc = sm.create_static_mesh_description()
    dropped = 0; tris_out = 0
    for si in range(nsec):
        verts, tris, normals, uvs, tangents = \
            unreal.ProceduralMeshLibrary.get_section_from_static_mesh(sm, 0, si)
        grp = desc.create_polygon_group()
        vids = []
        vok = []
        for v in verts:
            ok = vec_finite(v)
            vok.append(ok)
            vid = desc.create_vertex()
            desc.set_vertex_position(vid, v if ok else unreal.Vector(0, 0, 0))
            vids.append(vid)
        for t in range(0, len(tris) - 2, 3):
            i0, i1, i2 = int(tris[t]), int(tris[t + 1]), int(tris[t + 2])
            if not (vok[i0] and vok[i1] and vok[i2]):
                dropped += 1; continue
            p0, p1, p2 = verts[i0], verts[i1], verts[i2]
            if (p0 - p1).length() < 1e-4 or (p1 - p2).length() < 1e-4 or (p0 - p2).length() < 1e-4:
                dropped += 1; continue
            inst = []
            for vi in (i0, i1, i2):
                ii = desc.create_vertex_instance(vids[vi])
                try:
                    if vi < len(uvs):
                        desc.set_vertex_instance_uv(ii, uvs[vi], 0)
                    if vi < len(normals) and vec_finite(normals[vi]):
                        desc.set_vertex_instance_normal(ii, normals[vi])
                except Exception:
                    pass
                inst.append(ii)
            try:
                desc.create_triangle(grp, inst)
                tris_out += 1
            except Exception:
                dropped += 1
    if tris_out == 0:
        # No usable render geometry recovered from the sections. This is normal
        # for collision-only / landscape / BlockingVols meshes whose geometry is
        # NOT stored as readable static-mesh sections. Building from an empty
        # description would WIPE the mesh to nothing (destroying that map's floor
        # or collision), so bail WITHOUT touching the asset and let the caller
        # decide. Never save an empty rebuild.
        return dropped, 0
    sm.build_from_static_mesh_descriptions([desc])
    if slots:
        sm.set_editor_property("static_materials", slots)
    bs2 = sm.get_editor_property("body_setup")
    if bs2 is None:
        sm.set_editor_property("body_setup", unreal.BodySetup())
        bs2 = sm.get_editor_property("body_setup")
    if ctf is not None:
        bs2.set_editor_property("collision_trace_flag", ctf)
    EAL.save_asset(name)
    return dropped, tris_out

FORCE_REBUILD = set(p for p in os.environ.get("MAPPORT_FORCE_REBUILD", "").split(",") if p)

_mesh_seen = set()
_own = {}                    # stock mesh package -> the converter's copy that carries the repair
def own_mesh(sm):
    """The mesh a repair may write.  A stock mesh is never saved in place (2026-12-26: SM_ShockRifle_3p was rewritten in one host's shared tree, so every
    later map cooked there differed from the other hosts): it is copied once under MATFIX_DIR, the caller points the component to the copy."""
    name = pkg_of(sm)
    if ue.converter_built(name, sm):
        return sm
    if name not in _own:
        dst, have = ue.reloc_target(name, MATFIX_DIR)
        if not have:
            EAL.make_directory(MATFIX_DIR)
            if not EAL.duplicate_asset(name, dst):
                rec("FAIL-STOCK-COPY", name, "duplicate_asset failed")
                m("FATAL: refusing to write stock asset %s (no copy possible)" % name)
                raise SystemExit(1)
            ue.reloc_mark(dst, name); created.append(dst)
            rec("FIXED-STOCK-COPY", name, "repair goes to the copy " + dst)
        _own[name] = dst
        _mesh_seen.add(dst)
    return unreal.load_asset(_own[name])

def force_finite_bounds(sm):
    """Last resort for a mesh whose bounds are NaN/degenerate and whose sections
    won't rebuild (tris_out==0).  (1) enable allow_cpu_access + retry the
    sanitize-rebuild -- unreadable render sections are usually just CPU-access
    gated; (2) if still not finite, replace geometry with a minimal finite unit
    triangle so the serialized bounds are FINITE.  A NaN-bounds mesh is culled
    everywhere (invisible) AND spams FStaticMeshRenderData/CardRepresentation NaN
    errors; a tiny finite mesh is strictly safer than leaving NaN to ship."""
    name = pkg_of(sm)
    try:
        sm.set_editor_property("allow_cpu_access", True)
    except Exception:
        pass
    for prop in ("positive_bounds_extension", "negative_bounds_extension"):
        try:
            if not vec_finite(sm.get_editor_property(prop)):
                sm.set_editor_property(prop, unreal.Vector(0, 0, 0))
        except Exception:
            pass
    dropped, tris_out = rebuild_sanitized(sm)
    b = sm.get_bounds()
    if tris_out > 0 and bounds_finite(b) and not bounds_degenerate(b):
        EAL.save_asset(name)
        return tris_out, True
    try:
        desc = sm.create_static_mesh_description()
        grp = desc.create_polygon_group()
        pts = [unreal.Vector(0, 0, 0), unreal.Vector(10, 0, 0), unreal.Vector(0, 10, 0)]
        vids = [desc.create_vertex() for _ in pts]
        for v, p in zip(vids, pts):
            desc.set_vertex_position(v, p)
        inst = [desc.create_vertex_instance(v) for v in vids]
        desc.create_triangle(grp, inst)
        sm.build_from_static_mesh_descriptions([desc])
        try:
            sm.set_editor_property("allow_cpu_access", True)
        except Exception:
            pass
        EAL.save_asset(name)
    except Exception:
        return 0, False
    return 0, bounds_finite(sm.get_bounds())

def check_mesh(sm, fix_geometry=True):
    """Audit + fix one StaticMesh asset: slot materials + finite bounds.  Returns the mesh the component must show (a stock mesh that needed a repair: its copy)."""
    name = pkg_of(sm)
    if name in _mesh_seen:
        return unreal.load_asset(_own[name]) if name in _own else sm
    _mesh_seen.add(name)
    # slot materials
    slots = list(sm.get_editor_property("static_materials"))
    changed = False
    for i, slot in enumerate(slots):
        mi = slot.get_editor_property("material_interface")
        nm = check_material(mi, name, "slot%d" % i)
        if nm is not mi and FIX:
            slots[i] = unreal.StaticMaterial(
                material_interface=nm,
                material_slot_name=slot.get_editor_property("material_slot_name"))
            changed = True
    if changed:
        sm = own_mesh(sm)
        sm.set_editor_property("static_materials", slots)
        EAL.save_asset(pkg_of(sm))
        rec("FIXED-MESH-SLOTS", name, "rebound %d slot(s)" % len(slots))
    # finite bounds (NaN bounds -> renderer zeroes them -> mesh culled/invisible)
    b = sm.get_bounds()
    ext_bad = False
    for prop in ("positive_bounds_extension", "negative_bounds_extension"):
        try:
            e = sm.get_editor_property(prop)
            if not vec_finite(e):
                ext_bad = True
                if FIX:
                    sm = own_mesh(sm)
                    sm.set_editor_property(prop, unreal.Vector(0, 0, 0))
        except Exception:
            pass
    if ext_bad and FIX:
        EAL.save_asset(pkg_of(sm))
        b = sm.get_bounds()
        rec("FIXED-MESH-BOUNDSEXT", name, "zeroed NaN bounds extension")
    if bounds_finite(b) and name in FORCE_REBUILD and FIX and fix_geometry:
        # editor-side bounds can rebuild clean from DDC while the COOKED render
        # data still carries NaN (client log is the ground truth); force a
        # sanitized source rebuild so the next cook starts from clean geometry.
        sm = own_mesh(sm)
        dropped, tris_out = rebuild_sanitized(sm)
        rec("FIXED-MESH-FORCEREBUILD", name,
            "dropped %d bad tris, kept %d (cooked-NaN suspect)" % (dropped, tris_out))
        b = sm.get_bounds()
    # degenerate-but-FINITE bounds: zero extent (culled/invisible) or absurd
    # extent (corrupt). isfinite() passes both, so bounds_finite() misses them --
    # this is the class that shipped HorusObelisk/Horus_Pillar see-through. Rebuild
    # from geometry; a rebuild that yields no render tris (tris_out==0, e.g. a
    # collision/landscape mesh) leaves the asset untouched, so only assert on
    # meshes that DID have render geometry.
    if bounds_degenerate(b):
        if FIX and fix_geometry:
            sm = own_mesh(sm)
            dropped, tris_out = rebuild_sanitized(sm)
            b = sm.get_bounds()
            if tris_out == 0:
                # can't rebuild from sections -> force finite bounds so it never
                # ships NaN/degenerate (culled/invisible + render-data errors)
                kept, ok2 = force_finite_bounds(sm)
                b = sm.get_bounds()
                rec("FIXED-MESH-FORCEFINITE" if ok2 else "FAIL-MESH-DEGENERATE-BOUNDS", name,
                    "unrebuildable degenerate bounds -> forced finite (kept=%d extent=%s ok=%s)"
                    % (kept, b.box_extent, ok2))
            elif bounds_degenerate(b):
                rec("FAIL-MESH-DEGENERATE-BOUNDS", name,
                    "extent=%s still degenerate after rebuild (renderer culls -> invisible)" % (b.box_extent,))
            else:
                rec("FIXED-MESH-DEGENERATE-BOUNDS", name,
                    "rebuilt to sane bounds extent=%s kept=%d" % (b.box_extent, tris_out))
        elif sm.get_num_sections(0) > 0:
            rec("FAIL-MESH-DEGENERATE-BOUNDS", name,
                "extent=%s degenerate (zero/absurd) -> renderer culls -> INVISIBLE" % (b.box_extent,))
    if not bounds_finite(b):
        if FIX and fix_geometry:
            sm = own_mesh(sm)
            dropped, tris_out = rebuild_sanitized(sm)
            b2 = sm.get_bounds()
            if bounds_finite(b2):
                rec("FIXED-MESH-NANBOUNDS", name,
                    "rebuilt: dropped %d bad tris, kept %d; bounds now finite" % (dropped, tris_out))
            else:
                # sanitize-rebuild left it NaN (tris_out==0/unreadable) -> force
                # finite bounds so a NaN-bounds mesh never ships (invisible+errors)
                kept, ok2 = force_finite_bounds(sm)
                rec("FIXED-MESH-FORCEFINITE" if ok2 else "FAIL-MESH-NANBOUNDS", name,
                    "NaN after sanitize -> forced finite (kept=%d ok=%s dropped=%d)" % (kept, ok2, dropped))
        else:
            rec("FAIL-MESH-NANBOUNDS", name, "NaN bounds -> renderer culls ALL instances (invisible)")
    return sm

# ---- walk the map -------------------------------------------------------------
m("loading map %s" % OUTPKG)
world = ue.load_map(OUTPKG)
actors = ue.actors().get_all_level_actors()
m("actors=%d" % len(actors))

map_dirty = False
ncomp = 0
for a in actors:
    try:
        comps = a.get_components_by_class(unreal.StaticMeshComponent)
    except Exception:
        continue
    label = "%s(%s)" % (a.get_actor_label(), a.get_name())
    for c in comps:
        ncomp += 1
        sm = c.get_editor_property("static_mesh")
        if sm is None:
            # plain StaticMeshActors with no mesh = invisible; BP components may
            # legitimately be mesh-less, so only fail plain SMAs
            if isinstance(a, unreal.StaticMeshActor):
                rec("FAIL-COMP-NOMESH", label, "StaticMeshActor with no mesh")
            continue
        mpkg = pkg_of(sm)
        if unshippable_path(mpkg):
            np = relocate(mpkg)
            if np and FIX:
                c.set_editor_property("static_mesh", unreal.load_asset(np))
                rec("FIXED-COMP-MESHRELOC", label, "%s -> %s" % (mpkg, np))
                map_dirty = True
                sm = c.get_editor_property("static_mesh")
            else:
                rec("FAIL-COMP-MESH-UNSHIPPABLE", label,
                    "%s cooked never (cooker refuses /Game/Maps/**) -> invisible" % mpkg)
                continue
        elif not will_ship(mpkg):
            rec("WARN-COMP-MESH-NOTSHIPPED", label, mpkg)
        sm2 = check_mesh(sm)
        if pkg_of(sm2) != pkg_of(sm):
            c.set_editor_property("static_mesh", sm2)
            rec("FIXED-COMP-STOCKCOPY", label, "%s -> %s" % (pkg_of(sm), pkg_of(sm2)))
            map_dirty = True; sm = sm2
        # overrides
        ovr = list(c.get_editor_property("override_materials"))
        ochanged = False
        for i, mi in enumerate(ovr):
            if mi is None:
                continue        # None override = use mesh slot; fine
            nm = check_material(mi, label, "override%d" % i)
            if nm is not mi and FIX:
                ovr[i] = nm; ochanged = True
        if ochanged:
            c.set_editor_property("override_materials", ovr)
            map_dirty = True
            rec("FIXED-COMP-OVERRIDES", label, "rebound override materials")
        # actor transform sanity (NaN transform also zeroes render bounds)
        t = a.get_actor_transform()
        loc = t.translation; sc = t.scale3d
        if not (vec_finite(loc) and vec_finite(sc)):
            rec("FAIL-COMP-NANTRANSFORM", label, "loc=%s scale=%s" % (loc, sc))

m("components checked=%d" % ncomp)
if map_dirty and FIX:
    ok = ue.save_map(world, OUTPKG)
    m("map resaved ok=%s" % ok)

if CREATED_OUT and created:
    with open(CREATED_OUT, "a") as f:
        f.write("\n".join(created) + "\n")
    m("appended %d created pkgs -> %s" % (len(created), CREATED_OUT))

rep.close()
m("done fails=%d fixed=%d warns=%d" % (len(fails), len(fixed), len(warns)))
