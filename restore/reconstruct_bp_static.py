"""reconstruct_bp_static.py -- STATIC stand-ins for unhandled map-local Blueprint actors.

A community map's custom gameplay BPs (e.g. FR-ChocolateFactory's
BP_ConveyorBelt: 3 animated belt segments feeding the mid-map kill pit) live in
map-local BlueprintGeneratedClass packages the pipeline cannot instantiate (the
class can't load in 5.8).  Their VISUAL/COLLISION presence can still be
reconstructed: the class package's SCS StaticMeshComponent templates give mesh
+ relative transform, and the map dump gives each instance's root transform.
Spawn one StaticMeshActor per (instance x SCS mesh template) -- animation is
lost (approximation), geometry + walkable collision ship.

Inputs:
  MAPPORT_OUTPKG      map package
  MAPPORT_JSON        map actor dump (instance root transforms)
  MAPPORT_BPDUMP_DIR  directory of dumppkg JSONs, one per class package
                      (Maps_<Map>_<BPName>.json)
  MAPPORT_STATUS
Idempotent: wipes prior BPSTATIC_* actors.
"""
import unreal, os, json, glob, math
import sys as _sys, os as _os
_f = globals().get('__file__') or ''
for _p in (_os.environ.get('MAPPORT_SCRIPTS') or _os.environ.get('MAPPORT_WORK', ''), _os.path.dirname(_os.path.abspath(_f)) if _f else '', _os.path.dirname(_os.path.dirname(_os.path.abspath(_f))) if _f else ''):
    if _p and _p not in _sys.path: _sys.path.insert(0, _p)
import ue_compat as ue

PKG = os.environ.get("MAPPORT_OUTPKG", "/Game/RecoveredMaps/FR-ChocolateFactory")
JSON_IN = os.environ["MAPPORT_JSON"]
BPD = os.environ.get("MAPPORT_BPDUMP_DIR", "")
SF = os.environ.get("MAPPORT_STATUS", "/tmp/reconstruct_bp_static.txt")
open(SF, "w").close()
def m(s):
    with open(SF, "a") as f: f.write(str(s) + "\n"); f.flush()
    unreal.log("BPSTATIC: " + str(s))

# --- parse class packages: class name -> list of mesh templates -------------
class_tpls = {}
for fp in glob.glob(os.path.join(BPD, "*.json")) if BPD else []:
    try:
        d = json.load(open(fp))
    except Exception as ex:
        m("WARN bad dump %s (%r)" % (fp, ex)); continue
    cls_name = None
    tpls = []
    for e in d:
        if e.get("Type") == "BlueprintGeneratedClass":
            cls_name = e.get("Name")
        if e.get("Type") == "StaticMeshComponent" and e.get("Name", "").endswith("_GEN_VARIABLE"):
            P = e.get("Properties") or {}
            meshref = P.get("StaticMesh") or {}
            path = (meshref.get("ObjectPath") or "").split(".")[0]
            if not path:
                continue
            gp = "/Game/" + path.split("/Content/", 1)[1] if "/Content/" in path else path
            loc = P.get("RelativeLocation") or {}
            rot = P.get("RelativeRotation") or {}
            sc = P.get("RelativeScale3D") or {}
            tpls.append({
                "name": e.get("Name").replace("_GEN_VARIABLE", ""),
                "mesh": gp,
                "loc": (loc.get("X", 0.0) or 0.0, loc.get("Y", 0.0) or 0.0, loc.get("Z", 0.0) or 0.0),
                "rot": (rot.get("Pitch", 0.0) or 0.0, rot.get("Yaw", 0.0) or 0.0, rot.get("Roll", 0.0) or 0.0),
                "scale": (sc.get("X", 1.0) or 1.0, sc.get("Y", 1.0) or 1.0, sc.get("Z", 1.0) or 1.0),
            })
    if cls_name and tpls:
        # conservative skip: stand-ins are STATIC + BLOCKING, which is wrong for
        # pass-through gameplay props (shoot-through shields, cosmetics)
        skip_kw = [w.strip() for w in os.environ.get(
            "MAPPORT_BPSTATIC_SKIP", "shield,hat,cosmetic").split(",") if w.strip()]
        low = cls_name.lower()
        if any(k in low for k in skip_kw):
            m("skip class %s (stand-in unsafe: matches %s)" % (cls_name, skip_kw))
            continue
        class_tpls[cls_name if cls_name.endswith("_C") else cls_name + "_C"] = tpls
        m("class %s: %d mesh template(s)" % (cls_name, len(tpls)))
m("classes with templates: %s" % list(class_tpls))

# --- instance root transforms from the map dump ------------------------------
exports = json.load(open(JSON_IN, encoding="utf-8"))
by_name = {}
for e in exports:
    by_name[(e.get("Outer"), e.get("Name"))] = e
instances = []
for e in exports:
    t = e.get("Type")
    if t not in class_tpls:
        continue
    root = None
    for e2 in exports:
        if e2.get("Outer") == e.get("Name") and e2.get("Type") == "SceneComponent":
            P = e2.get("Properties") or {}
            if P.get("RelativeLocation"):
                root = P
                break
    if root is None:
        m("WARN %s: no root transform in dump" % e.get("Name"))
        continue
    L = root.get("RelativeLocation") or {}
    R = root.get("RelativeRotation") or {}
    S = root.get("RelativeScale3D") or {}
    instances.append((e.get("Name"), t,
                      (L.get("X", 0.0), L.get("Y", 0.0), L.get("Z", 0.0)),
                      (R.get("Pitch", 0.0) or 0.0, R.get("Yaw", 0.0) or 0.0, R.get("Roll", 0.0) or 0.0),
                      (S.get("X", 1.0) or 1.0, S.get("Y", 1.0) or 1.0, S.get("Z", 1.0) or 1.0)))
