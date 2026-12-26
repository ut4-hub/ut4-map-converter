import unreal, os
import sys as _sys, os as _os
_f = globals().get('__file__') or ''
for _p in (_os.environ.get('MAPPORT_SCRIPTS') or _os.environ.get('MAPPORT_WORK', ''), _os.path.dirname(_os.path.abspath(_f)) if _f else '', _os.path.dirname(_os.path.dirname(_os.path.abspath(_f))) if _f else ''):
    if _p and _p not in _sys.path: _sys.path.insert(0, _p)
import ue_compat as ue
SF = os.environ.get("MAPPORT_STATUS", (__import__("os").environ.get("MAPPORT_WORK") or "/path/to/work-mapport") + "/probe_mats_status.txt")
open(SF, "w").close()
def m(s):
    with open(SF, "a") as f: f.write(str(s)+"\n"); f.flush()
paths = [
 "/Game/RestrictedAssets/Environments/Liandri/Materials/RK/M_Grey_Floor2",
 "/Game/RestrictedAssets/Environments/ShellResources/Materials/Tech/M_Shell_Sci_Floor_C",
 "/Game/RestrictedAssets/Environments/ShellResources/Materials/Tech/M_Shell_Sci_Wall_G",
 "/Engine/EngineMaterials/WorldGridMaterial",
 "/Game/RestrictedAssets/Environments/ShellResources/Materials/Tech/M_Shell_Sci_Wall_E",
 "/Game/RestrictedAssets/Environments/ShellResources/Materials/Tech/M_Shell_Sci_Wall_F",
 "/Game/RestrictedAssets/Environments/Liandri/Materials/RK/M_Liandri_Floor1",
 "/Game/RestrictedAssets/Environments/ShellResources/Materials/Misc/M_Shell_Emissive_A",
 "/Game/RestrictedAssets/Environments/ShellResources/Materials/Tech/M_Shell_Sci_Wall_B",
]
for p in paths:
    a = unreal.load_asset(p)
    if a is None:
        m("%s: LOAD FAILED" % p); continue
    cls = a.get_class().get_name()
    info = [cls]
    base = a
    try:
        while isinstance(base, unreal.MaterialInstance):
            base = base.get_editor_property("parent")
        info.append("base=" + (base.get_name() if base else "None"))
        bm = base.get_editor_property("blend_mode")
        info.append("blend=%s" % bm)
        info.append("two_sided=%s" % base.get_editor_property("two_sided"))
    except Exception as ex:
        info.append("probe-err %r" % ex)
    # instance-level overrides
    try:
        bpo = a.get_editor_property("base_property_overrides")
        if bpo.get_editor_property("override_blend_mode"):
            info.append("INSTANCE-blend=%s" % bpo.get_editor_property("blend_mode"))
    except Exception:
        pass
    m("%s: %s" % (p.rsplit("/",1)[1], "  ".join(str(x) for x in info)))
m("done")
