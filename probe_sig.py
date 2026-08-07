import unreal
SF="/mnt/vms/work-mapport/probe_sig.txt"; open(SF,"w").close()
def m(s):
  with open(SF,"a") as f: f.write(str(s)+"\n")
d=unreal.StaticMeshDescription()
for name in ["create_polygon","create_triangle","create_polygon_group","create_vertex_instance","set_vertex_instance_uv"]:
    fn=getattr(d,name,None)
    m("=== %s ==="%name)
    m((fn.__doc__ or "<no doc>").strip())
m("done")
