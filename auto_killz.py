"""auto_killz.py -- world KillZ of a converted map (convert leg 11.95).  The decision is killz_rule.py (pure Python):
the source's own KillZ when the dump has one; else lowest walkable reference - margin, lowered further to stay below
the bottom of every liquid / pain / physics volume (dump hulls + the volumes live in the map).

env: MAPPORT_OUTPKG, MAPPORT_STATUS, MAPPORT_JSON (actor dump; without it only live evidence is used),
     MAPPORT_KILLZ_MARGIN (below the lowest walkable reference, default 200; convert_map.sh passes 120),
     MAPPORT_KILLZ_LIQUID_MARGIN (below the lowest liquid volume bottom, default = the margin),
     MAPPORT_KILLZ_DRYRUN=1 (compute and report only: KillZ is not set, the map is not saved),
     MAPPORT_KILLZ_IGNORE_SOURCE=1 (do not take the source's KillZ; the computed value is used)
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
MARGIN=float(os.environ.get("MAPPORT_KILLZ_MARGIN","200"))
LIQ_MARGIN=float(os.environ.get("MAPPORT_KILLZ_LIQUID_MARGIN","") or MARGIN)
DRY=os.environ.get("MAPPORT_KILLZ_DRYRUN","0")=="1"
IGNORE_SRC=os.environ.get("MAPPORT_KILLZ_IGNORE_SOURCE","0")=="1"
JSON_IN=os.environ.get("MAPPORT_JSON","")
open(SF,"w").close()
def m(s):
    with open(SF,"a") as f: f.write(str(s)+"\n"); f.flush()
    unreal.log("KILLZ: "+str(s))
world=ue.load_map(MAP)
acts=ue.actors().get_all_level_actors()
# lowest walkable reference: PlayerStarts + pickups + weapon bases sit ON floor
WALK=("PlayerStart","Pickup","Weapon","Ammo","Health","Armor","Powerup","FlagBase","FlagSpawner","DeliveryPoint","SupplyChest","JumpPad","Rally")
zs=[]
for a in acts:
    n=a.get_class().get_name()
    if any(k.lower() in n.lower() for k in WALK):
        z=a.get_actor_location().z
        if math.isfinite(z): zs.append(z)
floor_min=min(zs) if zs else None

# source evidence from the actor dump: the map's own KillZ + the cooked hulls of its liquid / pain / physics volumes
src_killz=None; vols=[]; nodes=[]; floors=[]; boxes=[]
if JSON_IN and os.path.exists(JSON_IN):
    try:
        exports=json.load(open(JSON_IN, encoding="utf-8"))
        src_killz, authored = killz_rule.source_killz(exports)
        vols=killz_rule.dump_volumes(exports)
        nodes=killz_rule.path_node_floors(exports); floors=killz_rule.bsp_floors(exports); boxes=killz_rule.kill_boxes(exports)
        m("source KillZ: %s" % ("%.1f (in the dump)" % src_killz if authored else "not in the dump (engine default)"))
        del exports
    except Exception as ex:
        m("WARN dump unreadable (%r): live evidence only" % ex)
else:
    m("WARN no actor dump (MAPPORT_JSON=%r): live evidence only, source KillZ unknown" % JSON_IN)
if IGNORE_SRC and src_killz is not None:
    m("MAPPORT_KILLZ_IGNORE_SOURCE=1: source KillZ %.1f not used" % src_killz); src_killz=None
# live evidence: the same volume classes as they stand in the converted map (reconstructed boxes, restored brushes)
PV=getattr(unreal,"PhysicsVolume",None)
for a in acts:
    try:
        cn=a.get_class().get_name()
        if not ((PV is not None and isinstance(a,PV)) or "Volume" in cn) or not killz_rule.is_liquid_type(cn):
            continue
        o,e=a.get_actor_bounds(False)
        if e.z>0 and math.isfinite(o.z) and math.isfinite(e.z):
            vols.append({"type":cn,"name":"live:"+a.get_actor_label(),"liquid":True,"zmin":o.z-e.z,"zmax":o.z+e.z})
    except Exception as ex:
        m("WARN live volume %r" % ex)
liq=[v for v in vols if v.get("liquid") and v.get("zmin") is not None]
for v in sorted(liq, key=lambda v: v["zmin"])[:6]:
    m("liquid/pain volume %s %s z %.1f..%.1f" % (v["type"], v["name"], v["zmin"], v["zmax"]))
m("liquid/pain volumes with a box=%d (dump + live)" % len(liq))

actor_min=floor_min
floor_min, low_kind = killz_rule.walkable_min(actor_min, nodes, floors)
m("lowest walkable: start/pickup=%s path node=%s of %d bsp floors=%d -> %s (%s)"%(actor_min, nodes[0] if nodes else None, len(nodes), len(floors), floor_min, low_kind))
new_killz, reason, notes = killz_rule.decide(floor_min, MARGIN, src_killz, vols, LIQ_MARGIN)
for n in notes: m("NOTE "+n)
if new_killz is None:
    m("FATAL: no walkable-reference actors, no liquid volumes and no source KillZ"); raise SystemExit(1)
ws=world.get_world_settings()
old=ws.get_editor_property("kill_z")
m("walkable refs=%d lowest_floor_z=%s  KillZ: %.1f -> %.1f (margin %.0f)"%(len(zs),"%.1f"%floor_min if floor_min is not None else "none",old,new_killz,MARGIN))
m("rule=%s  old rule (floor - margin) would give %s" % (reason, "%.1f"%killz_rule.decide_old(floor_min,MARGIN) if floor_min is not None else "FATAL"))
m(killz_rule.check(new_killz, src_killz is not None, nodes, actor_min, boxes))
if DRY:
    m("DRYRUN: KillZ not set, map not saved")
else:
    ws.set_editor_property("kill_z", new_killz)
    ok=ue.save_map(world, MAP)
    m("map saved ok=%s"%ok)
m("done")
