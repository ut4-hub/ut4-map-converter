import unreal
import sys as _sys, os as _os
_f = globals().get('__file__') or ''
for _p in (_os.environ.get('MAPPORT_SCRIPTS') or _os.environ.get('MAPPORT_WORK', ''), _os.path.dirname(_os.path.abspath(_f)) if _f else '', _os.path.dirname(_os.path.dirname(_os.path.abspath(_f))) if _f else ''):
    if _p and _p not in _sys.path: _sys.path.insert(0, _p)
import ue_compat as ue
SF=(__import__("os").environ.get("MAPPORT_WORK") or "/path/to/work-mapport") + "/probe_sig.txt"; open(SF,"w").close()
def m(s):
  with open(SF,"a") as f: f.write(str(s)+"\n")
d=unreal.StaticMeshDescription()
for name in ["create_polygon","create_triangle","create_polygon_group","create_vertex_instance","set_vertex_instance_uv"]:
    fn=getattr(d,name,None)
    m("=== %s ==="%name)
    m((fn.__doc__ or "<no doc>").strip())
m("done")
