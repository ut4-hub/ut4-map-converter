"""Ground-truth ORACLE dumper (runs inside the UE5.8 editor).

Dumps one map - a REAL uncooked source map or a reconstructed one - into a
normalised JSON census in the SAME object domain (UE5.8 editor objects), so
oracle_diff.py can score "how close is the reconstruction to real source":
every actor (class, transform, non-default reflected properties) and every
component (class, relative transform, non-default reflected properties).

Env:
  MAPPORT_ORACLE_MAP   package path, e.g. /Game/RestrictedAssets/Maps/WIP/FR-Blackstone
  MAPPORT_ORACLE_OUT   output json path
  MAPPORT_STATUS       status file
Generic: no per-map or per-class knowledge; properties are enumerated from the
python reflection surface and compared against the class default object.
"""
import unreal, os, json, math
import sys as _sys, os as _os
_f = globals().get('__file__') or ''
for _p in (_os.environ.get('MAPPORT_WORK', ''), _os.path.dirname(_os.path.abspath(_f)) if _f else '', _os.path.dirname(_os.path.dirname(_os.path.abspath(_f))) if _f else ''):
    if _p and _p not in _sys.path: _sys.path.insert(0, _p)
import ue_compat as ue

MAP = os.environ["MAPPORT_ORACLE_MAP"]
OUT = os.environ["MAPPORT_ORACLE_OUT"]
SF = os.environ.get("MAPPORT_STATUS", OUT + ".status")
open(SF, "w").close()
def mark(s):
    with open(SF, "a") as f: f.write(str(s) + "\n")
    unreal.log("ORACLE: " + str(s))

SKIP_PROPS = {
    # transform / attachment handled explicitly; identity noise
    "relative_location", "relative_rotation", "relative_scale3d", "root_component",
    "attach_parent", "attach_children", "attach_socket_name", "owner", "instigator",
    "actor_guid", "content_bundle_guid", "actor_instance_guid", "children", "layers",
    "asset_user_data", "asset_user_data_editor_only", "actor_label", "folder_path",
    "blueprint_created_components", "instance_components", "on_component_begin_overlap",
    "creation_method", "ucs_modified_properties", "ucs_serialization_index",
    "primary_actor_tick", "primary_component_tick", "external_package", "pivot_offset",
    "sprite_scale", "editor_sprite", "data_layer_assets", "hlod_layer", "runtime_grid",
    "input_component", "net_driver_name", "physics_volume",
}

_propcache = {}
def prop_names(obj):
    cls = type(obj)
    r = _propcache.get(cls)
    if r is None:
        r = []
        for n in dir(cls):
            if n.startswith("_") or n in SKIP_PROPS: continue
            try:
                d = getattr(cls, n)
            except Exception:
                continue
            if type(d).__name__ == "getset_descriptor":
                r.append(n)
        _propcache[cls] = r
    return r

def num(x):
    try:
        x = float(x)
    except Exception:
        return None
    if math.isnan(x) or math.isinf(x): return str(x)
    return round(x, 4)

def ser(v, depth=0):
    if v is None or isinstance(v, (bool, int, str)): return v
    if isinstance(v, float): return num(v)
    if isinstance(v, unreal.Name) or isinstance(v, unreal.Text): return str(v)
    if isinstance(v, unreal.EnumBase): return type(v).__name__ + "." + str(v.name)
    if isinstance(v, (unreal.Vector, unreal.Vector2D, unreal.Vector4, unreal.Rotator, unreal.LinearColor)):
        return {"_n": [num(c) for c in v.to_tuple()]}
    if isinstance(v, unreal.Color):
        return {"_n": [v.r, v.g, v.b, v.a]}
    if isinstance(v, unreal.Object):
        try:
            p = v.get_path_name()
        except Exception:
            return "<obj?>"
        if ":PersistentLevel." in p:
            # in-level reference: actor/component names renumber between maps;
            # keep the class + the leaf-less shape of the reference only.
            return "@level:" + v.get_class().get_name()
        return p
    if isinstance(v, unreal.StructBase):
        try:
            return {"_s": v.export_text()}
        except Exception:
            return {"_s": "<struct?>"}
    if depth < 3:
        try:
            if hasattr(v, "items"):
                return {"_m": sorted([[json.dumps(ser(k, depth+1), sort_keys=True), ser(x, depth+1)] for k, x in v.items()], key=lambda p: p[0])}
            return [ser(x, depth+1) for x in v]
        except TypeError:
            pass
    return "<%s>" % type(v).__name__

