"""rebake_prep.py -- make a reconstructed map BAKEABLE by Lightmass.

Runs after faithful_restore (MAPPORT_FAITHFUL_LIGHTS=1) and before the
lighting build:
  * pipeline-built meshes (BSP shell / landscape / recovered custom meshes
    under /Game/RecoveredMaps) are created with a single (often degenerate) UV
    set: give them generated, non-overlapping lightmap UVs + a lightmap
    resolution scaled to their size, else Lightmass bakes garbage onto them;
  * a map with no LightmassImportanceVolume gets one fitted to its static
    geometry (without it Lightmass spends its photons on the whole world box);
  * WorldSettings.bForceNoPrecomputedLighting is cleared.
env: MAPPORT_OUTPKG, MAPPORT_STATUS, MAPPORT_LM_MAXRES (default 1024)
"""
import unreal, os, math
import sys as _sys, os as _os
_f = globals().get('__file__') or ''
for _p in (_os.environ.get('MAPPORT_SCRIPTS') or _os.environ.get('MAPPORT_WORK', ''), _os.path.dirname(_os.path.abspath(_f)) if _f else '', _os.path.dirname(_os.path.dirname(_os.path.abspath(_f))) if _f else ''):
    if _p and _p not in _sys.path: _sys.path.insert(0, _p)
import ue_compat as ue
import loss_ok
import light_guid
PKG = os.environ["MAPPORT_OUTPKG"]
SF = os.environ.get("MAPPORT_STATUS", "/tmp/rebake_prep.txt")
MAXRES = int(os.environ.get("MAPPORT_LM_MAXRES", "1024"))
open(SF, "w").close()
def m(s):
    with open(SF, "a") as f: f.write(str(s) + "\n")
    unreal.log("REBAKEPREP: " + str(s))

world = ue.load_map(PKG)
eas = ue.actors()
sms = ue.static_mesh_lib()
if sms is None:                      # editor subsystems are not created in a commandlet
    sms = unreal.EditorStaticMeshLibrary
actors = list(eas.get_all_level_actors())

def res_for(mesh):
    try:
        b = mesh.get_bounds()
        e = b.box_extent
        d = 2.0 * math.sqrt(e.x * e.x + e.y * e.y + e.z * e.z)
    except Exception:
        d = 1000.0
    r = 64 if d < 1000 else 128 if d < 3000 else 256 if d < 8000 else 512 if d < 20000 else 1024
    return min(r, MAXRES)

# A rebake of an already prepared map: components point at the "<name>_N" normal clones of an earlier prep.  Go
# back to the source mesh (mesh_uv_restore may just have given it the author's UV channels); the clone is remade below.
unclone = 0
for a in actors:
    for c in a.get_components_by_class(unreal.StaticMeshComponent):
        mesh = c.static_mesh
        if not mesh or not mesh.get_name().endswith("_N"): continue
        op = mesh.get_path_name().split(".")[0][:-2]
        try:
            o = unreal.load_asset(op) if ue.asset_exists(op) else None
            if o is not None and isinstance(o, unreal.StaticMesh):
                c.set_editor_property("static_mesh", o); unclone += 1
        except Exception:
            pass
if unclone: m("components pointed back from _N clones to their source mesh: %d" % unclone)

# ---- lights whose power Lightmass cannot compute.  FPointLight::Power() of an inverse-squared light with attenuation
# radius 0 is I / 0 * 0 = NaN.  One such light makes the whole light CDF NaN, every indirect photon gets a NaN colour,
# FLinearColor::ToRGBE asserts ("narrowing conversion, In = -2147483519"), and the crashed UnrealLightmass never exits:
# the editor waits for it for hours (FR-MeltDown family, six stock TeamDeco lights the mapper switched off with radius 0).
# A light with radius 0 lights nothing, so bAffectsWorld=False ("same effect as deleting the light") changes no pixel.
_dead, _bad = 0, []
for a in actors:
    for c in a.get_components_by_class(unreal.LightComponent):
        vals = {}
        for k in ("intensity", "indirect_lighting_intensity", "attenuation_radius"):
            try: vals[k] = float(c.get_editor_property(k))
            except Exception: pass          # directional lights have no radius
        reason = [k for k, v in vals.items() if not math.isfinite(v)]
        if vals.get("attenuation_radius", 1.0) <= 0.0: reason.append("radius<=0")
        if not reason: continue
        try:
            if c.get_editor_property("affects_world"):
                c.set_editor_property("affects_world", False)
                _dead += 1
            if c.get_editor_property("affects_world"): _bad.append(a.get_actor_label())
        except Exception as ex:
            _bad.append("%s %r" % (a.get_actor_label(), ex))
        m("light disabled for the bake (%s): %s.%s" % (",".join(reason), a.get_actor_label(), c.get_name()))
