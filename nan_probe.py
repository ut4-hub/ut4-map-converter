import unreal, os, math
SF="/mnt/vms/work-mapport/nanprobe.txt"; open(SF,"w").close()
def m(s): open(SF,"a").write(str(s)+"\n"); unreal.log("NANPROBE: "+str(s))
for p in ["/Game/RecoveredMaps/SM_FR_Horus_WIP03_BSP_5","/Game/RecoveredMaps/SM_FR_Horus_WIP03_BSP_8","/Game/CustomContent/HORUS/Meshes/HorusBuilding01"]:
    sm=unreal.load_asset(p)
    if not sm: m("%s: NOT LOADED"%p); continue
    try:
        b=sm.get_bounds(); e=b.box_extent; o=b.origin
        fin=all(math.isfinite(x) for x in (e.x,e.y,e.z,o.x,o.y,o.z))
        nt=sm.get_num_triangles(0) if hasattr(sm,"get_num_triangles") else "?"
        nv=sm.get_num_vertices(0) if hasattr(sm,"get_num_vertices") else "?"
        m("%s: verts=%s tris=%s bounds_finite=%s ext=(%s,%s,%s)"%(p.split("/")[-1],nv,nt,fin,e.x,e.y,e.z))
    except Exception as ex:
        m("%s: probe err %r"%(p,ex))
m("done")
