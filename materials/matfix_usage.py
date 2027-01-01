"""matfix_usage.py -- stock materials on lightmapped meshes get a map-local copy with the usage flag.

In the game client a material on a statically lit mesh without bUsedWithStaticLighting (or on an instanced
mesh without bUsedWithInstancedStaticMeshes) is replaced by the default material:
  LogMaterial: Warning: Material <path> missing usage flag StaticLighting! Default Material will be used in game.
The editor sets the flag on the fly, a cooked client cannot.  Our own stand-ins carry the flags
(import_recovered.master_usage).  A STOCK material cannot be fixed in place: the base pak ships it, and a
same-path copy in a map pak would collide with it.  So, for the map being baked:
  * every StaticMeshComponent (instanced ones included) that takes static lighting (mobility Static, or lightmap
    type ForceSurface) or is instanced: each used material (override, else the mesh's slot) is resolved to its base
    Material (a SplineMeshComponent also needs bUsedWithSplineMeshes, whatever its lighting);
  * a base material outside /Game/RecoveredMaps that lacks the needed flag is duplicated to
    /Game/RecoveredMaps/MatFix/<Map>/<name> with the flag set; a MaterialInstance chain on top of it is duplicated
    too and each copy reparented to the copy below it;
  * the copy becomes an OVERRIDE material on that component only; a mesh asset of the editor tree, or of another
    map, is never edited.  When the mesh is THIS map's own (listed in <Map>-recovered-created.txt /
    -collfix-created.txt, its BSP / landscape mesh, or the _N clone of one; and without an import source file) and the
    material comes from its slot, the mesh SLOT is repointed instead: that also reaches components a Blueprint
    construction script rebuilds on every load, where an override does not survive.  Such a component on any other
    mesh is reported (NOT FIXED, unfixed=N): a copy of the mesh cannot be put into a Blueprint from here.
Idempotent: a repointed component resolves to a /Game/RecoveredMaps base and is left alone; existing copies are reused
(each copy carries its source path in the metadata tag MatFixUsageSrc).
BSP surfaces hit the same fallback (ModelRender.cpp) but their material lives in the level's model, which Python
cannot write: they are reported (MATFIX-USAGE-BSP lines), not changed.

Status: one line per material, then  MATFIX-USAGE copied=N repointed=M mesh_slots=S already=A bsp_unfixed=B [unfixed=U]
env: MAPPORT_OUTPKG, MAPPORT_STATUS, MAPPORT_MATFIX_USAGE_DRY=1 (report only, nothing is written)
"""
import unreal, os
import sys as _sys, os as _os
_f = globals().get('__file__') or ''
for _p in (_os.environ.get('MAPPORT_SCRIPTS') or _os.environ.get('MAPPORT_WORK', ''), _os.path.dirname(_os.path.abspath(_f)) if _f else '', _os.path.dirname(_os.path.dirname(_os.path.abspath(_f))) if _f else ''):
    if _p and _p not in _sys.path: _sys.path.insert(0, _p)
import ue_compat as ue
import bp_templates

PKG = os.environ["MAPPORT_OUTPKG"]
SF = os.environ.get("MAPPORT_STATUS", "/tmp/matfix_usage.txt")
DRY = os.environ.get("MAPPORT_MATFIX_USAGE_DRY", "0") == "1"
MAP = PKG.rsplit("/", 1)[-1]
OURS = "/Game/RecoveredMaps/"
DST = OURS + "MatFix/" + MAP
TAG = "MatFixUsageSrc"
FLAGS = {"StaticLighting": "used_with_static_lighting", "InstancedStaticMeshes": "used_with_instanced_static_meshes", "SplineMeshes": "used_with_spline_meshes"}
open(SF, "w").close()
def m(s):
    with open(SF, "a") as f: f.write(str(s) + "\n")
    unreal.log("MATFIXUSAGE: " + str(s))

EAL = ue.assets
MEL = unreal.MaterialEditingLibrary
def pkg_of(o):
    try: return o.get_path_name().split(".")[0]
    except Exception: return ""

try:        # in a commandlet the registry has not scanned our folder; does_asset_exist answers from the registry
    unreal.AssetRegistryHelpers.get_asset_registry().scan_paths_synchronous([DST], True)
except Exception as ex:
    m("asset registry scan failed %r" % ex)

