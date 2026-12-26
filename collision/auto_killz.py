"""auto_killz.py -- world KillZ of a converted map (convert leg 11.95).  The decision is killz_rule.decide_final (pure Python):
  1. the author's own KillZ (actors dump, else mapsrc/map.json): exactly that (source=author);
  2. no author value: TODAY'S value is kept (source=kept) when no known walkable floor, path node, start, pickup or water lies at or below it and KILLZ-REACH
     finds nothing below it.  Today's value = the KillZ stored in the level when this step starts (MAPPORT_KILLZ_STORED=1: a repair / rebuild of an existing
     level, read before anything overwrites it); a first build has none: the old rule's value (lowest walkable reference - margin, below every liquid /
     pain volume bottom - margin) is taken instead and tested the same way;
  3. otherwise the engine default (source=engine-default), never a recomputed other number.  A second run gives the same result.
Neither source of the author's value readable = this step FAILS (no guess).  The line "KILLZ-SET <value> source=... reason=..." says which and why.

env: MAPPORT_OUTPKG, MAPPORT_STATUS,
     MAPPORT_JSON          actor dump <Map>-actors.json (first source of the author's value),
     MAPPORT_KILLZ_MAPSRC  the map's mapsrc directory (map.json = second source; default <MAPPORT_DATA>/mapsrc-out/<Map>/mapsrc),
     MAPPORT_KILLZ_STORED=1 (repair / rebuild of a level that already went through this step: the KillZ in the level is today's value; set by reconvert_map.sh)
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
m("author KillZ: %s (from %s)" % ("none: the rule decides" if author is None else "%.1f" % author, asrc))
# evidence: path nodes, the author's kill volumes, BSP floors, liquid / pain volume bottoms (dump hulls + live volumes below)
nodes=[]; boxes=[]; floors=[]; vols=[]
if exports is not None:
    try:
        nodes=killz_rule.path_node_floors(exports); boxes=killz_rule.kill_boxes(exports); floors=killz_rule.bsp_floors(exports)
        vols=killz_rule.dump_volumes(exports)
    except Exception as ex: m("WARN dump evidence unreadable (%r)" % ex)
    del exports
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
known=killz_rule.known_floor_list(zs, nodes, floors)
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
stored = old if os.environ.get("MAPPORT_KILLZ_STORED","0")=="1" else None   # today's value: read above, before anything below overwrites it
if stored is not None: m("stored KillZ of the level (today's value): %.1f" % stored)
new_killz, source, reason, dnotes = killz_rule.decide_final(author, stored, floor_ref, vols, margin=float(os.environ.get("MAPPORT_KILLZ_MARGIN","120")),
    liquid_margin=float(os.environ.get("MAPPORT_KILLZ_LIQUID_MARGIN","") or os.environ.get("MAPPORT_KILLZ_MARGIN","120")), known_floors=known, reach=reach)
for n in dnotes: m("NOTE "+n)
m("KillZ: %.1f -> %.1f  source=%s  reason: %s" % (old,new_killz,source,reason))
m("KILLZ-SET %.1f source=%s reason=%s" % (new_killz, source, reason))
if DRY:
    m("DRYRUN: KillZ not set, map not saved")
else:
    ws.set_editor_property("kill_z", new_killz)
    ok=ue.save_map(world, MAP)
    m("map saved ok=%s"%ok)
m(killz_rule.check(new_killz, author is not None, nodes, actor_min, boxes))
m("done")
