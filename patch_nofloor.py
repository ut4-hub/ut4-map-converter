# Closed-loop collision gate (auto): read the collision-QA oracle's NO-FLOOR node
# coords and drop a small flat invisible box collider at each (floor = navmesh
# projection, else node_Z - 90).  Flat+small => no wall.  Engine Cube => reliable
# box collision, base-pak asset (no closure change).
import unreal, os, re, math
SF=os.environ.get("MAPPORT_STATUS","/tmp/patch_nofloor.txt")
MAP=os.environ.get("MAPPORT_OUTPKG","/Game/RecoveredMaps/FR-ChocolateFactory")
CQA=os.environ.get("MAPPORT_CQA_STATUS","")
open(SF,"w").close()
def m(s):
    with open(SF,"a") as f: f.write(str(s)+"\n"); f.flush()
    unreal.log("PATCHNF: "+str(s))
nodes=[]
if CQA and os.path.exists(CQA):
    for line in open(CQA, errors="ignore"):
        mo=re.search(r"NODE-FAIL.*?\((-?\d+),\s*(-?\d+),\s*(-?\d+)\)", line)
        if mo: nodes.append(tuple(int(g) for g in mo.groups()))
m("no-floor nodes to patch: %d"%len(nodes))
if not nodes: m("nothing to patch"); m("done"); raise SystemExit(0)
world=unreal.EditorLoadingAndSavingUtils.load_map(MAP)
NS=unreal.NavigationSystemV1; EAS=unreal.get_editor_subsystem(unreal.EditorActorSubsystem)
cube=unreal.load_asset("/Engine/BasicShapes/Cube")
for a in EAS.get_all_level_actors():
    try:
        if a.get_actor_label().startswith("HolePatch_"): EAS.destroy_actor(a)
    except Exception: pass
placed=0
for i,(hx,hy,nz) in enumerate(nodes):
    fz=nz-90.0
    try:
        r=NS.project_point_to_navigation(world, unreal.Vector(hx,hy,float(nz)), None, None, unreal.Vector(250,250,600))
        if r is not None and math.isfinite(r.z) and abs(r.z-nz)<400: fz=r.z
    except Exception: pass
    a=EAS.spawn_actor_from_class(unreal.StaticMeshActor, unreal.Vector(hx,hy,fz-15))
    a.set_actor_label("HolePatch_%d"%i); a.set_actor_scale3d(unreal.Vector(5.0,5.0,0.3))
    c=a.static_mesh_component; c.set_static_mesh(cube)
    c.set_editor_property("hidden_in_game", True)
    c.set_collision_enabled(unreal.CollisionEnabled.QUERY_AND_PHYSICS)
    c.set_collision_profile_name("BlockAll")
    m("patched (%d,%d) floorZ=%.0f"%(hx,hy,fz)); placed+=1
m("placed %d patches"%placed)
m("map saved ok=%s"%unreal.EditorLoadingAndSavingUtils.save_map(world, MAP))
m("done")