m("LIGHT-CHECK %s disabled=%d%s" % ("FAIL" if _bad else "OK", _dead, (" still enabled: " + ", ".join(_bad[:8])) if _bad else ""))
# ---- the power the bake starts with, against the source dump (light_sum.py): a cap that was not undone shows here
try:
    import json, light_sum
    _keys = set()
    _src = light_sum.source_sums(json.load(open(os.environ["MAPPORT_JSON"], encoding="utf-8")), _keys)
    _rows = []
    for a in actors:
        for c in a.get_components_by_class(unreal.LightComponent):
            try:
                if not c.get_editor_property("affects_world") or not c.is_visible(): continue
                _rows.append((a.get_actor_label(), a.get_name(), c.get_name(), c.get_class().get_name(), float(c.get_editor_property("intensity"))))
            except Exception: pass
    _lvl = light_sum.level_sums(_rows, _keys)
    m(light_sum.verdict(_src, _lvl))
except Exception as ex:
    m("LIGHT-SUM INFO not run: %r" % ex)
seen, fixed, kept, hidden, nouv, zeron, ownpath = set(), 0, 0, 0, 0, 0, 0
skipped_tree = 0
LIT_ID, NO_ID = set(), []   # hidden converter meshes that got a Lightmass id (light_guid.py)
REPLACED = {}   # old mesh path -> rebuilt mesh (see ue.clone_with_normals)
lo = [1e18, 1e18, 1e18]; hi = [-1e18, -1e18, -1e18]; nb = 0
for a in actors:
    for c in a.get_components_by_class(unreal.StaticMeshComponent):
        mesh = c.static_mesh
        if not mesh:
            continue
        try:
            vis = c.is_visible() and not c.get_editor_property("hidden_in_game") and not a.is_hidden_ed()
        except Exception:
            vis = True
        if not vis:
            # invisible collision stand-ins must not shadow the visible shell twice
            try:
                if c.get_editor_property("cast_shadow"):
                    c.set_editor_property("cast_shadow", False); hidden += 1
            except Exception:
                pass
            p = mesh.get_path_name()
            if p.startswith("/Game/RecoveredMaps/") and p not in LIT_ID:
                LIT_ID.add(p)
                why = light_guid.give_lighting_id(mesh, lambda pkg: ue.assets.save_asset(pkg, False))
                if why: NO_ID.append("%s: %s" % (mesh.get_name(), why))
            continue
        if isinstance(a, unreal.StaticMeshActor) and c.mobility == unreal.ComponentMobility.STATIC:
            o, e = a.get_actor_bounds(False)
            if max(e.x, e.y, e.z) < 60000.0:          # ignore sky domes / backdrop shells
                for i, (lv, hv) in enumerate(((o.x - e.x, o.x + e.x), (o.y - e.y, o.y + e.y), (o.z - e.z, o.z + e.z))):
                    lo[i] = min(lo[i], lv); hi[i] = max(hi[i], hv)
                nb += 1
        p = mesh.get_path_name()
        if p in REPLACED:                       # another component of a mesh already rebuilt with normals
            c.set_editor_property("static_mesh", REPLACED[p]); continue
        if p in seen:
            continue
        seen.add(p)
        # Which meshes did the converter build?  Everything under /Game/RecoveredMaps, and the map's own meshes
        # that import_recovered rebuilt at their ORIGINAL path (e.g. /Game/RestrictedAssets/Maps/P4V/...): those
        # carry one UV channel and zero-length normals too (FR-Aquarium: 678 of its 1087 mesh actors, baked with
        # 240 "wrapping UVs" warnings and black walls).  Zero normals are the signature; stock meshes have none.
        if not p.startswith("/Game/RecoveredMaps/"):
            try:
                if ue.zero_normal_fraction(mesh) <= 0.5:      # movable components too: zero normals are black under dynamic light as well
                    continue
            except Exception:
                continue
            # Zero normals are NOT proof of ownership: an original of the shared editor tree has them too once a leg
            # rebuilt it from its description (the author-UV leg did, 2026-12-24), and the unwrap + save below then
            # rewrote the tree file for every map on the host.  Only a converter-built mesh is written, here and as
            # an "_N" clone beside it (ue.converter_built).  Follow-up, not built: a map-local copy under
            # /Game/RecoveredMaps/ with the components repointed.
            if not ue.converter_built(p, mesh):
                skipped_tree += 1
                m("prep SKIPPED tree asset %s (zero normals; no lightmap UVs authored, no _N clone, not written)" % p.split(".")[0])
                continue
            ownpath += 1
        try:
            nuv = sms.get_num_uv_channels(mesh, 0)
            lci = mesh.get_editor_property("light_map_coordinate_index")
            bs = sms.get_lod_build_settings(mesh, 0)
            # A mesh with a lightmap index of 1 or more inside its channels has a lightmap channel: the author's (put
            # back by mesh_uv_restore) or ours from an earlier prep.  The build-settings flag says nothing here (it is
            # on for every converter-built mesh), and testing it sent every mesh with an AUTHORED index of 2 or more
            # to the unwrap below, which writes channel 1 (an authored texture channel) and moves the index to 1.
            if nuv >= 2 and 1 <= lci < nuv:
                kept += 1                      # authored lightmap channel survived recovery
                raise StopIteration
            r = res_for(mesh)
            if nuv >= 2 and bs.generate_lightmap_u_vs and lci == 1:
                kept += 1                      # engine-generated channel already present
                raise StopIteration
            # Converter-built meshes: author the channel ourselves (the engine
            # generator has no source model to work on), keeping collision.
            c0 = (sms.get_simple_collision_count(mesh), sms.get_convex_collision_count(mesh), len(mesh.static_materials))
            st = ue.author_lightmap_uvs(mesh, r)
            c1 = (sms.get_simple_collision_count(mesh), sms.get_convex_collision_count(mesh), len(mesh.static_materials))
            if c0 != c1:
                m("WARNING %s: collision/material counts changed by the rebuild %s -> %s" % (p, c0, c1))
            ue.assets.save_asset(p.split(".")[0], False)
            fixed += 1
            m("lightmap-uv %s res=%d charts=%d tris=%d texels/uu=%s conflicts=%d" % (p.rsplit(".", 1)[-1], r, st["charts"], st["tris"], st["texels_per_unit"], st["shared_corner_conflicts"]))
        except StopIteration:
            pass
        except Exception as ex:
            nouv += 1
            m("lightmap-uv fail %s %r" % (p, ex))
        # Normal repair comes AFTER the UV step on purpose: authoring UVs rebuilds the mesh from its
        # description (which zeroes normals again); the clone below keeps the UV channels and gets normals.
        try:
            if ue.zero_normal_fraction(mesh) > 0.5:
                if sms.get_simple_collision_count(mesh) or sms.get_convex_collision_count(mesh):
                    m("NORMALS NOT REPAIRED %s: zero normals but the mesh carries simple collision (not copied by the clone)" % p)
                else:
                    f = ue.clone_with_normals(mesh)
                    REPLACED[p] = f
                    c.set_editor_property("static_mesh", f)
                    ue.assets.save_asset(f.get_path_name().split(".")[0], False)
                    zeron += 1
                    m("normals %s: all vertex normals were zero -> rebuilt as %s (normals recomputed)" % (p.rsplit(".", 1)[-1], f.get_name()))
                    mesh = f; p = f.get_path_name()
        except Exception as ex:
            m("normal repair failed %s %r" % (p, ex))
