"""relocate_maplocal.py -- heal a map's own /Game/Maps/<Map>/** assets.

The cooker REFUSES /Game/Maps/** packages, so any material/mesh/texture the
reconstructed map keeps referencing at its original /Game/Maps/<Map>/ path never
ships -> the reference resolves to nothing in the client (white/missing surface,
missing decoration).  verify_visible only relocates such refs when they sit on a
StaticMeshComponent it walks; BSP-surface materials and Blueprint-actor meshes
are NOT walked, so they slip through (FR-ChocolateFactory: M_Chocolate on BSP
surfaces, M_TeamDeco_SpawnShield2_Inst on the spawn-shield BP).

This leg (run after import, before bsp_textured) is generic:
  1. duplicate every /Game/Maps/<Map>/* asset into the shippable MatFix dir;
  2. recursively repoint the copies' own /Game/Maps deps (MIC parent + texture
     params, mesh slots) to their MatFix copies;
  3. repoint every placed actor's components (static mesh, override materials,
     mesh-asset slots, decal materials) from /Game/Maps -> MatFix;
  4. best-effort: a StaticMeshComponent left with no mesh but whose name matches
     a relocated MatFix mesh (BP class-default meshes the reconstruction drops)
     gets that mesh + its map-local material assigned, so the decoration renders.

BSP surfaces are handled separately: convert_map.sh adds MatFix to
MAPPORT_MATERIAL_DIRS for the bsp_textured leg, which then resolves M_Chocolate
by name from the MatFix copy this leg creates.

env: MAPPORT_OUTPKG, MAPPORT_STATUS, MAPPORT_MATFIX_DIR (default
/Game/RecoveredMaps/MatFix), MAPPORT_CREATED_OUT (append created pkg paths)
"""
import unreal, os, re
import sys as _sys, os as _os
_f = globals().get('__file__') or ''
for _p in (_os.environ.get('MAPPORT_SCRIPTS') or _os.environ.get('MAPPORT_WORK', ''), _os.path.dirname(_os.path.abspath(_f)) if _f else '', _os.path.dirname(_os.path.dirname(_os.path.abspath(_f))) if _f else ''):
    if _p and _p not in _sys.path: _sys.path.insert(0, _p)
import ue_compat as ue
import loss_ok

OUTPKG = os.environ.get("MAPPORT_OUTPKG", "/Game/RecoveredMaps/FR-ChocolateFactory")
SF = os.environ.get("MAPPORT_STATUS", "/tmp/relocate_maplocal.txt")
MATFIX = os.environ.get("MAPPORT_MATFIX_DIR", "/Game/RecoveredMaps/MatFix")
CREATED_OUT = os.environ.get("MAPPORT_CREATED_OUT", "")
MAP_SHORT = OUTPKG.rsplit("/", 1)[-1]
MAPS_DIR = "/Game/Maps/" + MAP_SHORT

open(SF, "w").close()
def m(s):
    with open(SF, "a") as f:
        f.write(str(s) + "\n"); f.flush()
    unreal.log("RELOC: " + str(s))

EAL = ue.assets
MEL = unreal.MaterialEditingLibrary

def pkg_of(o):
    try:
        return o.get_path_name().split(".")[0]
    except Exception:
        return ""

def unshippable(pkg):
    # the cooker's refusal is by folder, whatever the spelling a community pak used (/Game/maps/...)
    return bool(pkg) and pkg.lower().startswith("/game/maps/")

created = []
_redirect = {}   # src pkg -> dst pkg (or None if unrecoverable)

def matfix_copy(src):
    """Duplicate a /Game/Maps asset into MatFix; memoized. Returns dst pkg."""
    if src in _redirect:
        return _redirect[src]
    if not ue.asset_exists(src) and unreal.load_asset(src) is None:
        _redirect[src] = None
        m("FAIL not loadable %s" % src)
        return None
    dst, have = ue.reloc_target(src, MATFIX)
    if not have:
        EAL.make_directory(MATFIX)
        if not EAL.duplicate_asset(src, dst):
            _redirect[src] = None
            m("FAIL duplicate %s" % src)
            return None
        # a copy that needs no internal repoint was never saved (fix_asset_internal_refs saves only what it changed): the
        # map was then saved pointing at a package that is not on disk and lost the reference at its next load
        ue.reloc_mark(dst, src)
        try:        # 5.x refuses a wrong sampler type that 4.15 let through: the copy (never the source) gets the type of its texture
            _a = unreal.load_asset(dst)
            if isinstance(_a, unreal.Material): ue.fix_sampler_types(_a, m)
        except Exception as ex: m("sampler repair of %s raised %r" % (dst, ex))
        try: EAL.save_asset(dst)
        except Exception as ex: m("save %s raised %r" % (dst, ex))
        created.append(dst)
        m("relocated %s -> %s" % (src, dst))
    _redirect[src] = dst
    return dst

