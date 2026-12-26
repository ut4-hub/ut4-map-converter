import unreal
import sys as _sys, os as _os
_f = globals().get('__file__') or ''
for _p in (_os.environ.get('MAPPORT_SCRIPTS') or _os.environ.get('MAPPORT_WORK', ''), _os.path.dirname(_os.path.abspath(_f)) if _f else '', _os.path.dirname(_os.path.dirname(_os.path.abspath(_f))) if _f else ''):
    if _p and _p not in _sys.path: _sys.path.insert(0, _p)
import ue_compat as ue
SF = (__import__("os").environ.get("MAPPORT_WORK") or "/path/to/work-mapport") + "/probe_nav.txt"
open(SF, "w").close()
def m(s):
    with open(SF, "a") as f:
        f.write(str(s) + "\n"); f.flush()
    unreal.log("PROBENAV: " + str(s))

def has(n): return hasattr(unreal, n)
m("=== classes ===")
for n in ["NavMeshBoundsVolume", "RecastNavMesh", "UTRecastNavMesh", "NavigationSystemV1",
          "NavigationSystemBase", "AbstractNavData", "NavigationData", "SkyLight",
          "ComponentMobility", "NavCollision", "EditorNavigationSubsystem"]:
    m("%-28s %s" % (n, has(n)))

m("=== ComponentMobility values ===")
m(", ".join(x for x in dir(unreal.ComponentMobility) if not x.startswith("_")))

m("=== NavigationSystemV1 static/build methods ===")
if has("NavigationSystemV1"):
    ms = [x for x in dir(unreal.NavigationSystemV1) if not x.startswith("_") and any(k in x.lower() for k in ["build","rebuild","nav","get","data","dirty"])]
    m(", ".join(ms))

m("=== EditorLevelLibrary build funcs ===")
ms = [x for x in dir(unreal.EditorLevelLibrary) if not x.startswith("_") and any(k in x.lower() for k in ["nav","build","path"])]
m("ELL: " + ", ".join(ms))

m("=== LevelEditorSubsystem build funcs ===")
for sub in ["LevelEditorSubsystem"]:
    if has(sub):
        try:
            s = unreal.get_editor_subsystem(getattr(unreal, sub))
            ms = [x for x in dir(s) if not x.startswith("_") and any(k in x.lower() for k in ["nav","build","path"])]
            m("%s: %s" % (sub, ", ".join(ms)))
        except Exception as e:
            m("%s err %r" % (sub, e))

m("=== system library nav funcs ===")
ms = [x for x in dir(unreal.NavigationSystemV1)] if has("NavigationSystemV1") else []
m("=== global unreal build/nav free funcs ===")
gs = [x for x in dir(unreal) if any(k in x.lower() for k in ["navmesh","recast","navigation"])]
m("unreal.* nav names: " + ", ".join(gs))
m("done")