def getp(obj, n):
    try:
        return True, obj.get_editor_property(n)
    except Exception:
        try:
            return True, getattr(obj, n)
        except Exception:
            return False, None

_cdo = {}
def cdo_of(obj):
    c = obj.get_class()
    k = c.get_path_name()
    if k not in _cdo:
        try:
            _cdo[k] = unreal.get_default_object(c)
        except Exception:
            _cdo[k] = None
    return _cdo[k]

def delta_props(obj):
    out = {}
    d = cdo_of(obj)
    for n in prop_names(obj):
        ok, v = getp(obj, n)
        if not ok: continue
        try:
            sv = ser(v)
        except Exception:
            continue
        if d is not None:
            okd, dv = getp(d, n)
            if okd:
                try:
                    if ser(dv) == sv: continue
                except Exception:
                    pass
        out[n] = sv
    return out

def xf(t):
    q = t.rotation.rotator()
    return {"loc": [num(t.translation.x), num(t.translation.y), num(t.translation.z)],
            "rot": [num(q.pitch), num(q.yaw), num(q.roll)],
            "scale": [num(t.scale3d.x), num(t.scale3d.y), num(t.scale3d.z)]}

mark("loading " + MAP)
world = ue.load_map(MAP)
if not world:
    mark("FATAL: load failed"); raise SystemExit(1)
eas = ue.actors()
actors = list(eas.get_all_level_actors())
mark("actors=%d" % len(actors))
res = {"map": MAP, "actors": []}
for i, a in enumerate(actors):
    try:
        cls = a.get_class()
        e = {"name": a.get_name(), "label": a.get_actor_label(),
             "cls": cls.get_name(), "cls_path": cls.get_path_name(),
             "folder": str(a.get_folder_path()),
             "xf": xf(a.get_actor_transform()),
             "props": delta_props(a), "comps": []}
        par = a.get_attach_parent_actor()
        if par: e["attached_to"] = par.get_class().get_name()
        try:
            o, ext = a.get_actor_bounds(False)
            e["bounds"] = {"o": [num(o.x), num(o.y), num(o.z)], "e": [num(ext.x), num(ext.y), num(ext.z)]}
        except Exception:
            pass
        root = a.root_component
        for c in a.get_components_by_class(unreal.ActorComponent):
            ce = {"name": c.get_name(), "cls": c.get_class().get_name(), "props": delta_props(c)}
            if isinstance(c, unreal.SceneComponent):
                ce["root"] = (c == root)
                ce["rel"] = xf(c.get_relative_transform())
                ce["world"] = xf(c.get_world_transform())
                p = c.get_attach_parent()
                ce["parent"] = p.get_name() if p else None
            if isinstance(c, unreal.MeshComponent):
                try:
                    ce["materials"] = [m.get_path_name() if m else None for m in c.get_materials()]
                except Exception:
                    pass
            if isinstance(c, unreal.InstancedStaticMeshComponent):
                try:
                    ce["instances"] = c.get_instance_count()
                except Exception:
                    pass
            e["comps"].append(ce)
        res["actors"].append(e)
    except Exception as ex:
        mark("actor %d err %r" % (i, ex))
    if i % 500 == 0: mark("  %d/%d" % (i, len(actors)))
try:
    ws = world.get_world_settings()
    res["world_settings"] = {"cls": ws.get_class().get_name(), "props": delta_props(ws)}
except Exception as ex:
    mark("ws err %r" % ex)
with open(OUT, "w") as f:
    json.dump(res, f)
mark("wrote %s actors=%d" % (OUT, len(res["actors"])))
mark("done")
