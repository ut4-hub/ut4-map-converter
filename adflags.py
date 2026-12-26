import unreal, os
import sys as _sys, os as _os
_f = globals().get('__file__') or ''
for _p in (_os.environ.get('MAPPORT_SCRIPTS') or _os.environ.get('MAPPORT_WORK', ''), _os.path.dirname(_os.path.abspath(_f)) if _f else '', _os.path.dirname(_os.path.dirname(_os.path.abspath(_f))) if _f else ''):
    if _p and _p not in _sys.path: _sys.path.insert(0, _p)
import ue_compat as ue
SF = os.environ.get("MAPPORT_STATUS", (__import__("os").environ.get("MAPPORT_WORK") or "/path/to/work-mapport") + "/adflags_status.txt")
def mark(s):
    with open(SF,"a") as f: f.write(str(s)+"\n"); f.flush()
    unreal.log("ADFLAGS: "+str(s))
open(SF,"w").close()
pkg = "/Game/RecoveredMaps/FR-Morbias"
ar = unreal.AssetRegistryHelpers.get_asset_registry()
ar.scan_paths_synchronous(["/Game/RecoveredMaps"], force_rescan=True)
ad = ar.get_asset_by_object_path(pkg + ".FR-Morbias")
mark("valid=%s" % (ad and ad.is_valid()))
# dump attributes that mention flag/cook
attrs = [a for a in dir(ad) if not a.startswith("__")]
mark("attrs_with_flag_or_cook=%s" % [a for a in attrs if "flag" in a.lower() or "cook" in a.lower()])
for a in ["package_flags"]:
    try:
        v = getattr(ad, a)
        mark("%s = 0x%08X FilterEditorOnly(cooked)=%s" % (a, v, bool(v & 0x80000000)))
    except Exception as e:
        mark("%s n/a: %r" % (a, e))
# Also compare: load a KNOWN cooked package if any exists, else report a known-uncooked stock map's flags
for ref in ["/Game/RestrictedAssets/Maps/WIP/FR-Morbias"]:
    try:
        rd = ar.get_asset_by_object_path(ref + "." + ref.rsplit("/",1)[-1])
        if rd and rd.is_valid():
            mark("REF %s package_flags=0x%08X cooked=%s" % (ref, rd.package_flags, bool(rd.package_flags & 0x80000000)))
    except Exception as e:
        mark("ref %s n/a: %r" % (ref, e))
mark("done")