_copy = {}          # source package -> copy object
_sampler_done = set(); sampler_fixed = []
_samp_bad = {}      # stock base material path -> its wrong sampler nodes (cached)
created = []
dirty_assets = set()
def copy_of(src_obj):
    """The map-local copy of a stock Material / MaterialInstanceConstant (made on first use).  An instance's copy
    hangs under the copy of its parent, down to the base material."""
    src = pkg_of(src_obj)
    if src in _copy: return _copy[src]
    name = src.rsplit("/", 1)[-1]; dst = None
    for cand in [name] + ["%s_%d" % (name, i) for i in range(2, 20)]:      # same asset name from two stock folders
        p = DST + "/" + cand
        if not ue.asset_exists(p): dst = p; break
        if str(EAL.get_metadata_tag(unreal.load_asset(p), TAG)) == src:
            _copy[src] = unreal.load_asset(p); break
    if src not in _copy:
        if dst is None: raise RuntimeError("no free name for a copy of %s" % src)
        EAL.make_directory(DST)
        dup = EAL.duplicate_asset(src, dst)
        if dup is None: raise RuntimeError("duplicate %s -> %s failed" % (src, dst))
        EAL.set_metadata_tag(dup, TAG, src)
        created.append(dst); dirty_assets.add(dst); _copy[src] = dup
    c = _copy[src]
    if isinstance(c, unreal.Material) and not DRY and src not in _sampler_done:
        _sampler_done.add(src)
        try:
            nfix = ue.fix_sampler_types(c, m)
            if nfix: dirty_assets.add(pkg_of(c)); sampler_fixed.append((pkg_of(c), nfix))
        except Exception as ex:
            m("sampler repair of %s failed %r" % (pkg_of(c), ex))
    if isinstance(c, unreal.MaterialInstanceConstant):
        par = src_obj.get_editor_property("parent")
        if par is None: raise RuntimeError("%s has no parent" % src)
        want = copy_of(par)
        if c.get_editor_property("parent") != want:
            MEL.set_material_instance_parent(c, want); dirty_assets.add(pkg_of(c))
    return c

def base_of(mi):
    return mi if isinstance(mi, unreal.Material) else mi.get_base_material()
def special(base):
    # the default material and its kin are compiled for every usage; the flag check does not apply to them
    # (bUsedAsSpecialEngineMaterial is not readable from Python: go by the engine's default-material names)
    p = pkg_of(base)
    return p.startswith("/Engine/EngineMaterials/") and (p.endswith("/WorldGridMaterial") or p.rsplit("/", 1)[-1].startswith("Default"))

# Which meshes may be edited in place?  Only this map's own: packages its import created (the created lists the
# convert writes), its BSP / landscape meshes, its MatFix folder, and the "_N" clone of such a mesh; never a mesh with
# an import source file (an original of the editor tree).  "Not in the base pak list" is NOT the test: the list lacks
# many tree meshes, and three of them had their slots repointed in place on host-b (SM_FlamingTorch, SM_VentGenerator,
# linkprimary).  A shared tree stays as it is; everything else gets a component override, which lives in the map.
_own = set()
for _suf in ("-recovered-created.txt", "-collfix-created.txt"):
    try:
        for _l in open(os.path.join(os.environ.get("MAPPORT_WORK", ""), MAP + _suf), encoding="utf-8", errors="replace"):
            if _l.strip(): _own.add(_l.strip().split(".")[0])
    except Exception:
        pass
_safe = MAP.replace("-", "_")
_owned = {}
def owned(mesh_pkg):
    if mesh_pkg in _owned: return _owned[mesh_pkg]
    p = mesh_pkg[:-2] if mesh_pkg.endswith("_N") else mesh_pkg
    r = p in _own or p.startswith(DST + "/") or p.startswith(OURS + "SM_" + _safe + "_")
    r = r and ue.converter_built(mesh_pkg)        # never a stock package or a mesh with an import source file
    _owned[mesh_pkg] = r
    return r

