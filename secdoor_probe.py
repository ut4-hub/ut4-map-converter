import unreal
SF="/mnt/vms/work-mapport/secdoor_probe.txt"; open(SF,"w").close()
def m(s): open(SF,"a").write(str(s)+"\n")
for p in ("/Game/RestrictedAssets/Proto/Overlord/SM_SecurityDoor","/Game/RecoveredMaps/CollFix/SM_SecurityDoor"):
    sm=unreal.load_asset(p)
    if not sm: m("%s MISSING"%p); continue
    bs=sm.get_editor_property("body_setup")
    prims=0; flag="none"
    if bs:
        flag=str(bs.get_editor_property("collision_trace_flag"))
        agg=bs.get_editor_property("agg_geom")
        for k in ("convex_elems","box_elems","sphere_elems","sphyl_elems"):
            try: prims+=len(agg.get_editor_property(k))
            except Exception: pass
    m("%s prims=%d flag=%s verts=%s"%(p,prims,flag,sm.get_num_vertices(0)))
m("done")
