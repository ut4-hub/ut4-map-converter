"""Restore StaticMeshActors the importer skipped for using engine meshes
(EditorCube-based glass sheets/window panes + basic cubes). These are the map's
glass floors and windows - without them whole floors render as open space.
Generic: spawns each with exact transform + override materials from the dump."""
import unreal, os, json, re
import sys as _sys, os as _os
_f = globals().get('__file__') or ''
for _p in (_os.environ.get('MAPPORT_SCRIPTS') or _os.environ.get('MAPPORT_WORK', ''), _os.path.dirname(_os.path.abspath(_f)) if _f else '', _os.path.dirname(_os.path.dirname(_os.path.abspath(_f))) if _f else ''):
    if _p and _p not in _sys.path: _sys.path.insert(0, _p)
import ue_compat as ue
PKG = os.environ.get("MAPPORT_OUTPKG", "/Game/RecoveredMaps/FR-Morbias")
JSON_IN = os.environ["MAPPORT_JSON"]
SF = os.environ.get("MAPPORT_STATUS", (__import__("os").environ.get("MAPPORT_WORK") or "/path/to/work-mapport") + "/restore_sheets_status.txt")
open(SF, "w").close()
def m(s):
    with open(SF, "a") as f: f.write(str(s)+"\n"); f.flush()
    unreal.log("SHEETS: " + str(s))
exports = json.load(open(JSON_IN, encoding="utf-8"))
def exp(op):
    mm = re.search(r"\.(\d+)$", op or "")
    return exports[int(mm.group(1))] if mm else None
def to_pkg(op):
    op = re.sub(r"\.\d+$", "", op or "")
    if op.startswith("UnrealTournament/Content/"):
        return "/Game/" + op[len("UnrealTournament/Content/"):]
    if op.startswith("Engine/Content/"):
        return "/Engine/" + op[len("Engine/Content/"):]
    return op
def vec(dd, dflt=(0,0,0)):
    if not isinstance(dd, dict): return unreal.Vector(*dflt)
    return unreal.Vector(float(dd.get("X",0)), float(dd.get("Y",0)), float(dd.get("Z",0)))
world = ue.load_map(PKG)
eas = ue.actors()
existing = {a.get_actor_label() for a in eas.get_all_level_actors()}
n = 0
for c in exports:
    if c.get("Type") != "StaticMeshActor":
        continue
    p = c.get("Properties") or {}
    smc = exp((p.get("StaticMeshComponent") or {}).get("ObjectPath"))
    sp = (smc or {}).get("Properties") or {}
    meshref = ((sp.get("StaticMesh") or {}).get("ObjectPath", ""))
    if not ("EditorCube" in meshref or "BasicShapes" in meshref):
        continue
    label = "RESTORED_" + c.get("Name", "")
    if label in existing:
        continue
    mesh = unreal.load_asset(to_pkg(meshref))
    if mesh is None:
        m("MESH MISSING %s" % meshref); continue
    loc = vec(sp.get("RelativeLocation"))
    rd = sp.get("RelativeRotation") or {}
    rot = unreal.Rotator(roll=float(rd.get("Roll",0)), pitch=float(rd.get("Pitch",0)), yaw=float(rd.get("Yaw",0)))
    a = eas.spawn_actor_from_class(unreal.StaticMeshActor, loc, rot)
    a.set_actor_label(label)
    if sp.get("RelativeScale3D"):
        a.set_actor_scale3d(vec(sp["RelativeScale3D"], (1,1,1)))
    comp = a.get_editor_property("static_mesh_component")
    comp.set_editor_property("static_mesh", mesh)
    oms = sp.get("OverrideMaterials")
    if isinstance(oms, list):
        for i, om in enumerate(oms):
            if isinstance(om, dict) and om.get("ObjectPath"):
                mat = unreal.load_asset(to_pkg(om["ObjectPath"]))
                if mat:
                    comp.set_material(i, mat)
    n += 1
m("restored sheet/cube actors=%d" % n)
m("save_map ok=%s" % ue.save_map(world, PKG))
m("done")
