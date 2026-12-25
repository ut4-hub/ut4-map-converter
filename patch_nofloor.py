# Closed-loop collision gate (auto): read the collision-QA oracle's NO-FLOOR node
# coords and drop a small flat invisible box collider at each (floor = navmesh
# projection, else node_Z - 90).  Flat+small => no wall.  Engine Cube => reliable
# box collision, base-pak asset (no closure change).
import unreal, os, re, math
import sys as _sys, os as _os
_f = globals().get('__file__') or ''
for _p in (_os.environ.get('MAPPORT_WORK', ''), _os.path.dirname(_os.path.abspath(_f)) if _f else '', _os.path.dirname(_os.path.dirname(_os.path.abspath(_f))) if _f else ''):
    if _p and _p not in _sys.path: _sys.path.insert(0, _p)
import ue_compat as ue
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
world=ue.load_map(MAP)
NS=unreal.NavigationSystemV1; EAS=ue.actors()
cube=unreal.load_asset("/Engine/BasicShapes/Cube")
# never patch a node on a lift's travel column: the lift IS the floor there (a
# static patch = phantom walkway/ceiling at the lift top the player's head hits)
LIFT_COLS=[]
for _a in EAS.get_all_level_actors():
    if not re.search(r"(Generic_?Lift|UTLiftAuto|UTLift|Elevator)", _a.get_class().get_name(), re.I): continue
    _l=_a.get_actor_location(); _o=None
    for _pn in ("Lift Destination","lift_end_offset","LiftEndOffset","lift_destination"):
        try:
            _v=_a.get_editor_property(_pn)
            if _v is not None and (abs(_v.x)+abs(_v.y)+abs(_v.z))>1: _o=_v; break
        except Exception: pass
    _oz=_o.z if _o else 512.0; _ox=_o.x if _o else 0.0; _oy=_o.y if _o else 0.0
    LIFT_COLS.append((_l.x,_l.y,_l.x+_ox,_l.y+_oy,min(_l.z,_l.z+_oz)-60,max(_l.z,_l.z+_oz)+120))
def _in_lift(x,y,z,r=500.0):
    for (x0,y0,x1,y1,zb,zt) in LIFT_COLS:
        if zb<=z<=zt and ((abs(x-x0)<=r and abs(y-y0)<=r) or (abs(x-x1)<=r and abs(y-y1)<=r)): return True
    return False
for a in EAS.get_all_level_actors():
    try:
        if a.get_actor_label().startswith("HolePatch_"): EAS.destroy_actor(a)
    except Exception: pass
placed=0
for i,(hx,hy,nz) in enumerate(nodes):
    if _in_lift(hx,hy,nz):
        m("skip patch (%d,%d,%d) - lift travel column (lift is the floor)"%(hx,hy,nz)); continue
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
m("map saved ok=%s"%ue.save_map(world, MAP))
m("done")
