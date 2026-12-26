import unreal, os, json
import sys as _sys, os as _os
_f = globals().get('__file__') or ''
for _p in (_os.environ.get('MAPPORT_SCRIPTS') or _os.environ.get('MAPPORT_WORK', ''), _os.path.dirname(_os.path.abspath(_f)) if _f else '', _os.path.dirname(_os.path.dirname(_os.path.abspath(_f))) if _f else ''):
    if _p and _p not in _sys.path: _sys.path.insert(0, _p)
import ue_compat as ue
SF = os.environ.get("MAPPORT_STATUS", (__import__("os").environ.get("MAPPORT_WORK") or "/path/to/work-mapport") + "/probe_tree_mats.txt")
open(SF,"w").close()
def m(s):
    with open(SF,"a") as f: f.write(str(s)+"\n"); f.flush()
PKGS=[
"/Game/RestrictedAssets/Environments/ShellResources/Materials/Ancient/M_Shell_Anc_DesertWall_A",
"/Game/RestrictedAssets/Environments/ShellResources/Materials/Ancient/M_Shell_Anc_Floor_A",
"/Game/RestrictedAssets/Environments/ShellResources/Materials/Ancient/M_Shell_Anc_Base_D",
"/Game/RestrictedAssets/Environments/ShellResources/Materials/Loh/TempleWall_BrownLoh",
"/Game/RestrictedAssets/Environments/ShellResources/Materials/Natural/M_Shell_Rock_ZBlend_B_BSP",
"/Game/RestrictedAssets/Environments/Temple/Materials/M_Temple_Alien_Stone_Wall_01",
]
for p in PKGS:
    a=unreal.load_asset(p)
    m("== "+p+" class="+(type(a).__name__ if a else "NONE"))
    if a is None: continue
    if isinstance(a, unreal.MaterialInstanceConstant):
        par=a.get_editor_property("parent")
        m("  Parent: %s" % (par.get_path_name() if par else None))
        for vp in a.get_editor_property("vector_parameter_values"):
            info=vp.get_editor_property("parameter_info")
            v=vp.get_editor_property("parameter_value")
            m("  Vec %s = %.4f %.4f %.4f" % (info.get_editor_property("name"), v.r, v.g, v.b))
        for sp in a.get_editor_property("scalar_parameter_values"):
            info=sp.get_editor_property("parameter_info")
            m("  Sca %s = %.4f" % (info.get_editor_property("name"), sp.get_editor_property("parameter_value")))
        for tp in a.get_editor_property("texture_parameter_values"):
            info=tp.get_editor_property("parameter_info")
            t=tp.get_editor_property("parameter_value")
            m("  Tex %s = %s" % (info.get_editor_property("name"), t.get_path_name() if t else None))
m("done")