# ---- sky domes do not shadow the sky.  A backdrop-sized mesh with an unlit material that encloses the map
# (SM_Skydome scaled 1000x in FR-Aquarium) casts static shadows by default and then blocks the map's own
# environment / sky light in Lightmass: shadow sides bake black.  Epic's BP_Sky_Sphere has shadows off.
def _unlit(c):
    try:
        mats = [c.get_material(i) for i in range(c.get_num_materials())]
        mats = [x for x in mats if x]
        return bool(mats) and all(x.get_base_material().get_editor_property("shading_model") == unreal.MaterialShadingModel.MSM_UNLIT for x in mats)
    except Exception:
        return False
domes = 0
if nb:
    gc = [(lo[i] + hi[i]) / 2.0 for i in range(3)]
    for a in actors:
        if not isinstance(a, unreal.StaticMeshActor): continue
        try:
            o, e = a.get_actor_bounds(False)
            if max(e.x, e.y, e.z) < 60000.0: continue
            if not all(abs(gc[i] - (o.x, o.y, o.z)[i]) < (e.x, e.y, e.z)[i] for i in range(3)): continue      # must enclose the map
            for c in a.get_components_by_class(unreal.StaticMeshComponent):
                if c.static_mesh and _unlit(c) and c.get_editor_property("cast_shadow"):
                    c.set_editor_property("cast_shadow", False); domes += 1
                    m("sky dome %s (%s): static shadow casting off" % (a.get_actor_label(), c.static_mesh.get_name()))
        except Exception as ex:
            m("sky dome check error %s %r" % (a.get_actor_label(), ex))
