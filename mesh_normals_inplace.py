"""mesh_normals_inplace.py -- zero-normal meshes that rebake_prep could not take out of use.

rebake_prep rebuilds a converter-built mesh whose vertex normals are all zero as "<name>_N" and repoints the level's
components to it.  That does not reach every user: a component that a Blueprint builds in its construction script
(spline meshes: FR-ChurchAttackA3, 152) or sets from an actor variable (Generic_Lift's platform mesh:
FR-ChurchAttackA3, FR-Canyon_MMT) is rebuilt with the ORIGINAL mesh on every load, and prep ends with
"PREP-CHECK FAIL zero_normal_meshes=N".  No rebuild of an existing asset gives it normals (build settings, its own
description, set_lod_from_static_mesh into it: all measured, all stay at 100 % zero); only a fresh asset does.  So,
for each mesh prep lists as left over ("ZN-LEFT <package>") that the converter built (under /Game/RecoveredMaps, or
without an import source file: an original of the editor tree always has one) and that has a good "_N" clone:
  the original asset is deleted and a duplicate of the clone is saved at the ORIGINAL path (material slots and
  lightmap index / resolution of the original are put back).  Every user, whatever made it, then gets normals.
This runs BEFORE the map is loaded (nothing in memory refers to the mesh), then loads the map and repeats prep's
check; rebake.sh shows this leg's PREP-CHECK line in place of prep's.
Originals of the editor tree are never touched (reported as "ZN-INPLACE skipped").  A mesh with simple collision is skipped too (the
clone does not carry it).  The "_N" clone stays on disk: components of this or another converted map may point at it.
env: MAPPORT_OUTPKG, MAPPORT_STATUS, MAPPORT_ZN_LEFT (prep's status file)
"""
import unreal, os
import sys as _sys, os as _os
_f = globals().get('__file__') or ''
for _p in (_os.environ.get('MAPPORT_SCRIPTS') or _os.environ.get('MAPPORT_WORK', ''), _os.path.dirname(_os.path.abspath(_f)) if _f else '', _os.path.dirname(_os.path.dirname(_os.path.abspath(_f))) if _f else ''):
    if _p and _p not in _sys.path: _sys.path.insert(0, _p)
import ue_compat as ue
PKG = os.environ["MAPPORT_OUTPKG"]
SF = os.environ.get("MAPPORT_STATUS", "/tmp/mesh_normals_inplace.txt")
open(SF, "w").close()
def m(s):
    with open(SF, "a") as f: f.write(str(s) + "\n")
    unreal.log("ZNINPLACE: " + str(s))
EAL = ue.assets
sms = ue.static_mesh_lib()
if sms is None: sms = unreal.EditorStaticMeshLibrary
left = []
try:
    for l in open(os.environ.get("MAPPORT_ZN_LEFT", ""), encoding="utf-8", errors="replace"):
        if l.startswith("ZN-LEFT ") and l.split()[1] not in left: left.append(l.split()[1])
except Exception as ex:
    m("no ZN-LEFT list %r" % ex)
try:
    unreal.AssetRegistryHelpers.get_asset_registry().scan_paths_synchronous(sorted({p.rsplit("/", 1)[0] for p in left}), False)
except Exception as ex:
    m("asset registry scan failed %r" % ex)

# file helpers (pure Python).  Until 2026-12-26 the original was deleted before its replacement existed: FR-U-Party lost 8 meshes (SpeedTree, GSC) that way in a
# content tree it could not write; in a shared tree every later map with these meshes would have lost them too.
def asset_file(p):
    _root = unreal.Paths.convert_relative_path_to_full(unreal.Paths.project_content_dir())
    try:
        import case_fold; return case_fold.asset_file(_root, p)         # the folder spelling that exists in the tree (Maps/p4v vs Maps/P4V)
    except ImportError: return os.path.join(_root, p[len("/Game/"):] + ".uasset")
def keep_original(f):
    """(reason not to touch it | "", {file: bytes}): the asset's files, read before anything is deleted"""
    import tempfile
    if not os.path.isfile(f): return "its file is not on disk", {}
    try:
        with tempfile.TemporaryFile(dir=os.path.dirname(f)): pass            # a read-only mount says yes to nothing but a real write
        with open(f, "r+b"): pass
    except OSError as ex: return "read-only content here (%s)" % (ex.strerror or ex), {}
    return "", {x: open(x, "rb").read() for x in (f, f[:-7] + ".uexp", f[:-7] + ".ubulk") if os.path.isfile(x)}
