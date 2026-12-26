"""mesh_uv_restore.py -- give a map's own meshes back the AUTHOR's UV channels.

import_recovered.build_mesh rebuilds a map's own static meshes (mapsrc bundle,
meshes/*.json) from positions/uvs/indices with ONE UV channel and no lightmap
settings, although the JSON carries every channel (uvChannels), the
lightMapCoordinateIndex and the lightMapResolution the author baked with.
Lightmass then maps lightmaps onto the tiling texture UVs ("wrapping UVs" /
"overlapping UVs" warnings, black or garbage lightmaps: FR-Aquarium 250 of them).

For every mesh JSON whose asset exists this leg adds the missing channels to the
EXISTING asset, sets the lightmap index and resolution, and saves it.  Idempotent
(a mesh whose lightmap channel bake prep made afterwards counts as done).

Matching is per TRIANGLE (uv_match.py): the three corners of an asset triangle
(position + UV0) must be the corners of a source triangle, and each corner takes
that triangle's own vertex.  The earlier corner-by-corner rule (first source vertex
with that position + UV0) gave every corner on a seam of the lightmap unwrap the
wrong side's UV and left float-rounding misses at their old value: FR-CWLv9d's
CWLwoodpillar / CWLbridge2 baked with 138 "overlapping UVs" warnings from 1.0 % /
0.7 % wrong and 0.3 % / 0.2 % unmatched corners.
GUARD: nothing is written unless EVERY triangle is matched ("uv-restore SKIPPED
... not matched", skipped_unmatched=N / skipped_uv0_differs=N); the mesh then keeps
what it has (bake prep's generated unwrap).  A partial match writes garbage by
construction, and no share of it is harmless: one unmatched corner stretches a
triangle across the unwrap (0.3 % of the corners left at 0,0 = 26 % of the texels
covered twice; Lightmass warns above 1 %).  MAPPORT_UV_MAX_UNMATCHED (default 0)
is that limit as a share of the triangles.
A mesh that already has the channels and the author's lightmap index is CHECKED
against the source, not trusted: where a channel differs it is restored again
("uv-restore ... repaired=N" triangles), which repairs what the old rule wrote.

ONLY a mesh the converter built is written (ue_compat.converter_built: under
/Game/RecoveredMaps, or no stock package and no import source file).  An original of the shared editor tree is never touched,
however well it matches: the tree is shared by every map on the host, the client's
base pak ships the stock mesh, and 89 + more tree meshes were rewritten in place
before this rule ("uv-restore SKIPPED tree asset ...", skipped_tree=N).  Follow-up,
not built: a map-local copy under /Game/RecoveredMaps/<fix dir>/<Map>/ with the
authored channels and the map's components repointed to it.  The
rebuild leaves zero-length normals like every description build; rebake_prep
(which runs next) repairs those with its clone.

env: MAPPORT_MESH_DIR (dir with the mesh *.json), MAPPORT_STATUS, MAPPORT_UV_MAX_UNMATCHED,
     MAPPORT_LEG_DIR (optional: where uv_match.py is when it is not in the work dir)
"""
import unreal, os, json, glob
import sys as _sys, os as _os
_f = globals().get('__file__') or ''
for _p in (_os.environ.get('MAPPORT_SCRIPTS') or _os.environ.get('MAPPORT_WORK', ''), _os.path.dirname(_os.path.abspath(_f)) if _f else '', _os.environ.get('MAPPORT_LEG_DIR', '')):   # MAPPORT_LEG_DIR: a proof run's own copies (takeover/<dir>) come first
    if _p and _p not in _sys.path: _sys.path.insert(0, _p)
import ue_compat as ue
import uv_match
MD = os.environ["MAPPORT_MESH_DIR"]; SF = os.environ.get("MAPPORT_STATUS", "/tmp/mesh_uv_restore.txt")
open(SF, "w").close()
def m(s):
    with open(SF, "a") as f: f.write(str(s) + "\n")
    unreal.log("MESHUV: " + str(s))
sms = ue.static_mesh_lib()
MAXUN = float(os.environ.get("MAPPORT_UV_MAX_UNMATCHED", "0"))

def read_tris(d, nch):
    """per valid triangle of a mesh description: (vertex instances, (position, uv0) per corner, {channel: uv} per corner
    for the channels 1..nch-1)"""
    nt = d.get_triangle_count(); t = 0; seen = 0; vis = []; corners = []; uvs = []
    while seen < nt and t < nt * 4 + 16:
        tid = unreal.TriangleID(t); t += 1
        if not d.is_triangle_valid(tid): continue
        seen += 1; tv = list(d.get_triangle_vertex_instances(tid)); tc = []; tu = []
        for vi in tv:
            v = d.get_vertex_position(d.get_vertex_instance_vertex(vi)); uv = d.get_vertex_instance_uv(vi, 0)
            tc.append(((v.x, v.y, v.z), (uv.x, uv.y)))
            cu = {}
            for k in range(1, nch):
                u = d.get_vertex_instance_uv(vi, k); cu[k] = (u.x, u.y)
            tu.append(cu)
        if len(tv) != 3: continue
        vis.append(tv); corners.append(tc); uvs.append(tu)
    return vis, corners, uvs