def fix_asset_internal_refs(dst_pkg):
    """Repoint a relocated asset's own /Game/Maps deps to their MatFix copies."""
    a = unreal.load_asset(dst_pkg)
    if a is None:
        return
    changed = False
    if isinstance(a, unreal.MaterialInstanceConstant):
        par = a.get_editor_property("parent")
        if par is not None and unshippable(pkg_of(par)):
            np = matfix_copy(pkg_of(par))
            if np:
                MEL.set_material_instance_parent(a, unreal.load_asset(np))
                fix_asset_internal_refs(np)
                changed = True
        for tp in list(a.get_editor_property("texture_parameter_values")):
            tex = tp.get_editor_property("parameter_value")
            if tex is not None and unshippable(pkg_of(tex)):
                np = matfix_copy(pkg_of(tex))
                if np:
                    pname = tp.get_editor_property("parameter_info").get_editor_property("name")
                    MEL.set_material_instance_texture_parameter_value(a, pname, unreal.load_asset(np))
                    changed = True
    if isinstance(a, unreal.StaticMesh):
        slots = list(a.get_editor_property("static_materials"))
        for i, slot in enumerate(slots):
            mi = slot.get_editor_property("material_interface")
            if mi is not None and unshippable(pkg_of(mi)):
                np = matfix_copy(pkg_of(mi))
                if np:
                    slots[i] = unreal.StaticMaterial(
                        material_interface=unreal.load_asset(np),
                        material_slot_name=slot.get_editor_property("material_slot_name"))
                    fix_asset_internal_refs(np)
                    changed = True
        if changed:
            a.set_editor_property("static_materials", slots)
    if changed:
        EAL.save_asset(dst_pkg)

# ---- 1. relocate every map-local asset ---------------------------------------
# Which folders are "the map's own"?  Not only /Game/Maps/<MapName>: community
# paks keep their assets under /Game/maps/<some other name>/ (FR-8-Ball-v02's
# live in /Game/maps/FR-8-Ball/).  Take every /Game/Maps/<folder> the map's own
# dump references, plus the classic /Game/Maps/<MapName>.
local_dirs = [MAPS_DIR]
try:
    _txt = open(os.environ.get("MAPPORT_JSON", ""), encoding="utf-8", errors="replace").read()
    for _m in set(re.findall(r'(?:UnrealTournament/Content|/Game)/([Mm]aps/[^/"\\.]+)/', _txt)):
        d = "/Game/" + _m
        if d.lower() not in [x.lower() for x in local_dirs]:
            local_dirs.append(d)
except Exception as ex:
    m("dump scan for map-local folders failed %r" % ex)
srcs = []
# In a commandlet the asset registry has not scanned these folders, and does_asset_exist / duplicate_asset /
# list_assets all answer from the registry: FR-8-Ball-v02 found its 30 packages on disk and then relocated none.
# Scan the map's folders (every spelling) and the MatFix dir before asking.
try:
    _scan = sorted(set(local_dirs) | {"/Game/Maps/" + d.split("/", 3)[3] for d in local_dirs} | {"/Game/maps/" + d.split("/", 3)[3] for d in local_dirs} | {MATFIX})
    unreal.AssetRegistryHelpers.get_asset_registry().scan_paths_synchronous(_scan, True)
    m("asset registry scanned: %s" % ", ".join(_scan))
except Exception as ex:
    m("asset registry scan failed %r" % ex)
_content = unreal.Paths.convert_relative_path_to_full(unreal.Paths.project_content_dir())
def _on_disk(game_dir):
    """Packages of a folder, read from DISK: in a commandlet the asset registry has not scanned
    these folders (list_assets returned 0 for a folder whose assets load fine)."""
    rel = game_dir[len("/Game/"):]; base = os.path.join(_content, rel); found = []
    if not os.path.isdir(base):                       # spelling on disk may differ from the reference's
        for cand in (os.listdir(_content) if os.path.isdir(_content) else []):
            if cand.lower() == rel.split("/")[0].lower():
                base = os.path.join(_content, cand, *rel.split("/")[1:]); break
    for root, _dirs, files in os.walk(base):
        for f in sorted(files):
            if f.endswith(".uasset"):
                found.append("/Game/" + os.path.relpath(os.path.join(root, f[:-7]), _content).replace(os.sep, "/"))
    return found
