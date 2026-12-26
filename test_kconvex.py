import unreal
import sys as _sys, os as _os
_f = globals().get('__file__') or ''
for _p in (_os.environ.get('MAPPORT_SCRIPTS') or _os.environ.get('MAPPORT_WORK', ''), _os.path.dirname(_os.path.abspath(_f)) if _f else '', _os.path.dirname(_os.path.dirname(_os.path.abspath(_f))) if _f else ''):
    if _p and _p not in _sys.path: _sys.path.insert(0, _p)
import ue_compat as ue
SF=(__import__("os").environ.get("MAPPORT_WORK") or "/path/to/work-mapport") + "/test_kconvex.txt"; open(SF,"w").close()
def m(s): open(SF,"a").write(str(s)+"\n")
try:
    k=unreal.KConvexElem()
    m("KConvexElem ok: %s" % k)
    try:
        k.set_editor_property("vertex_data",[unreal.Vector(0,0,0),unreal.Vector(100,0,0),unreal.Vector(0,100,0),unreal.Vector(0,0,100)])
        m("vertex_data set ok: %s" % len(k.get_editor_property("vertex_data")))
    except Exception as e:
        m("vertex_data FAIL %r" % e)
    agg=unreal.KAggregateGeom()
    try:
        agg.set_editor_property("convex_elems",[k])
        m("agg convex_elems ok: %d" % len(agg.get_editor_property("convex_elems")))
    except Exception as e:
        m("agg FAIL %r" % e)
except Exception as e:
    m("KConvexElem FAIL %r" % e)
m("done")
