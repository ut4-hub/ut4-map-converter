import unreal
import sys as _sys, os as _os
_f = globals().get('__file__') or ''
for _p in (_os.environ.get('MAPPORT_SCRIPTS') or _os.environ.get('MAPPORT_WORK', ''), _os.path.dirname(_os.path.abspath(_f)) if _f else '', _os.path.dirname(_os.path.dirname(_os.path.abspath(_f))) if _f else ''):
    if _p and _p not in _sys.path: _sys.path.insert(0, _p)
import ue_compat as ue
SF=(__import__("os").environ.get("MAPPORT_WORK") or "/path/to/work-mapport") + "/test_kconvex3.txt"; open(SF,"w").close()
def m(s): open(SF,"a").write(str(s)+"\n")
k=unreal.KConvexElem()
txt="(VertexData=((X=0.0,Y=0.0,Z=0.0),(X=100.0,Y=0.0,Z=0.0),(X=0.0,Y=100.0,Z=0.0),(X=0.0,Y=0.0,Z=100.0)))"
try:
    ok=k.import_text(txt)
    m("import_text -> %s" % ok)
    m("export: %s" % k.export_text()[:300])
except Exception as e:
    m("FAIL %r" % e)
m("done")