def shared_conflicts(vis, assign, src, want):
    """corners that share a vertex instance with a corner needing another UV (the converter makes one instance per
    corner; an asset built otherwise cannot carry a seam and must not be written)"""
    seen = {}; n = 0
    for tv, a in zip(vis, assign):
        if a is None: continue
        for vi, i in zip(tv, a):
            p = seen.setdefault(vi.id_value, i)
            if p != i and any(src.uv(c, p) != src.uv(c, i) for c in range(1, want)): n += 1
    return n

done = kept = failed = absent = kept_prep = skipped_pos = skipped_tree = skipped_un = repaired = 0
for jf in sorted(glob.glob(os.path.join(MD, "*.json"))):
    try:
        j = json.load(open(jf)); target = j.get("target"); ch = j.get("uvChannels") or []
        if not target or len(ch) < 2: continue
        sm = unreal.load_asset(target)
        if sm is None or not isinstance(sm, unreal.StaticMesh):
            absent += 1; continue
        name = target.rsplit("/", 1)[-1]
        lci = int(j.get("lightMapCoordinateIndex") or 0); res = int(j.get("lightMapResolution") or 0)
        want = len(ch)
        have = sms.get_num_uv_channels(sm, 0); alci = sm.get_editor_property("light_map_coordinate_index")
        # The source names no lightmap channel (index 0) and the asset has every channel plus a lightmap index of
        # its own: rebake_prep gave it one after an earlier restore.  Restoring again would only set the index back
        # to 0 and zero the normals, and prep would redo its part: 17 meshes of FR-ChurchAttackA3 went round at
        # every rebake.
        if have >= want and lci < 1 and 1 <= alci < have:
            kept += 1; kept_prep += 1; continue
        state_ok = have >= want and alci == lci          # channels and index are there; whether they are the AUTHOR's is checked below
        if state_ok and lci < 1:
            kept += 1; continue
        if not ue.converter_built(target, sm):
            if state_ok: kept += 1; continue
            skipped_tree += 1
            m("uv-restore SKIPPED tree asset %s (authored lightmap channel differs; not written)" % target)
            continue
        # Look before writing: match every triangle to the source (see the header).  Nothing below this block is
        # reached, and nothing of the asset is touched, unless the match is complete.
        src = uv_match.Source(j)
        vis, corners, uvs = read_tris(sm.get_static_mesh_description(0), have if state_ok else 1)
        assign, st = src.match(corners)
        nt = max(1, st["triangles"]); c_all = 3 * nt
        if st["unmatched"] > MAXUN * nt:
            # an asset whose UV0 is not the JSON's (another version of the mesh than the one the map shipped): 79
            # meshes were once written from position-only matches and carried 914 of 1999 Lightmass UV warnings
            if st["by_pos_only"] > 0.02 * c_all: skipped_pos += 1
            else: skipped_un += 1
            m("uv-restore SKIPPED %s: %d of %d triangles not matched to a source triangle (corners matching by position only, UV0 differs: %d; without a source position: %d): left as it is%s" % (
                name, st["unmatched"], st["triangles"], st["by_pos_only"], st["no_source"], " (has the channels and the author's index, NOT verified)" if state_ok else ""))
            continue
        nc = shared_conflicts(vis, assign, src, want)
        if nc:
            skipped_un += 1
            m("uv-restore SKIPPED %s: %d corners share a vertex instance with a corner that needs another UV: left as it is" % (name, nc))
            continue
        bad = 0
        if state_ok:
            bad = src.differing(assign, uvs, list(range(1, want)))
            if not bad:
                kept += 1; continue
        while sms.get_num_uv_channels(sm, 0) < want:
            if not sms.add_uv_channel(sm, 0): raise RuntimeError("add_uv_channel failed")
        d = sm.get_static_mesh_description(0)
        vis, corners, _u = read_tris(d, 1)
        assign, st2 = src.match(corners)             # the description is read again after the channels were added
        if st2["unmatched"] != st["unmatched"] or len(vis) != st["triangles"]:
            raise RuntimeError("the description changed between the check and the write (%d/%d triangles, %d/%d unmatched): not written" % (len(vis), st["triangles"], st2["unmatched"], st["unmatched"]))
        n_set = 0
        for tv, a in zip(vis, assign):
            if a is None: continue
            for vi, i in zip(tv, a):
                for k in range(1, want):
                    u = src.uv(k, i)
                    if u is not None: d.set_vertex_instance_uv(vi, unreal.Vector2D(float(u[0]), float(u[1])), k)
                n_set += 1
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
        if bad: repaired += 1
        m("uv-restore %s channels=%d lightmap_index=%d res=%d corners=%d triangles=%d unmatched=%d duplicates=%d%s" % (
            name, sms.get_num_uv_channels(sm, 0), lci, res, n_set, st["triangles"], st2["unmatched"], st2["duplicates"],
            " repaired=%d (triangles whose channels were not the author's)" % bad if bad else ""))
    except Exception as ex:
        failed += 1
        m("uv-restore FAILED %s %r" % (os.path.basename(jf), ex))
m("MESH-UV restored=%d already_ok=%d failed=%d asset_absent=%d%s%s%s%s%s" % (done, kept, failed, absent,
    " repaired=%d" % repaired if repaired else "", " skipped_unmatched=%d" % skipped_un if skipped_un else "",
    " skipped_uv0_differs=%d" % skipped_pos if skipped_pos else "", " skipped_tree=%d" % skipped_tree if skipped_tree else "",
    " (already_ok includes %d with the lightmap channel bake prep made)" % kept_prep if kept_prep else ""))
m("done")
