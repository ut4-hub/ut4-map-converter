"""auto_killz.py -- world KillZ of a converted map (convert leg 11.95).  The decision is killz_rule.py (pure Python):
the author's own KillZ (actors dump, else mapsrc/map.json) exactly; no author value = the engine default, except when a
'ghost' BSP face lies below every walkable floor (two-sided converted collision: a pawn that falls off lands alive on a face the original lets through):
then just above the highest ghost face, below every floor and liquid bottom.
Neither source readable = this step FAILS (no guess).  The old 'lowest walkable reference - margin' rule is gone: it was added
(5c1326f) so a pawn that fell through a BSP collision seam would not snag on a BSP underside far above a very low default kill
plane; it also cut off real floors and water, and replaced author values (FR-District-v5: -819.7 for the author's -1000).

env: MAPPORT_OUTPKG, MAPPORT_STATUS,
     MAPPORT_JSON          actor dump <Map>-actors.json (first source of the author's value),
     MAPPORT_KILLZ_MAPSRC  the map's mapsrc directory (map.json = second source; default <MAPPORT_DATA>/mapsrc-out/<Map>/mapsrc),
     MAPPORT_KILLZ_FLOOR_FALLBACK=1 (off by default): no author value and no separable ghost face -> lowest walkable - MAPPORT_KILLZ_MARGIN (default 120),
                           capped below every liquid bottom, instead of the engine default; logged source=floor-rule
     MAPPORT_KILLZ_DRYRUN=1 (compute and report only: KillZ is not set, the map is not saved)
"""
import unreal, os, math, json
import sys as _sys, os as _os
_f = globals().get('__file__') or ''
for _p in (_os.environ.get('MAPPORT_SCRIPTS') or _os.environ.get('MAPPORT_WORK', ''), _os.path.dirname(_os.path.abspath(_f)) if _f else '', _os.path.dirname(_os.path.dirname(_os.path.abspath(_f))) if _f else ''):
    if _p and _p not in _sys.path: _sys.path.insert(0, _p)
import ue_compat as ue
import killz_rule
SF=os.environ.get("MAPPORT_STATUS","/tmp/auto_killz.txt")
MAP=os.environ.get("MAPPORT_OUTPKG","/Game/RecoveredMaps/FR-Horus_WIP03")
DRY=os.environ.get("MAPPORT_KILLZ_DRYRUN","0")=="1"
JSON_IN=os.environ.get("MAPPORT_JSON","")
MAPNAME=MAP.rsplit("/",1)[-1]
MAPSRC=os.environ.get("MAPPORT_KILLZ_MAPSRC","") or (os.path.join(os.environ["MAPPORT_DATA"],"mapsrc-out",MAPNAME,"mapsrc") if os.environ.get("MAPPORT_DATA") else "")
open(SF,"w").close()
def m(s):
    with open(SF,"a") as f: f.write(str(s)+"\n"); f.flush()
    unreal.log("KILLZ: "+str(s))
def fail(why):
    m("KILLZ-RULE FAIL "+why); m("FATAL: "+why); raise SystemExit(1)

# the author's value: actor dump first, then map.json; both missing / unreadable = FAIL
exports=None; mj=None
if JSON_IN and os.path.exists(JSON_IN):
    try: exports=json.load(open(JSON_IN, encoding="utf-8"))
    except Exception as ex: m("WARN actor dump unreadable (%r)" % ex)
if MAPSRC and os.path.exists(os.path.join(MAPSRC,"map.json")):
    try: mj=json.load(open(os.path.join(MAPSRC,"map.json"), encoding="utf-8"))
    except Exception as ex: m("WARN map.json unreadable (%r)" % ex)
try:
    author, asrc, notes = killz_rule.author_killz(exports, mj)
except killz_rule.KillZUnreadable as ex:
    fail("%s (MAPPORT_JSON=%r, mapsrc=%r)" % (ex, JSON_IN, MAPSRC))
for n in notes: m("NOTE "+n)
m("author KillZ: %s (from %s)" % ("none: engine default" if author is None else "%.1f" % author, asrc))
# evidence: path nodes, the author's kill volumes, BSP floors + faces, liquid / pain volume bottoms (dump hulls + live volumes below)
nodes=[]; boxes=[]; floors=[]; faces=None; vols=[]
if exports is not None:
    try:
        nodes=killz_rule.path_node_floors(exports); boxes=killz_rule.kill_boxes(exports); floors=killz_rule.bsp_floors(exports)
        vols=killz_rule.dump_volumes(exports); faces=killz_rule.dump_bsp_faces(exports) or None
    except Exception as ex: m("WARN dump evidence unreadable (%r)" % ex)
    del exports
