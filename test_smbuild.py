import unreal
import sys as _sys, os as _os
_f = globals().get('__file__') or ''
for _p in (_os.environ.get('MAPPORT_SCRIPTS') or _os.environ.get('MAPPORT_WORK', ''), _os.path.dirname(_os.path.abspath(_f)) if _f else '', _os.path.dirname(_os.path.dirname(_os.path.abspath(_f))) if _f else ''):
    if _p and _p not in _sys.path: _sys.path.insert(0, _p)
import ue_compat as ue
SF=(__import__("os").environ.get("MAPPORT_WORK") or "/path/to/work-mapport") + "/test_smbuild.txt"
open(SF,"w").close()
def m(s):
    with open(SF,"a") as f: f.write(str(s)+"\n"); f.flush()
    unreal.log("SMTEST: "+str(s))
try:
    at=unreal.AssetToolsHelpers.get_asset_tools()
    pkg="/Game/RecoveredMaps"
    # create empty static mesh asset (None factory)
    sm=at.create_asset("SM_TestFloor", pkg, unreal.StaticMesh, None)
    m("create_asset -> %r"%sm)
    desc=sm.create_static_mesh_description()
    m("desc=%r methods create_vertex sig test"%desc)
    # quad 400x400 at z=0
    pts=[(-200,-200,0),(200,-200,0),(200,200,0),(-200,200,0)]
    vids=[]
    for (x,y,z) in pts:
        vid=desc.create_vertex()
        desc.set_vertex_position(vid, unreal.Vector(x,y,z))
        vids.append(vid)
    grp=desc.create_polygon_group()
    m("polygon group=%r"%grp)
    def mkvi(vid):
        vi=desc.create_vertex_instance(vid)
        desc.set_vertex_instance_normal(vi, unreal.Vector(0,0,1))
        return vi
    tri1=[mkvi(vids[0]),mkvi(vids[1]),mkvi(vids[2])]
    tri2=[mkvi(vids[0]),mkvi(vids[2]),mkvi(vids[3])]
    p1=desc.create_polygon(grp, tri1)
    p2=desc.create_polygon(grp, tri2)
    m("polys %r %r"%(p1,p2))
    sm.build_from_static_mesh_descriptions([desc])
    m("built. bounds=%s"%sm.get_bounds())
    # collision: complex as simple
    bs=sm.get_editor_property("body_setup")
    m("body_setup=%r"%bs)
    try:
        sm.set_editor_property("body_setup", bs)
    except Exception as e: m("bs set skip %r"%e)
    # set collision complex as simple via body_setup
    try:
        bs2=sm.get_editor_property("body_setup")
        bs2.set_editor_property("collision_trace_flag", unreal.CollisionTraceFlag.CTF_USE_COMPLEX_AS_SIMPLE)
        m("set CTF_USE_COMPLEX_AS_SIMPLE ok")
    except Exception as e: m("ctf err %r"%e)
    ue.assets.save_asset(pkg+"/SM_TestFloor")
    m("saved asset exists=%s"%ue.assets.does_asset_exist(pkg+"/SM_TestFloor"))
except Exception as e:
    import traceback
    m("EXC %r"%e); m(traceback.format_exc())
m("done")
