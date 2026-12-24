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

def fix_zero_normals(sm):
    """Converter-built meshes whose description never got normals end up with
    ZERO-LENGTH vertex normals: they rasterise, but Lightmass shades with
    N.L = 0 and bakes them black.  Detection reads the built render data (the
    description has no normal getter in script); when most of a mesh's normals
    are zero, every corner gets its triangle's face normal (engine convention:
    (b-c) x (a-c)) and the mesh is rebuilt.  Returns corners fixed (0 = fine)."""
    tot = zero = 0
    for sec in range(max(1, sm.get_num_sections(0))):
        try:
            _v, _t, normals, _u, _tg = unreal.ProceduralMeshLibrary.get_section_from_static_mesh(sm, 0, sec)
        except Exception:
            continue
        for n in normals:
            tot += 1
            if n.x * n.x + n.y * n.y + n.z * n.z < 0.25:
                zero += 1
    if tot == 0 or zero * 2 < tot:
        return 0
    d = sm.get_static_mesh_description(0)
    nt = d.get_triangle_count(); t = 0; seen = 0; fixed = 0
    while seen < nt and t < nt * 4 + 16:
        tid = unreal.TriangleID(t); t += 1
        if not d.is_triangle_valid(tid):
            continue
        seen += 1
        vis = list(d.get_triangle_vertex_instances(tid))
        a, b, c = [d.get_vertex_position(d.get_vertex_instance_vertex(vi)) for vi in vis]
        ux, uy, uz = b.x - c.x, b.y - c.y, b.z - c.z; vx, vy, vz = a.x - c.x, a.y - c.y, a.z - c.z
        nx, ny, nz = uy * vz - uz * vy, uz * vx - ux * vz, ux * vy - uy * vx
        ln = (nx * nx + ny * ny + nz * nz) ** 0.5
        if ln < 1e-9:
            continue
        for vi in vis:
            d.set_vertex_instance_normal(vi, unreal.Vector(nx / ln, ny / ln, nz / ln)); fixed += 1
    if fixed:
        sm.build_from_static_mesh_descriptions([d])
    return fixed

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
    uvs, st = lightmap_unwrap.unwrap(tris, int(res), pad)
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
