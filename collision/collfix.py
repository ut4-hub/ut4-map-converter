"""collfix.py - the ONE place that makes a map-local collision copy of a stock mesh.

force_collision.py (leg 11.5) and collision_localize.py (leg 11.6) both need "this stock mesh, but with
complex-as-simple collision".  Neither may edit the mesh of the shared editor tree (ue_compat.converter_built), so
both take the copy from here: /Game/RecoveredMaps/CollFix/<Name>, one per stock mesh, shared by every map on the
host (it ships through each map's closure).  The copy carries its source package in the metadata tag CollFixSrc.

Name rule: CollFix/<Name>_<8 hex of sha1 of the lower-cased source package> (16 hex if that is taken by another mesh), the
same on every host.  An existing asset of that name counts when its metadata tag CollFixSrc is this source (a copy without
the tag: same LOD0 triangle count and bounds extent).  A leg that changes the triangles for one map copies it again under
that map's name first (winding_fix.py).
An existing copy that already has the flag is NOT written again (it is shared: a rewrite per map would race between
workers and change a file other maps' paks were cooked from).
"""
import hashlib
import unreal
import ue_compat as ue

CLONE_ROOT = "/Game/RecoveredMaps/CollFix"
TAG = "CollFixSrc"
CAS = unreal.CollisionTraceFlag.CTF_USE_COMPLEX_AS_SIMPLE
EAL = unreal.EditorAssetLibrary

_by_src = {}        # source package -> (copy package, copy asset)
stats = {"made": 0, "reused": 0, "flag_set": 0, "name_clash": 0, "failed": 0}

def pkg_of(obj):
    return obj.get_path_name().split(".")[0]

def is_copy(pkg):
    return str(pkg).startswith(CLONE_ROOT + "/")

def _sig(sm):
    """(LOD0 triangles, bounds extent).  Not the vertex count: later legs rewrite a copy's normals / UVs in place
    (one vertex per corner), which changes vertices but neither triangles nor bounds."""
    try:
        e = sm.get_bounds().box_extent
        return (sm.get_num_triangles(0), e.x, e.y, e.z)
    except Exception:
        return None

def _same_sig(a, b):
    if a is None or b is None or a[0] != b[0]:
        return False
    return all(abs(x - y) <= 0.5 + 0.005 * max(abs(x), abs(y)) for x, y in zip(a[1:], b[1:]))

def _is_copy_of(cl, src_pkg, src_sm, log=None):
    try:
        t = str(EAL.get_metadata_tag(cl, TAG) or "")
    except Exception:
        t = ""
    if t:
        return t.lower() == src_pkg.lower()
    a = _sig(src_sm); b = _sig(cl)                  # copy from before the tag
    if _same_sig(a, b):
        return True
    if log: log("COLLFIX untagged %s differs from %s: tris/extent %s vs %s" % (pkg_of(cl), src_pkg, b, a))
    return False

def has_flag(sm):
    bs = sm.get_editor_property("body_setup")
    return bs is not None and str(bs.get_editor_property("collision_trace_flag")) == str(CAS)

def copy_for(src_pkg, src_sm=None, log=None):
    """(copy package, copy asset, made) for a stock mesh; (None, None, False) when the copy cannot be made.
    The copy has complex-as-simple set and is saved."""
    src_pkg = str(src_pkg).split(".")[0]
    if src_pkg in _by_src:
        p, a = _by_src[src_pkg]; return p, a, False
    if src_sm is None:
        src_sm = unreal.load_asset(src_pkg)
    name = src_pkg.rsplit("/", 1)[-1]
    # the source is always part of the name: every installed map pak shares one path space, and "first come gets the plain
    # name" gave different meshes one path on different build hosts (docs/ASSET-DUPLICATION.md: volcano_coverrock)
    h = hashlib.sha1(src_pkg.lower().encode("utf-8")).hexdigest()
    cands = ["%s_%s" % (name, h[:8]), "%s_%s" % (name, h[:16])]
    dst = None; cl = None; made = False
    for i, cand in enumerate(cands):
        p = CLONE_ROOT + "/" + cand
        if not ue.asset_exists(p):
            dst = p; break
        ex = unreal.load_asset(p)
        if ex is not None and isinstance(ex, unreal.StaticMesh) and _is_copy_of(ex, src_pkg, src_sm, log):
            dst = p; cl = ex; break
        if i == 0:
            stats["name_clash"] += 1
            if log: log("COLLFIX name clash: %s is not a copy of %s -> %s" % (p, src_pkg, cands[1]))
    if dst is None:
        stats["failed"] += 1
        if log: log("COLLFIX-FAIL no free copy name for %s" % src_pkg)
        return None, None, False
    dirty = False
    if cl is None:
        EAL.make_directory(CLONE_ROOT)
        cl = EAL.duplicate_asset(src_pkg, dst)
        if cl is None:
            stats["failed"] += 1
            if log: log("COLLFIX-FAIL duplicate %s -> %s" % (src_pkg, dst))
            return None, None, False
        try: EAL.set_metadata_tag(cl, TAG, src_pkg)
        except Exception: pass
        made = True; dirty = True; stats["made"] += 1
    else:
        stats["reused"] += 1
    if not has_flag(cl):
        bs = cl.get_editor_property("body_setup")
        if bs is None:
            cl.set_editor_property("body_setup", unreal.BodySetup())
            bs = cl.get_editor_property("body_setup")
        bs.set_editor_property("collision_trace_flag", CAS)
        dirty = True; stats["flag_set"] += 1
    if ue.set_cas_readable(cl):
        dirty = True
    if dirty:
        EAL.save_asset(dst, False)          # duplicate_asset alone does not write the file
        if ue._disk_file(dst) is None:
            stats["failed"] += 1
            if log: log("COLLFIX-FAIL not on disk after save: %s" % dst)
            return None, None, False
    _by_src[src_pkg] = (dst, cl)
    return dst, cl, made

def scripted(c):
    """True for a component a Blueprint construction script makes: a repoint would not survive the next load."""
    try:
        return "USER_CONSTRUCTION" in str(c.get_editor_property("creation_method")).upper()
    except Exception:
        return False