m("recovered meshes: own_path_meshes=%d sky_domes_noshadow=%d lightmap UVs generated=%d kept_authored=%d hidden_noshadow=%d FAILED_no_uv=%d zero_normal_meshes_fixed=%d%s" % (ownpath, domes, fixed, kept, hidden, nouv, zeron, " skipped_tree=%d" % skipped_tree if skipped_tree else ""))
m(light_guid.verdict(len(LIT_ID), NO_ID))

try:
    ws = world.get_world_settings()
    if ws.get_editor_property("force_no_precomputed_lighting"):
        ws.set_editor_property("force_no_precomputed_lighting", False)
        m("cleared bForceNoPrecomputedLighting")
except Exception as ex:
    m("ws err %r" % ex)

# ---- hard check: no visible converter-built mesh may go into the bake with zero-length normals
# (it would bake black and still pass a "does it load" check: FR-AlphainSpain's terrain did).
bad = []
for pp, zf in ue.visible_zero_normal_meshes(log=m):
    bad.append("%s(%.0f%%)" % (pp.rsplit("/", 1)[-1], 100 * zf))
    m("ZN-LEFT %s" % pp)        # mesh_normals_inplace.py takes these (users a component repoint cannot reach)
m("PREP-CHECK %s zero_normal_meshes=%d %s" % ("FAIL" if bad else "OK", len(bad), " ".join(bad[:12])))

# ---- exposure of a map that had NO PostProcessVolume.  The convert legs give every map a PPV ("PPV_Restored") and
# restore_sky pins its exposure (bias -1.5, min 0.35, max 1.0) - meant for the unbaked stand-in lighting.  When the
# source map has its own PPVs the faithful restore replaces it; when it has none, that pin stays and the baked map
# shows 1.5 stops darker than the original, which ran on the project default (fixed exposure).  Clear the pin.
try:
    import json as _json
    _dump = _json.load(open(os.environ.get("MAPPORT_JSON", ""), encoding="utf-8", errors="replace"))
    _src_ppv = sum(1 for e in _dump if e.get("Type") == "PostProcessVolume")
    if _src_ppv == 0:
        for a in actors:
            if a.get_class().get_name() == "PostProcessVolume" and a.get_actor_label() == "PPV_Restored":
                st = a.get_editor_property("settings")
                was = (st.auto_exposure_bias, st.auto_exposure_min_brightness, st.auto_exposure_max_brightness, st.override_auto_exposure_bias)
                for k in ("override_auto_exposure_min_brightness", "override_auto_exposure_max_brightness", "override_auto_exposure_bias", "override_auto_exposure_method"):
                    st.set_editor_property(k, False)
                # the stored values go neutral too (the project default: fixed exposure, bias 1.0), so that a later step that sets an override flag cannot bring the -1.5 back
                st.set_editor_property("auto_exposure_bias", 1.0); st.set_editor_property("auto_exposure_min_brightness", 1.0); st.set_editor_property("auto_exposure_max_brightness", 1.0)
                a.set_editor_property("settings", st)
                m("exposure: source map has no PostProcessVolume -> cleared the converter's exposure pin on PPV_Restored and set its stored values neutral (1.0/1.0/1.0; was bias,min,max,override=%s)" % (was,))
