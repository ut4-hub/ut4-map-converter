# No-floor nodes of the collision QA (convert leg 15.6).  REPORT-ONLY by default (coordinator, 2026-12-25): the leg
# used to drop an invisible box collider ("HolePatch_N", engine Cube 500 x 500 x 30, hidden, BlockAll) at each of the
# first 40 no-floor nodes and so hid missing ground (FR-City: pawns stood on two patches over a void where the
# landscape was missing).  Now it only reports; the map is held by FLOORNODE-CHECK FAIL (qa_findings.py), a map that
# still carries patches by HOLEPATCH-CHECK FAIL.
#   MAPPORT_HOLEPATCH unset / 0   report: "HOLEPATCH report-only: n no-floor nodes, 0 patched", nothing loaded or saved
#   MAPPORT_HOLEPATCH=1           the old behaviour (patch per node; floor = navmesh projection, else node_Z - 90)
#   MAPPORT_HOLEPATCH=remove      destroy every HolePatch_N actor of the map, save when any was there:
#                                 "HOLEPATCH removed=k saved=True|False"  (status file <Map>_holepatch_rm.txt)
import unreal, os, re, math
import sys as _sys, os as _os
_f = globals().get('__file__') or ''
for _p in (_os.environ.get('MAPPORT_SCRIPTS') or _os.environ.get('MAPPORT_WORK', ''), _os.path.dirname(_os.path.abspath(_f)) if _f else '', _os.path.dirname(_os.path.dirname(_os.path.abspath(_f))) if _f else ''):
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
        mo=re.search(r"NODE-(?:FAIL|NOSOURCE).*?\((-?\d+),\s*(-?\d+),\s*(-?\d+)\)", line)
        if mo: nodes.append(tuple(int(g) for g in mo.groups()))
MODE=os.environ.get("MAPPORT_HOLEPATCH","0").strip().lower()
if MODE=="remove":
    world=ue.load_map(MAP); EAS=ue.actors(); k=0
    for a in list(EAS.get_all_level_actors()):
        try:
            if a.get_actor_label().startswith("HolePatch_"): EAS.destroy_actor(a); k+=1
        except Exception: pass
    ok = ue.save_map(world, MAP) if k else False
    m("HOLEPATCH removed=%d saved=%s"%(k, ok)); m("done"); raise SystemExit(0)
m("no-floor nodes to patch: %d"%len(nodes))
if not nodes: m("nothing to patch"); m("done"); raise SystemExit(0)
if MODE not in ("1","patch"):
    m("HOLEPATCH report-only: %d no-floor nodes, 0 patched (MAPPORT_HOLEPATCH=1 = old behaviour): %s"%(len(nodes), " ".join("(%d,%d,%d)"%n for n in nodes[:8])))
    m("placed 0 patches"); m("done"); raise SystemExit(0)
world=ue.load_map(MAP)
NS=unreal.NavigationSystemV1; EAS=ue.actors()
cube=unreal.load_asset("/Engine/BasicShapes/Cube")
# never patch a node on a lift's travel column: the lift IS the floor there (a
# static patch = phantom walkway/ceiling at the lift top the player's head hits)
import lift_cols as _lc
LIFT_COLS=[]
def _chain(_a):
    _c=_a.get_class(); _n=[]
    for _i in range(12):                     # class, then parents: a map's own Blueprint lift derives from Generic_Lift
        if _c is None: break
        _n.append(_c.get_name())
        try: _c=_c.get_super_class()
        except Exception: break
    return _n
def _prop(_a):
    def g(_pn):
        _v=_a.get_editor_property(_pn)
        return None if _v is None else (_v.x,_v.y,_v.z)
    return g
for _a in EAS.get_all_level_actors():
    _l=_a.get_actor_location(); _col=_lc.actor_column((_l.x,_l.y,_l.z),_chain(_a),_prop(_a))
    if _col is not None: LIFT_COLS.append(_col)
try:                                          # the author's own lift records of the dump, whatever the lift's class is called
    _dj=os.environ.get("MAPPORT_JSON","")
    if _dj and os.path.exists(_dj):
        import json as _json
        LIFT_COLS.extend(_lc.reachspec_columns(_json.load(open(_dj,encoding="utf-8"))))
except Exception as _e: m("lift columns from the dump skipped: %s"%_e)
def _in_lift(x,y,z,r=500.0): return _lc.in_column(LIFT_COLS,x,y,z,r)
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
