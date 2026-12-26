"""Wire the real robot skeletal mesh + Spartan-green MIs into BP_MasterChief
(RobotCharBase CDO carries no mesh; the concrete mesh lives at Character/Robot/Mesh)."""
import unreal, os
import sys as _sys, os as _os
_f = globals().get('__file__') or ''
for _p in (_os.environ.get('MAPPORT_SCRIPTS') or _os.environ.get('MAPPORT_WORK', ''), _os.path.dirname(_os.path.abspath(_f)) if _f else '', _os.path.dirname(_os.path.dirname(_os.path.abspath(_f))) if _f else ''):
    if _p and _p not in _sys.path: _sys.path.insert(0, _p)
import ue_compat as ue
SF = os.environ.get("MAPPORT_STATUS", (__import__("os").environ.get("MAPPORT_WORK") or "/path/to/work-mapport") + "/mc2_status.txt")
open(SF, "w").close()
def m(s):
    with open(SF, "a") as f: f.write(str(s)+"\n"); f.flush()
    unreal.log("MC2: " + str(s))
DEST = "/Game/RecoveredMaps"
at = unreal.AssetToolsHelpers.get_asset_tools()
mel = unreal.MaterialEditingLibrary
sk = unreal.load_asset("/Game/RestrictedAssets/Character/Robot/Mesh/robot_3p")
m("robot_3p loaded=%s" % (sk is not None))
mats = sk.get_editor_property("materials")
m("slots=%d" % len(mats))
GREEN = unreal.LinearColor(0.04, 0.20, 0.05, 1.0)
overrides = []
for i, slot in enumerate(mats):
    parent = slot.get_editor_property("material_interface")
    if parent is None:
        overrides.append(None); continue
    name = "MI_MasterChief_%d" % i
    full = DEST + "/" + name
    if ue.assets.does_asset_exist(full):
        ue.assets.delete_asset(full)
    mi = at.create_asset(name, DEST, unreal.MaterialInstanceConstant,
                         unreal.MaterialInstanceConstantFactoryNew())
    mel.set_material_instance_parent(mi, parent)
    base = parent.get_base_material()
    pnames = [str(x) for x in (mel.get_vector_parameter_names(base) or [])]
    tinted = []
    for pn in pnames:
        if any(k in pn.lower() for k in ("color", "tint", "team", "skin", "paint", "diffuse")):
            mel.set_material_instance_vector_parameter_value(mi, pn, GREEN)
            tinted.append(pn)
    m("  slot %d parent=%s tinted=%s (of %s)" % (i, parent.get_name(), tinted, pnames))
    ue.assets.save_asset(full)
    overrides.append(mi)
gen = unreal.load_object(None, DEST + "/BP_MasterChief.BP_MasterChief_C")
cdo = unreal.get_default_object(gen)
mesh = cdo.get_editor_property("mesh")
mesh.set_editor_property("skeletal_mesh", sk)
for i, mi in enumerate(overrides):
    if mi:
        mesh.set_material(i, mi)
try:
    cdo.set_editor_property("display_name", unreal.Text("Master Chief"))
except Exception as ex:
    m("displayname %r" % ex)
ue.assets.save_asset(DEST + "/BP_MasterChief")
m("BP_MasterChief updated with robot mesh + green MIs")
m("done")