except Exception as ex:
    m("exposure pin check skipped %r" % ex)

# ---- importance volume.  Lightmass spends photons and final-gather quality only inside it; with none it
# says "No importance volume found" and treats the whole scene (sky dome, backdrop) as important.
def _liv_extent(a):
    try:
        _o, e = a.get_actor_bounds(False)
        return max(e.x, e.y, e.z)
    except Exception:
        return 0.0
livs = [a for a in actors if isinstance(a, unreal.LightmassImportanceVolume)]
# A volume whose brush came through a T3D import without model bounds looks fine here (actor bounds) but reaches
# Lightmass with radius 0 (CTF-Castle).  rebake.sh sees that in the bake log and reruns prep with
# MAPPORT_LIV_REPLACE=1: every volume is then replaced by a spawned one of the same box.
if os.environ.get("MAPPORT_LIV_REPLACE", "0") == "1":
    for a in list(livs):
        try:
            o, e = a.get_actor_bounds(False)
            if max(e.x, e.y, e.z) < 50.0: continue
            n = eas.spawn_actor_from_class(unreal.LightmassImportanceVolume, o, unreal.Rotator(0, 0, 0))
            n.set_actor_scale3d(unreal.Vector(e.x / 100.0, e.y / 100.0, e.z / 100.0)); n.set_actor_label(a.get_actor_label() + "_Box")
            m("LightmassImportanceVolume %s replaced by a spawned box center=%s half=%s" % (a.get_actor_label(), [round(o.x), round(o.y), round(o.z)], [round(e.x), round(e.y), round(e.z)]))
            loss_ok.removed(a, 'rebake_prep', 'LightmassImportanceVolume replaced by a spawned box of the same extent'); eas.destroy_actor(a); livs.remove(a); livs.append(n)
        except Exception as ex:
            m("LIV replace failed %r" % ex)
for a in livs:
    if _liv_extent(a) < 50.0:                 # an empty brush does not count (CTF-Castle baked with importance radius 0)
        m("LightmassImportanceVolume %s has no extent -> replaced by a fitted one" % a.get_actor_label())
        loss_ok.removed(a, 'rebake_prep', 'LightmassImportanceVolume without extent replaced by a fitted one'); eas.destroy_actor(a)
# a volume the author drew hundreds of kilometres wide (CTF-w00t-v04: half 363k uu; the volumetric grid is clamped and Lightmass crashes)
LIV_MAX = float(os.environ.get("MAPPORT_LIV_MAX", "150000"))
for a in [x for x in actors if isinstance(x, unreal.LightmassImportanceVolume) and x in livs]:
    if _liv_extent(a) > LIV_MAX:
        m("LightmassImportanceVolume %s oversized (half %.0f uu, limit %.0f) -> replaced by a fitted one" % (a.get_actor_label(), _liv_extent(a), LIV_MAX))
        loss_ok.removed(a, 'rebake_prep', 'oversized LightmassImportanceVolume replaced by a fitted one'); eas.destroy_actor(a); livs.remove(a)
