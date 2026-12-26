"""Create a LOCAL-ONLY 'Master Chief' homage character: subclass of the stock
Robot character content with Spartan-green tinted material instances and the
display name. No external assets. Saved flat in /Game/RecoveredMaps so the
existing cook+pak flow ships it."""
import unreal, os
import sys as _sys, os as _os
_f = globals().get('__file__') or ''
for _p in (_os.environ.get('MAPPORT_SCRIPTS') or _os.environ.get('MAPPORT_WORK', ''), _os.path.dirname(_os.path.abspath(_f)) if _f else '', _os.path.dirname(_os.path.dirname(_os.path.abspath(_f))) if _f else ''):
    if _p and _p not in _sys.path: _sys.path.insert(0, _p)
import ue_compat as ue
SF = os.environ.get("MAPPORT_STATUS", (__import__("os").environ.get("MAPPORT_WORK") or "/path/to/work-mapport") + "/mc_status.txt")
open(SF, "w").close()
def m(s):
    with open(SF, "a") as f: f.write(str(s)+"\n"); f.flush()
    unreal.log("MC: " + str(s))

DEST = "/Game/RecoveredMaps"
BASE = "/Game/RestrictedAssets/Character/RobotCharBase"
at = unreal.AssetToolsHelpers.get_asset_tools()
mel = unreal.MaterialEditingLibrary

base_cls = ue.assets.load_blueprint_class(BASE)
m("base class: %s" % (base_cls.get_name() if base_cls else None))
cdo = unreal.get_default_object(base_cls)
mesh_comp = cdo.get_editor_property("mesh")
sk = mesh_comp.get_editor_property("skeletal_mesh")
m("skeletal mesh: %s" % (sk.get_name() if sk else None))
mats = sk.get_editor_property("materials") if sk else []
m("material slots: %d" % len(mats))

# green MIs per slot (tint via common vector params)
GREEN = unreal.LinearColor(0.05, 0.22, 0.05, 1.0)
overrides = []
for i, sm_slot in enumerate(mats):
    parent = sm_slot.get_editor_property("material_interface")
    if parent is None:
        overrides.append(None); continue
    name = "MI_MasterChief_%d" % i
    full = DEST + "/" + name
    if ue.assets.does_asset_exist(full):
        ue.assets.delete_asset(full)
    mi = at.create_asset(name, DEST, unreal.MaterialInstanceConstant,
                         unreal.MaterialInstanceConstantFactoryNew())
    mel.set_material_instance_parent(mi, parent)
    pnames = [str(x) for x in (mel.get_vector_parameter_names(parent.get_base_material()) or [])]
    m("  slot %d parent=%s vec-params=%s" % (i, parent.get_name(), pnames))
    tinted = []
    for pn in pnames:
        low = pn.lower()
        if any(k in low for k in ("color", "tint", "team", "skin", "diffuse", "paint")):
            mel.set_material_instance_vector_parameter_value(mi, pn, GREEN)
            tinted.append(pn)
    m("    tinted params: %s" % tinted)
    ue.assets.save_asset(full)
    overrides.append(mi)

# blueprint subclass
BPNAME = "BP_MasterChief"
full_bp = DEST + "/" + BPNAME
if ue.assets.does_asset_exist(full_bp):
    ue.assets.delete_asset(full_bp)
factory = unreal.BlueprintFactory()
factory.set_editor_property("parent_class", base_cls)
bp = at.create_asset(BPNAME, DEST, unreal.Blueprint, factory)
m("blueprint created: %s" % (bp is not None))
gen = unreal.load_object(None, "%s.%s_C" % (full_bp, BPNAME))
mc_cdo = unreal.get_default_object(gen)
try:
    mc_cdo.set_editor_property("display_name", unreal.Text("Master Chief"))
    m("display name set")
except Exception as ex:
    m("display name failed %r" % ex)
mc_mesh = mc_cdo.get_editor_property("mesh")
for i, mi in enumerate(overrides):
    if mi:
        try:
            mc_mesh.set_material(i, mi)
        except Exception as ex:
            m("  set_material %d failed %r" % (i, ex))
m("materials overridden on CDO mesh")
ue.assets.save_asset(full_bp)
m("saved %s" % full_bp)
m("done")