for _d in local_dirs:
    try:
        _listed = [str(ap).split(".")[0] for ap in EAL.list_assets(_d, recursive=True, include_folder=False)]
        for p in sorted(set(_listed) | set(_on_disk(_d))):
            if p.rsplit("/", 1)[-1] == MAP_SHORT:
                continue   # skip the map package itself
            try:
                if str(EAL.find_asset_data(p).asset_class_path.asset_name) in ("World", "MapBuildDataRegistry"):
                    continue   # another level (or its built data) living in the same folder is not an asset to relocate
            except Exception:
                pass
            if p not in srcs:
                srcs.append(p)
    except Exception as ex:
        m("list_assets %s failed %r" % (_d, ex))
m("map-local assets under %s: %d" % (", ".join(local_dirs), len(srcs)))
for s in srcs:
    matfix_copy(s)
# 2. repoint the relocated copies' internal deps -- ALL relocated copies, not
# just ones created THIS run (a copy left in MatFix by a prior run may still
# carry /Game/Maps texture/parent refs that never got fixed).  Recursion inside
# fix_asset_internal_refs handles parents/textures relocated on the fly.
for dst in list({v for v in _redirect.values() if v}):
    fix_asset_internal_refs(dst)
# also index relocated MESH copies by basename for the no-mesh heuristic
mesh_by_name = {}
for src, dst in _redirect.items():
    if dst and isinstance(unreal.load_asset(dst), unreal.StaticMesh):
        mesh_by_name[dst.rsplit("/", 1)[-1]] = dst

def redirect_mi(mi):
    if mi is None:
        return mi, False
    p = pkg_of(mi)
    if unshippable(p):
        np = matfix_copy(p)
        if np:
            return unreal.load_asset(np), True
    return mi, False

# ---- 3+4. repoint placed actors ----------------------------------------------
world = ue.load_map(OUTPKG)
actors = ue.actors().get_all_level_actors()
m("actors=%d" % len(actors))
dirty = False
n_mesh = n_ovr = n_slot = n_decal = n_assigned = 0
for a in actors:
    label = a.get_actor_label()
    try:
        smcs = a.get_components_by_class(unreal.StaticMeshComponent)
    except Exception:
        smcs = []
    for c in smcs:
        sm = c.get_editor_property("static_mesh")
        # (4) no-mesh BP-default component: assign the relocated map-local mesh
        if sm is None:
            cand = mesh_by_name.get(c.get_name()) or mesh_by_name.get("SM_" + c.get_name())
            if cand:
                c.set_editor_property("static_mesh", unreal.load_asset(cand))
                sm = c.get_editor_property("static_mesh")
                n_assigned += 1; dirty = True
                m("assigned dropped BP mesh %s -> %s" % (c.get_name(), cand))
        if sm is not None and unshippable(pkg_of(sm)):
            np = matfix_copy(pkg_of(sm))
            if np:
                c.set_editor_property("static_mesh", unreal.load_asset(np))
                sm = c.get_editor_property("static_mesh")
                n_mesh += 1; dirty = True
        # mesh-asset slot materials
        if sm is not None:
            slots = list(sm.get_editor_property("static_materials"))
            sch = False
            for i, slot in enumerate(slots):
                nm, ch = redirect_mi(slot.get_editor_property("material_interface"))
                if ch:
                    slots[i] = unreal.StaticMaterial(
                        material_interface=nm,
                        material_slot_name=slot.get_editor_property("material_slot_name"))
                    sch = True; n_slot += 1
            if sch:
                if not ue.converter_built(pkg_of(sm), sm):      # a stock mesh is never saved in place: the component gets a copy
                    np = matfix_copy(pkg_of(sm))
                    if not np:
                        m("FATAL: refusing to write stock asset %s (no copy possible)" % pkg_of(sm)); raise SystemExit(1)
                    sm = unreal.load_asset(np); c.set_editor_property("static_mesh", sm); n_mesh += 1; dirty = True
                sm.set_editor_property("static_materials", slots)
                EAL.save_asset(pkg_of(sm))
        # component override materials
        ovr = list(c.get_editor_property("override_materials"))
        och = False
        for i, mi in enumerate(ovr):
            nm, ch = redirect_mi(mi)
            if ch:
                ovr[i] = nm; och = True; n_ovr += 1
        if och:
            c.set_editor_property("override_materials", ovr)
            dirty = True
    # decal components
    try:
        for dc in a.get_components_by_class(unreal.DecalComponent):
            dm = dc.get_editor_property("decal_material")
            nm, ch = redirect_mi(dm)
            if ch:
                dc.set_editor_property("decal_material", nm)
                n_decal += 1; dirty = True
    except Exception:
        pass

