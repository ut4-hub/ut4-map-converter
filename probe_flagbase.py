import unreal
import sys as _sys, os as _os
_f = globals().get('__file__') or ''
for _p in (_os.environ.get('MAPPORT_SCRIPTS') or _os.environ.get('MAPPORT_WORK', ''), _os.path.dirname(_os.path.abspath(_f)) if _f else '', _os.path.dirname(_os.path.dirname(_os.path.abspath(_f))) if _f else ''):
    if _p and _p not in _sys.path: _sys.path.insert(0, _p)
import ue_compat as ue
SF = (__import__("os").environ.get("MAPPORT_WORK") or "/path/to/work-mapport") + "/probe_fb_status.txt"
open(SF, "w").close()
def m(s):
    with open(SF, "a") as f: f.write(str(s)+"\n"); f.flush()
for path in ("/Game/RestrictedAssets/Proto/UT3_Pickups/Flag/UTRedFlagBase",
             "/Game/RestrictedAssets/Proto/UT3_Pickups/Flag/UTBlueFlagBase"):
    cls = ue.assets.load_blueprint_class(path)
    if cls is None:
        m("%s: NOT FOUND at this path" % path)
        continue
    chain = []
    c = cls
    while c:
        chain.append(c.get_name())
        c = c.get_super_class() if hasattr(c, "get_super_class") else None
        if len(chain) > 8: break
    m("%s -> %s" % (path, chain))
# find actual paths by name via asset registry
ar = unreal.AssetRegistryHelpers.get_asset_registry()
for name in ("UTRedFlagBase", "UTBlueFlagBase"):
    found = []
    assets = ar.get_assets_by_package_name("/Game") or []
    m("(direct lookup skipped)")
    break
world = ue.load_map("/Game/RecoveredMaps/FR-Morbias")
for a in ue.actors().get_all_level_actors():
    n = a.get_class().get_name()
    if "FlagBase" in n or "FlagSpawner" in n or "Delivery" in n:
        chain = []
        c = a.get_class()
        while c and len(chain) < 8:
            chain.append(c.get_name())
            c = c.get_super_class() if hasattr(c, "get_super_class") else None
        m("in-map %s (%s): chain=%s team=%r" % (a.get_actor_label(), n, chain,
          (lambda: a.get_editor_property("team_num"))() if True else None))
m("done")