m("instances: %s" % [(n, t) for n, t, _, _, _ in instances])

world = ue.load_map(PKG)
eas = ue.actors()
for a in list(eas.get_all_level_actors()):
    try:
        if a.get_actor_label().startswith("BPSTATIC_"):
            eas.destroy_actor(a)
    except Exception:
        pass

spawned = 0
for (iname, icls, iloc, irot, iscale) in instances:
    base = unreal.Transform(
        unreal.Vector(*iloc),
        unreal.Rotator(roll=irot[2], pitch=irot[0], yaw=irot[1]),
        unreal.Vector(*iscale))
    for tpl in class_tpls[icls]:
        # /Game/Maps/** is REFUSED by the cooker (map-package namespace) -> a
        # stand-in referencing it ships INVISIBLE.  Duplicate the mesh into the
        # shippable MatFix dir (same convention as relocate_maplocal) and use
        # that; also repoint any /Game/Maps/** slot materials on the duplicate
        # to their MatFix relocation/rebuild if one exists.
        mesh_path = tpl["mesh"]
        if mesh_path.startswith("/Game/Maps/"):
            dst, have = ue.reloc_target(mesh_path)
            if not have:
                ue.assets.duplicate_asset(mesh_path, dst); ue.reloc_mark(dst, mesh_path)
                dup = unreal.load_asset(dst)
                if dup is not None:
                    sms = list(dup.get_editor_property("static_materials"))
                    changedm = False
                    for smat in sms:
                        mi = smat.get_editor_property("material_interface")
                        if mi is None:
                            continue
                        mp = mi.get_path_name().split(".")[0]
                        if mp.startswith("/Game/Maps/"):
                            nm2 = mp.rsplit("/", 1)[-1]
                            for cand in (ue.reloc_alt_name(mp), "/Game/RecoveredMaps/MatFix/" + nm2,
                                         "/Game/RecoveredMaps/MatFix/M_" + nm2 + "_Rebuilt",
                                         "/Game/RecoveredMaps/MatFix/" + nm2 + "_Rebuilt"):
                                if ue.asset_exists(cand):
                                    smat.set_editor_property("material_interface", unreal.load_asset(cand))
                                    changedm = True
                                    m("  repointed slot material %s -> %s" % (nm2, cand))
                                    break
                    if changedm:
                        dup.set_editor_property("static_materials", sms)
                    ue.assets.save_asset(dst, only_if_is_dirty=False)
                m("  relocated %s -> %s (shippable)" % (mesh_path, dst))
            mesh_path = dst
        mesh = unreal.load_asset(mesh_path)
        if mesh is None:
            m("WARN mesh missing %s" % mesh_path); continue
        tpl = dict(tpl, mesh=mesh_path)
        rel = unreal.Transform(
            unreal.Vector(*tpl["loc"]),
            unreal.Rotator(roll=tpl["rot"][2], pitch=tpl["rot"][0], yaw=tpl["rot"][1]),
            unreal.Vector(*tpl["scale"]))
        wt = rel.multiply(base)      # component world = relative * actor
        act = eas.spawn_actor_from_class(unreal.StaticMeshActor, wt.translation)
        if act is None:
            continue
        act.set_actor_label("BPSTATIC_%s_%s" % (iname, tpl["name"]))
        c = act.static_mesh_component
        act.set_actor_transform(wt, False, False)
        c.set_editor_property("static_mesh", mesh)
        # walkable stand-in: players ride/stand on these (conveyor belts);
        # give the map-local mesh CAS if it has no simple prims
        try:
            bs = mesh.get_editor_property("body_setup")
            if bs is not None:
                agg = bs.get_editor_property("agg_geom")
                prims = 0
                for pn in ("convex_elems", "box_elems", "sphere_elems", "sphyl_elems"):
                    try: prims += len(agg.get_editor_property(pn))
                    except Exception: pass
                if prims == 0:
                    bs.set_editor_property("collision_trace_flag",
                                           unreal.CollisionTraceFlag.CTF_USE_COMPLEX_AS_SIMPLE)
                    ue.assets.save_loaded_asset(mesh)
                    m("  CAS applied to prim-less mesh %s" % tpl["mesh"])
        except Exception as ex:
            m("  WARN CAS check failed (%r)" % ex)
        c.set_collision_profile_name("BlockAll")
        c.set_collision_enabled(unreal.CollisionEnabled.QUERY_AND_PHYSICS)
        spawned += 1
        m("spawned BPSTATIC_%s_%s mesh=%s at (%.0f,%.0f,%.0f)" % (
            iname, tpl["name"], tpl["mesh"].rsplit("/", 1)[-1],
            wt.translation.x, wt.translation.y, wt.translation.z))
if spawned:
    ue.save_map(world, PKG)
m("spawned %d stand-in mesh actor(s); map saved=%s" % (spawned, spawned > 0))
m("done")
