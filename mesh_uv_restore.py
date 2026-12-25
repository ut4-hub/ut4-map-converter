"""mesh_uv_restore.py -- give a map's own meshes back the AUTHOR's UV channels.

import_recovered.build_mesh rebuilds a map's own static meshes (mapsrc bundle,
meshes/*.json) from positions/uvs/indices with ONE UV channel and no lightmap
settings, although the JSON carries every channel (uvChannels), the
lightMapCoordinateIndex and the lightMapResolution the author baked with.
Lightmass then maps lightmaps onto the tiling texture UVs ("wrapping UVs" /
"overlapping UVs" warnings, black or garbage lightmaps: FR-Aquarium 250 of them).

For every mesh JSON whose asset exists this leg adds the missing channels to the
EXISTING asset (vertex instances are matched to the JSON vertices by position +
UV0), sets the lightmap index and resolution, and saves it.  Idempotent (a mesh
whose lightmap channel bake prep made afterwards counts as done).

ONLY a mesh the converter built is written (under /Game/RecoveredMaps, or without
an import source file).  An original of the shared editor tree is never touched,
however well it matches: the tree is shared by every map on the host, the client's
base pak ships the stock mesh, and 89 + more tree meshes were rewritten in place
before this rule ("uv-restore SKIPPED tree asset ...", skipped_tree=N).  Follow-up,
not built: a map-local copy under /Game/RecoveredMaps/<fix dir>/<Map>/ with the
authored channels and the map's components repointed to it.  The
rebuild leaves zero-length normals like every description build; rebake_prep
(which runs next) repairs those with its clone.

env: MAPPORT_MESH_DIR (dir with the mesh *.json), MAPPORT_STATUS
"""
import unreal, os, json, glob
import sys as _sys, os as _os
_f = globals().get('__file__') or ''
for _p in (_os.environ.get('MAPPORT_WORK', ''), _os.path.dirname(_os.path.abspath(_f)) if _f else ''):
    if _p and _p not in _sys.path: _sys.path.insert(0, _p)
import ue_compat as ue
MD = os.environ["MAPPORT_MESH_DIR"]; SF = os.environ.get("MAPPORT_STATUS", "/tmp/mesh_uv_restore.txt")
open(SF, "w").close()
def m(s):
    with open(SF, "a") as f: f.write(str(s) + "\n")
    unreal.log("MESHUV: " + str(s))
sms = ue.static_mesh_lib()
def converter_built(pkg, mesh):
    """May this asset be written?  Same test as mesh_normals_inplace.owned (commit 429073b; probe
    takeover/usage/own_probe.txt): ours by folder, or no import source file.  Every original of the editor tree has
    one (an .FBX path); a mesh the pipeline built from a description has none."""
    if pkg.startswith("/Game/RecoveredMaps/"): return True
    if not pkg.startswith("/Game/"): return False
    try:
        d = mesh.get_editor_property("asset_import_data")
        return not (d is not None and d.get_first_filename())
    except Exception:
        return False
def key(p, uv):
    return (round(p[0], 2), round(p[1], 2), round(p[2], 2), round(uv[0], 4), round(uv[1], 4))