if faces is None and MAPSRC:      # no model in the dump: the level model of the bundle
    bp=os.path.join(os.path.dirname(MAPSRC),"bundle","level","bsp.json.gz")
    if os.path.exists(bp):
        try:
            import gzip
            faces=killz_rule.bsp_json_faces(json.load(gzip.open(bp,"rt",encoding="utf-8"))) or None
        except Exception as ex: m("WARN bsp.json.gz unreadable (%r)" % ex)
world=ue.load_map(MAP)
acts=ue.actors().get_all_level_actors()
WALK=("PlayerStart","Pickup","Weapon","Ammo","Health","Armor","Powerup","FlagBase","FlagSpawner","DeliveryPoint","SupplyChest","JumpPad","Rally")
zs=[a.get_actor_location().z for a in acts if any(k.lower() in a.get_class().get_name().lower() for k in WALK)]
zs=[z for z in zs if math.isfinite(z)]
actor_min=min(zs) if zs else None
ws=world.get_world_settings()
old=ws.get_editor_property("kill_z")
PV=getattr(unreal,"PhysicsVolume",None)
for a_ in acts:
    try:
        cn=a_.get_class().get_name()
        if ((PV is not None and isinstance(a_,PV)) or "Volume" in cn) and killz_rule.is_liquid_type(cn):
            o,e=a_.get_actor_bounds(False)
            if e.z>0 and math.isfinite(o.z) and math.isfinite(e.z): vols.append({"type":cn,"name":"live:"+a_.get_actor_label(),"liquid":True,"zmin":o.z-e.z,"zmax":o.z+e.z})
    except Exception as ex: m("WARN live volume %r" % ex)
liq=[v["zmin"] for v in vols if v.get("liquid") and v.get("zmin") is not None]
floor_ref,low_kind=killz_rule.walkable_min(actor_min,nodes,floors)
m("lowest walkable: start/pickup=%s path node=%s bsp floors=%d -> %s (%s); lowest liquid bottom %s" % (actor_min, nodes[0] if nodes else None, len(floors), floor_ref, low_kind, min(liq) if liq else None))
known=[z for z in [q[2] for q in floors]+[q[2] for q in nodes]+zs if floor_ref is not None and z>=floor_ref-killz_rule.BSP_REACH]   # sky shells further down are no floors
def reach(kz):
    """KILLZ-REACH on the map data (landscape, meshes, BSP, volumes, actors): hits below kz, None when it cannot tell."""
    if not MAPSRC or not os.path.isdir(os.path.join(MAPSRC,"..","bundle")): return None
    try:
        import killz_reach
        r=killz_reach.check(os.path.dirname(os.path.abspath(MAPSRC)), kz)
    except Exception as ex:
        m("WARN reach check failed (%r)" % ex); return None
    if r.get("verdict")=="FAIL" and not r.get("hits"): return None
    return ["%s@(%.0f,%.0f,%.0f)" % h[:4] for h in r.get("hits") or []]
new_killz, reason, dnotes = killz_rule.decide_final(author, faces, floor_ref, min(liq) if liq else None,
    floor_fallback=os.environ.get("MAPPORT_KILLZ_FLOOR_FALLBACK","0")=="1", margin=float(os.environ.get("MAPPORT_KILLZ_MARGIN","120")),
    known_floors=known, reach=reach)
for n in dnotes: m("NOTE "+n)
m("KillZ: %.1f -> %.1f  rule=%s" % (old,new_killz,reason))
m("KILLZ-SET %.1f rule=%s source=%s" % (new_killz, reason, "floor-rule" if reason=="floor-rule" else ("author" if author is not None else reason)))
if DRY:
    m("DRYRUN: KillZ not set, map not saved")
else:
    ws.set_editor_property("kill_z", new_killz)
    ok=ue.save_map(world, MAP)
    m("map saved ok=%s"%ok)
m(killz_rule.check(new_killz, author is not None, nodes, actor_min, boxes))
m("done")