world = ue.load_map(PKG)
actors = list(ue.actors().get_all_level_actors())
repointed = already = skipped = mesh_slots = unfixed = 0; reflagged = set()
per = {}            # base material path -> [flags needed, components, copy path, example actor]
map_dirty = False
for a in actors:
    try: comps = a.get_components_by_class(unreal.StaticMeshComponent)
    except Exception: comps = []
    for c in comps:
        try:
            if not c.static_mesh: continue
            inst = isinstance(c, unreal.InstancedStaticMeshComponent)
            lit = c.mobility == unreal.ComponentMobility.STATIC
            try: lit = lit or c.get_editor_property("lightmap_type") == unreal.LightmapType.FORCE_SURFACE
            except Exception: pass
            spl = isinstance(c, unreal.SplineMeshComponent)
            for i in range(c.get_num_materials()):
                mi = c.get_material(i)
                if mi is None: continue
                base = base_of(mi)
                if base is None: continue
                bp = pkg_of(base)
                need = [k for k, on in (("StaticLighting", lit), ("InstancedStaticMeshes", inst), ("SplineMeshes", spl)) if on and not base.get_editor_property(FLAGS[k])]
                if bp.startswith(OURS):
                    if bp.startswith(DST + "/"):
                        already += 1
                        if need and not DRY:          # our copy, now also used by another kind of component (FR-ChurchAttackA3: spline meshes)
                            for k in need: base.set_editor_property(FLAGS[k], True)
                            dirty_assets.add(bp); reflagged.add(bp); m("copy %s: usage %s added" % (bp, "+".join(need)))
                    continue
                if special(base): continue
                if bp not in _samp_bad: _samp_bad[bp] = ue.sampler_mismatches(base) if isinstance(base, unreal.Material) else []
                bads = _samp_bad[bp]
                if not need and not bads: continue
                rec = per.setdefault(bp, [set(), 0, "", a.get_actor_label(), 0])
                rec[0].update(need + (['SamplerType'] if bads else [])); rec[1] += 1
                if not isinstance(mi, (unreal.Material, unreal.MaterialInstanceConstant)):
                    skipped += 1; m("NOT REPOINTED %s.%s slot %d: %s is a %s" % (a.get_actor_label(), c.get_name(), i, pkg_of(mi), mi.get_class().get_name())); continue
                # A component made by a Blueprint construction script (AddComponent node) is rebuilt on every load: an
                # override set here is gone in the cook (FR-ChurchAttackA3: 152 spline meshes).  When the MESH is the map's
                # own (see owned()) and the material comes from its slot, the slot is repointed instead; that also covers
                # such components.
                ov = c.get_editor_property("override_materials")
                has_ov = i < len(ov) and ov[i] is not None
                ucs = bp_templates.rebuilt_on_load(c.get_name(), a.get_class().get_path_name())
                mp = pkg_of(c.static_mesh)
                how = "slot" if (owned(mp) and not has_ov) else "none" if ucs else "override"
                if DRY:
                    m("DRY %s.%s slot %d mobility=%s instanced=%s mesh=%s material=%s base=%s fix=%s" % (a.get_actor_label(), c.get_name(), i, c.mobility, inst, mp, pkg_of(mi), bp, how)); continue
                if how == "none":
                    unfixed += 1; rec[4] += 1
                    if rec[4] <= 3: m("NOT FIXED %s.%s slot %d: construction-script component on a mesh that is not this map's own, %s (an override would not survive a load; the mesh is not edited)" % (a.get_actor_label(), c.get_name(), i, mp))
                    continue
                cb = copy_of(base)
                for k in need:
                    if not cb.get_editor_property(FLAGS[k]):
                        cb.set_editor_property(FLAGS[k], True); dirty_assets.add(pkg_of(cb))
                rec[2] = pkg_of(cb)
                if how == "slot":
                    c.static_mesh.set_material(i, copy_of(mi)); dirty_assets.add(mp); mesh_slots += 1
                    m("mesh slot %s[%d] -> %s" % (mp, i, pkg_of(copy_of(mi))))
                else:
                    c.set_material(i, copy_of(mi)); repointed += 1
                map_dirty = True
        except Exception as ex:
            skipped += 1; m("ERROR %s.%s %r" % (a.get_actor_label(), c.get_name(), ex))

