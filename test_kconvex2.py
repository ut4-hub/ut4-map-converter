import unreal
import sys as _sys, os as _os
_f = globals().get('__file__') or ''
for _p in (_os.environ.get('MAPPORT_SCRIPTS') or _os.environ.get('MAPPORT_WORK', ''), _os.path.dirname(_os.path.abspath(_f)) if _f else '', _os.path.dirname(_os.path.dirname(_os.path.abspath(_f))) if _f else ''):
    if _p and _p not in _sys.path: _sys.path.insert(0, _p)
import ue_compat as ue
SF=(__import__("os").environ.get("MAPPORT_WORK") or "/path/to/work-mapport") + "/test_kconvex2.txt"; open(SF,"w").close()
def m(s): open(SF,"a").write(str(s)+"\n")
k=unreal.KConvexElem()
m([a for a in dir(k) if not a.startswith("_")])
try:
    import unreal
    m(str(unreal.KConvexElem.static_struct()))
except Exception as e: m("ss %r"%e)
m("done")