done = kept = failed = absent = kept_prep = skipped_pos = skipped_tree = 0
for jf in sorted(glob.glob(os.path.join(MD, "*.json"))):
    try:
        j = json.load(open(jf)); target = j.get("target"); ch = j.get("uvChannels") or []
        if not target or len(ch) < 2: continue
        sm = unreal.load_asset(target)
        if sm is None or not isinstance(sm, unreal.StaticMesh):
            absent += 1; continue
        lci = int(j.get("lightMapCoordinateIndex") or 0); res = int(j.get("lightMapResolution") or 0)
        want = len(ch)
        have = sms.get_num_uv_channels(sm, 0); alci = sm.get_editor_property("light_map_coordinate_index")
        if have >= want and alci == lci:
            kept += 1; continue
        # The source names no lightmap channel (index 0) and the asset has every channel plus a lightmap index of
        # its own: rebake_prep gave it one after an earlier restore.  Restoring again would only set the index back
        # to 0 and zero the normals, and prep would redo its part: 17 meshes of FR-ChurchAttackA3 went round at
        # every rebake.
        if have >= want and lci < 1 and 1 <= alci < have:
            kept += 1; kept_prep += 1; continue
        if not converter_built(target, sm):
            skipped_tree += 1
            m("uv-restore SKIPPED tree asset %s (authored lightmap channel differs; not written)" % target)
            continue
        pos = j.get("positions") or []
        src = {}
        for i, p in enumerate(pos):
            uv0 = ch[0][i] if i < len(ch[0]) and ch[0][i] else (0.0, 0.0)
            src.setdefault(key(p, uv0), i)
        bypos = {}
        for i, p in enumerate(pos):
            bypos.setdefault((round(p[0], 2), round(p[1], 2), round(p[2], 2)), i)
        # Look before writing.  The channels are carried over corner by corner, matched by position + UV0.  When the
        # asset's UV0 is not the JSON's (an asset of the editor tree in another version than the one the map shipped),
        # only the position matches, and every corner on a UV seam gets the UVs of whichever source vertex came first:
        # the "lightmap" then overlaps itself.  79 meshes were restored that way and carry 914 of the 1999 Lightmass UV
        # warnings of 32 maps (FR-DormantCoast 515 of 544).  Such a mesh is left exactly as it is.
        d0 = sm.get_static_mesh_description(0)
        nt = d0.get_triangle_count(); t = 0; seen = 0; c_all = c_pos = 0
        while seen < nt and t < nt * 4 + 16:
            tid = unreal.TriangleID(t); t += 1
            if not d0.is_triangle_valid(tid): continue
            seen += 1
            for vi in d0.get_triangle_vertex_instances(tid):
                v = d0.get_vertex_position(d0.get_vertex_instance_vertex(vi)); uv = d0.get_vertex_instance_uv(vi, 0)
                c_all += 1
                if key((v.x, v.y, v.z), (uv.x, uv.y)) not in src: c_pos += 1
        if c_pos > 0.02 * max(1, c_all):
            skipped_pos += 1
            m("uv-restore SKIPPED %s: %d of %d corners match the source by position only (UV0 differs): left as it is" % (target.rsplit("/", 1)[-1], c_pos, c_all))
            continue
        while sms.get_num_uv_channels(sm, 0) < want:
            if not sms.add_uv_channel(sm, 0): raise RuntimeError("add_uv_channel failed")
        d = sm.get_static_mesh_description(0)
        nt = d.get_triangle_count(); t = 0; seen = 0; n_set = n_pos = n_miss = 0
        while seen < nt and t < nt * 4 + 16:
            tid = unreal.TriangleID(t); t += 1
            if not d.is_triangle_valid(tid): continue
            seen += 1
            for vi in d.get_triangle_vertex_instances(tid):
                v = d.get_vertex_position(d.get_vertex_instance_vertex(vi)); uv = d.get_vertex_instance_uv(vi, 0)
                i = src.get(key((v.x, v.y, v.z), (uv.x, uv.y)))
                if i is None:
                    i = bypos.get((round(v.x, 2), round(v.y, 2), round(v.z, 2)))
                    if i is None: n_miss += 1; continue
                    n_pos += 1
                for k in range(1, want):
                    if i < len(ch[k]) and ch[k][i]:
                        d.set_vertex_instance_uv(vi, unreal.Vector2D(float(ch[k][i][0]), float(ch[k][i][1])), k)
                n_set += 1
        if n_miss > 0.02 * max(1, n_set + n_miss):
            raise RuntimeError("%d of %d corners not matched to a source vertex" % (n_miss, n_set + n_miss))
        c0 = len(sm.static_materials)
        sm.build_from_static_mesh_descriptions([d])
        if len(sm.static_materials) != c0:
            m("WARNING %s: material slot count changed %d -> %d" % (target, c0, len(sm.static_materials)))
        if 0 <= lci < want: sm.set_editor_property("light_map_coordinate_index", lci)
        if res > 0: sm.set_editor_property("light_map_resolution", res)
        try:
            bs = sm.get_editor_property("body_setup")
            if bs is not None: bs.set_editor_property("collision_trace_flag", unreal.CollisionTraceFlag.CTF_USE_COMPLEX_AS_SIMPLE)
        except Exception:
            pass
        ue.assets.save_asset(target, False)
        done += 1
        m("uv-restore %s channels=%d lightmap_index=%d res=%d corners=%d by_pos_only=%d unmatched=%d" % (target.rsplit("/", 1)[-1], sms.get_num_uv_channels(sm, 0), lci, res, n_set, n_pos, n_miss))
    except Exception as ex:
        failed += 1
        m("uv-restore FAILED %s %r" % (os.path.basename(jf), ex))
m("MESH-UV restored=%d already_ok=%d failed=%d asset_absent=%d%s%s" % (done, kept, failed, absent, "%s%s" % (" skipped_uv0_differs=%d" % skipped_pos if skipped_pos else "", " skipped_tree=%d" % skipped_tree if skipped_tree else ""), " (already_ok includes %d with the lightmap channel bake prep made)" % kept_prep if kept_prep else ""))
m("done")
