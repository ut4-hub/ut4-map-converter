import unreal
import sys as _sys, os as _os
_f = globals().get('__file__') or ''
for _p in (_os.environ.get('MAPPORT_SCRIPTS') or _os.environ.get('MAPPORT_WORK', ''), _os.path.dirname(_os.path.abspath(_f)) if _f else '', _os.path.dirname(_os.path.dirname(_os.path.abspath(_f))) if _f else ''):
    if _p and _p not in _sys.path: _sys.path.insert(0, _p)
import ue_compat as ue
SF=(__import__("os").environ.get("MAPPORT_WORK") or "/path/to/work-mapport") + "/probe_attr.txt"; open(SF,"w").close()
def m(s):
  with open(SF,"a") as f: f.write(str(s)+"\n")
d=unreal.StaticMeshDescription()
allm=[x for x in dir(d) if not x.startswith("_")]
m("normal/uv/instance setters: "+", ".join(x for x in allm if any(k in x for k in ["normal","uv","tangent","set_vertex_instance","binormal"])))
m("CollisionTraceFlag values: "+", ".join(x for x in dir(unreal.CollisionTraceFlag) if not x.startswith("_")))
m("done")
