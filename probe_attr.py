import unreal
SF="/mnt/vms/work-mapport/probe_attr.txt"; open(SF,"w").close()
def m(s):
  with open(SF,"a") as f: f.write(str(s)+"\n")
d=unreal.StaticMeshDescription()
allm=[x for x in dir(d) if not x.startswith("_")]
m("normal/uv/instance setters: "+", ".join(x for x in allm if any(k in x for k in ["normal","uv","tangent","set_vertex_instance","binormal"])))
m("CollisionTraceFlag values: "+", ".join(x for x in dir(unreal.CollisionTraceFlag) if not x.startswith("_")))
m("done")