livs = [a for a in livs if _liv_extent(a) >= 50.0] if livs else []
has_liv = bool(livs)
ok = ue.save_map(world, PKG)
if not has_liv:
    # the playable area: where the game actors are (starts, pickups, bases, pads), padded; never beyond the static geometry
    GAME = ("PlayerStart", "Pickup", "WeaponBase", "PowerupBase", "ArmorBase", "Health_", "JumpPad", "_Lift", "FlagBase", "FlagSpawner",
            "DeliveryPoint", "RallyPoint", "WeaponLocker", "SupplyChest")
    pts = []
    for a in actors:
        try:
            if any(k in a.get_class().get_name() for k in GAME):
                l = a.get_actor_location(); pts.append((l.x, l.y, l.z))
        except Exception:
            pass
    if nb:
        glo = [lo[i] - 200.0 for i in range(3)]; ghi = [hi[i] + 200.0 for i in range(3)]
    else:                                       # a pure-BSP map has no static meshes to bound it (DM-Mik14b)
        glo = [-1e18] * 3; ghi = [1e18] * 3
    if not nb and len(pts) < 4:                 # nothing to fit to: bound every placed actor
        for a in actors:
            try:
                l = a.get_actor_location(); pts.append((l.x, l.y, l.z))
            except Exception:
                pass
    if len(pts) >= 4:
        PAD = (float(os.environ.get("MAPPORT_LIV_PAD_XY", "2500")),) * 2 + (float(os.environ.get("MAPPORT_LIV_PAD_Z", "1500")),)
        blo = [max(glo[i], min(q[i] for q in pts) - PAD[i]) for i in range(3)]
        bhi = [min(ghi[i], max(q[i] for q in pts) + PAD[i]) for i in range(3)]
        src = "%d game actors" % len(pts)
    elif nb:
        blo, bhi, src = glo, ghi, "static geometry"
    else:
        blo, bhi, src = [-5000.0] * 3, [5000.0] * 3, "nothing (default box)"
    c = [(blo[i] + bhi[i]) / 2.0 for i in range(3)]
    h = [max((bhi[i] - blo[i]) / 2.0, 100.0) for i in range(3)]
    # same way the nav leg makes its bounds volume: a spawned volume carries a 200-unit cube brush, scaled to size
    # (a T3D-imported brush with explicit polygons came out without bounds: Lightmass still said "No importance volume found")
    liv = eas.spawn_actor_from_class(unreal.LightmassImportanceVolume, unreal.Vector(c[0], c[1], c[2]), unreal.Rotator(0, 0, 0))
    liv.set_actor_scale3d(unreal.Vector(h[0] / 100.0, h[1] / 100.0, h[2] / 100.0))
    liv.set_actor_label("LightmassImportanceVolume_Fit")
    ext = _liv_extent(liv)
    ok = ue.save_map(world, PKG)
    m("no LightmassImportanceVolume in source: fitted one to %s center=%s half=%s actor_extent=%.0f%s" % (
        src, [round(x) for x in c], [round(x) for x in h], ext, "" if ext >= 50.0 else " LIV-FIT FAILED (no extent)"))
else:
    m("LightmassImportanceVolume present=%s" % has_liv)
# Lightmass (FStaticLightingSystem::GetImportanceBounds) reports "Importance bounds radius 0.0" when the volumes'
# bounding sphere is larger than the scene's or centred outside it; rebake.sh needs the radius to tell the harmless
# first case (the volume encloses everything: CTF-Castle, DM-Mik14b) from a misplaced volume.
try:
    _lo = [1e30] * 3; _hi = [-1e30] * 3
    for a in (livs if has_liv else [liv]):
        o, e = a.get_actor_bounds(False)
        for i, (oc, ec) in enumerate(((o.x, e.x), (o.y, e.y), (o.z, e.z))):
            _lo[i] = min(_lo[i], oc - ec); _hi[i] = max(_hi[i], oc + ec)
    m("LIV-BOUNDS radius=%.1f center=%s" % (0.5 * sum((_hi[i] - _lo[i]) ** 2 for i in range(3)) ** 0.5, [round((_lo[i] + _hi[i]) / 2.0) for i in range(3)]))
except Exception as ex:
    m("LIV-BOUNDS unknown %r" % ex)
m("save=%s" % ok)
m("done")