m("repointed: mesh=%d override=%d slot=%d decal=%d bp-mesh-assigned=%d" %
  (n_mesh, n_ovr, n_slot, n_decal, n_assigned))

# ---- 5. reconstruct dropped BP-default decoration meshes as proxy actors ------
# import_map2 cannot recreate BlueprintCreatedComponents (the BP class is not
# recovered), so a map-local decoration mesh referenced ONLY by a Blueprint (the
# spawn-shield, the conveyor belt) vanishes -> missing decoration + the asset,
# though relocated, ships orphaned and the self-audit still flags it.  For each
# relocated map-local mesh SM_<X> that NO placed component uses, find its host
# actor (label carries <X>, convention BP_<X>) and spawn a StaticMeshActor at
# that actor's ALREADY-CORRECT placed transform with the mesh + its map-local
# material, so the decoration renders in the right place.  Generic + defensive.
EAS = ue.actors()
# idempotency: drop any proxy from a prior run before recomputing/ respawning
for a in list(actors):
    try:
        # its own proxies are Recon_<mesh>; Recon_Vol_* are the reconstructed KillZ / pain / water volumes of reconstruct_volumes.py and stay (this line removed them
        # in every map that went through this pass after its volume leg: FudgeFactory UTWaterVolume2, Foundry-WIP6 four pain volumes, ChocolateFactory, 2026-12-25)
        if a.get_actor_label().startswith("Recon_") and not a.get_actor_label().startswith("Recon_Vol_"):
            loss_ok.removed(a, 'relocate_maplocal', 'Recon_ proxy of an earlier run, rebuilt'); EAS.destroy_actor(a)
    except Exception:
        pass
actors = EAS.get_all_level_actors()
used_meshes = set()
for a in actors:
    for c in a.get_components_by_class(unreal.StaticMeshComponent):
        sm = c.get_editor_property("static_mesh")
        if sm:
            used_meshes.add(pkg_of(sm))
n_proxy = 0
for mesh_name, mesh_dst in mesh_by_name.items():
    if mesh_dst in used_meshes:
        continue
    core = mesh_name[3:] if mesh_name.startswith("SM_") else mesh_name
    # spawn a proxy at EVERY matching host (multiple team bases share one mesh)
    hosts = [a for a in actors if core.lower() in a.get_actor_label().lower()]
    if not hosts:
        m("no host actor for dropped decoration %s -- left orphaned" % mesh_name)
        continue
    mesh_asset = unreal.load_asset(mesh_dst)
    mat_asset = None
    for mcand in ("M_%s_Inst" % core, "M_%s" % core):
        mp = MATFIX + "/" + mcand
        if ue.asset_exists(mp):
            mat_asset = unreal.load_asset(mp)
            break
    for host in hosts:
        t = host.get_actor_transform()
        try:
            proxy = EAS.spawn_actor_from_class(unreal.StaticMeshActor, t.translation, t.rotation.rotator())
        except Exception as ex:
            m("proxy spawn failed for %s: %r" % (mesh_name, ex))
            continue
        if proxy is None:
            continue
        proxy.set_actor_label("Recon_" + mesh_name)
        smc = proxy.static_mesh_component
        smc.set_editor_property("static_mesh", mesh_asset)
        try:
            proxy.set_actor_scale3d(t.scale3d)
        except Exception:
            pass
        if mat_asset is not None:
            try:
                smc.set_material(0, mat_asset)
            except Exception:
                pass
        n_proxy += 1
        dirty = True
        m("proxy decoration %s at host %s %s" % (mesh_name, host.get_actor_label(), t.translation))
m("bp-proxy decorations spawned=%d" % n_proxy)

if dirty:
    ok = ue.save_map(world, OUTPKG)
    m("map resaved ok=%s" % ok)

if CREATED_OUT and created:
    with open(CREATED_OUT, "a") as f:
        f.write("\n".join(created) + "\n")
    m("appended %d created pkgs -> %s" % (len(created), CREATED_OUT))
# every copy this run points the map at must be a file on disk
not_saved = 0
for _dst in sorted({v for v in _redirect.values() if v}):
    try:
        if ue._disk_file(_dst) is None:
            EAL.save_asset(_dst)
        if ue._disk_file(_dst) is None:
            not_saved += 1; m("FAIL not saved %s" % _dst)
    except Exception as ex:
        not_saved += 1; m("FAIL not saved %s (%r)" % (_dst, ex))
m("relocated=%d created=%d not_saved=%d" % (len([v for v in _redirect.values() if v]), len(created), not_saved))
m("done")