def put_back(saved):
    ok = bool(saved)
    for f, b in saved.items():
        try:
            with open(f + ".tmp", "wb") as h: h.write(b)
            os.replace(f + ".tmp", f)
        except OSError: ok = False
    return ok
# end of the file helpers

done_n = 0
for p in left:
    try:
        o = unreal.load_asset(p); n = unreal.load_asset(p + "_N") if ue.asset_exists(p + "_N") else None
        if o is not None and not ue.converter_built(p, o):        # the shared test: not a stock package, no import source file
            m("ZN-INPLACE skipped %s: an original of the editor tree (it has an import source file) is not modified; its Blueprint-made users keep zero normals" % p); continue
        if o is None or not isinstance(o, unreal.StaticMesh) or n is None:
            m("ZN-INPLACE skipped %s: %s" % (p, "no mesh" if o is None else "no _N clone")); continue
        zo, zn = ue.zero_normal_fraction(o), ue.zero_normal_fraction(n)
        if zo <= 0.25: m("ZN-INPLACE %s already has normals (%.0f%% zero)" % (p, 100 * zo)); continue
        if zn > 0.25: m("ZN-INPLACE skipped %s: its clone has %.0f%% zero normals too" % (p, 100 * zn)); continue
        if sms.get_simple_collision_count(o) or sms.get_convex_collision_count(o):
            m("ZN-INPLACE skipped %s: carries simple collision (the clone does not)" % p); continue
        mats = list(o.static_materials)
        keep = {k: o.get_editor_property(k) for k in ("light_map_coordinate_index", "light_map_resolution")}
        nuv = sms.get_num_uv_channels(o, 0)
        del o
        why, saved = keep_original(asset_file(p))
        if why: m("ZN-INPLACE skipped %s: %s, nothing changed" % (p, why)); continue
        if not EAL.delete_asset(p):
            m("ZN-INPLACE FAILED %s: the original could not be deleted" % p); continue
        d = EAL.duplicate_asset(p + "_N", p)
        if d is None:
            m("ZN-INPLACE FAILED %s: duplicate of the clone not created; the original is back: %s" % (p, put_back(saved))); continue
        if len(mats) == len(d.static_materials): d.set_editor_property("static_materials", mats)
        for k, v in keep.items():
            if sms.get_num_uv_channels(d, 0) > v or k != "light_map_coordinate_index": d.set_editor_property(k, v)
        ok = EAL.save_asset(p, False)
        if not ok or not os.path.isfile(asset_file(p)):
            m("ZN-INPLACE FAILED %s: the copy could not be saved; the original is back: %s" % (p, put_back(saved))); continue
        z = ue.zero_normal_fraction(d)
        m("ZN-INPLACE %s: replaced by a copy of its _N clone, zero normals %.0f%% -> %.0f%%, uv channels %d -> %d, lightmap index %s res %s, save=%s" % (
            p, 100 * zo, 100 * z, nuv, sms.get_num_uv_channels(d, 0), d.get_editor_property("light_map_coordinate_index"), d.get_editor_property("light_map_resolution"), ok))
        done_n += 1
    except Exception as ex:
        m("ZN-INPLACE ERROR %s %r" % (p, ex))

# the same check prep makes, on the level as it loads now
world = ue.load_map(PKG)
bad = []; seen = set()
for a in ue.actors().get_all_level_actors():
    for c in a.get_components_by_class(unreal.StaticMeshComponent):
        mm = c.static_mesh
        if not mm: continue
        pp = mm.get_path_name()
        if pp in seen: continue
        seen.add(pp)
        try:
            if not (c.is_visible() and not c.get_editor_property("hidden_in_game")): continue
            zf = ue.zero_normal_fraction(mm)
            if zf > 0.25: bad.append("%s(%.0f%%)" % (mm.get_name(), 100 * zf))
        except Exception as ex:
            m("normal check error %s %r" % (pp, ex))
m("ZN-INPLACE meshes=%d replaced=%d" % (len(left), done_n))
m("PREP-CHECK %s zero_normal_meshes=%d %s" % ("FAIL" if bad else "OK", len(bad), " ".join(bad[:12])))
m("done")