# Dry run: census of EVERY user of a flagless stock material, whatever its mobility or origin (which users does the walk miss?)
if DRY:
    cen = {}; rt = {}
    for c in unreal.ObjectIterator(unreal.StaticMeshComponent):
        try:
            if c.get_path_name().split(".")[0] != world.get_path_name().split(".")[0] or not c.static_mesh: continue
            ow = c.get_owner()
            try: cm = str(c.get_editor_property("creation_method"))
            except Exception: cm = "?"
            nov = len(c.get_editor_property("override_materials"))
            for i in range(c.get_num_materials()):
                mi = c.get_material(i)
                base = base_of(mi) if mi is not None else None
                if base is None or pkg_of(base).startswith(OURS) or special(base): continue
                lack = [k for k in FLAGS if not base.get_editor_property(FLAGS[k])]
                # users the walk above cannot reach (owner not in the actor list: a Blueprint component, a runtime-spawned look-alike) whose material lacks a flag this component type needs: in game the engine logs "missing usage flag ... Default Material will be used"
                spl_ = isinstance(c, unreal.SplineMeshComponent); inst_ = isinstance(c, unreal.InstancedStaticMeshComponent)
                rneed = [k_ for k_, on in (("StaticLighting", True), ("InstancedStaticMeshes", inst_), ("SplineMeshes", spl_)) if on and k_ in lack]
                if rneed and ow not in actors:
                    rt.setdefault(pkg_of(base), [0, set()]); rt[pkg_of(base)][0] += 1; rt[pkg_of(base)][1].update(rneed)
                if "StaticLighting" not in lack: continue
                k = (ow.get_class().get_name() if ow else "NO-OWNER", c.get_class().get_name(), str(c.mobility), cm, "override" if i < nov else "slot", pkg_of(c.static_mesh), pkg_of(base), "in-actor-list" if ow in actors else "NOT-in-actor-list")
                cen[k] = cen.get(k, 0) + 1
        except Exception as ex:
            m("census error %r" % ex)
    for k in sorted(cen): m("CENSUS %d x %s" % (cen[k], " | ".join(k)))
    for bp_ in sorted(rt): m("MATFIX-USAGE-RUNTIME users=%d material=%s lacks=%s (components outside the actor list: not fixed by this walk)" % (rt[bp_][0], bp_, "+".join(sorted(rt[bp_][1]))))
    if not rt: m("MATFIX-USAGE-RUNTIME users=0")

# BSP: read-only.  A ModelComponent's elements name their materials; there is no setter in Python.
bsp = {}
try:
    wpath = world.get_path_name().split(".")[0]
    for c in unreal.ObjectIterator(unreal.PrimitiveComponent):
        if c.get_class().get_name() != "ModelComponent" or c.get_path_name().split(".")[0] != wpath: continue
        if c.mobility != unreal.ComponentMobility.STATIC: continue
        for i in range(c.get_num_materials()):
            mi = c.get_material(i)
            base = base_of(mi) if mi is not None else None
            if base is None or pkg_of(base).startswith(OURS) or special(base): continue
            if not base.get_editor_property(FLAGS["StaticLighting"]):
                bsp[pkg_of(base)] = bsp.get(pkg_of(base), 0) + 1
except Exception as ex:
    m("BSP scan failed %r" % ex)

ok = True
if not DRY:
    for p in sorted(dirty_assets):
        ok = bool(EAL.save_asset(p, False)) and ok
    if map_dirty:
        ok = bool(ue.save_map(world, PKG)) and ok
for bp in sorted(per):
    need, n, cp, ex, nf = per[bp]
    m("MATFIX-USAGE-MAT %s lacks %s: %d component slots (e.g. %s) -> %s" % (bp, "+".join(sorted(need)), n, ex, (cp or ("dry run" if DRY else "NOT COPIED")) + (" (%d NOT FIXED)" % nf if nf else "")))
for bp in sorted(bsp):
    m("MATFIX-USAGE-BSP %s lacks StaticLighting on %d BSP model component elements: not repointable from Python, the surface draws the default material in game" % (bp, bsp[bp]))
for _p, _n in sampler_fixed:
    m("MATFIX-SAMPLER %s: %d texture node(s) got the sampler type of their texture (the 5.x compiler refuses a wrong one)" % (_p, _n))
m("MATFIX-USAGE copied=%d repointed=%d mesh_slots=%d already=%d bsp_unfixed=%d%s%s%s%s%s" % (
    len(created), repointed, mesh_slots, already, len(bsp), " reflagged=%d" % len(reflagged) if reflagged else "", " unfixed=%d" % unfixed if unfixed else "", " skipped=%d" % skipped if skipped else "",
    " DRY found=%d" % sum(r[1] for r in per.values()) if DRY else "", "" if ok else " SAVE-FAILED") + " sampler_fixed=%d" % len(sampler_fixed))
m("done")
