"""auto_killz.py -- world KillZ of a converted map (convert leg 11.95).  The decision is killz_rule.py (pure Python):
the author's own KillZ (actors dump, else mapsrc/map.json) exactly; no author value = the engine default.
Neither source readable = this step FAILS (no guess).  The old 'lowest walkable reference - margin' rule is gone: it was added
(5c1326f) so a pawn that fell through a BSP collision seam would not snag on a BSP underside far above a very low default kill
plane; it also cut off real floors and water, and replaced author values (FR-District-v5: -819.7 for the author's -1000).

env: MAPPORT_OUTPKG, MAPPORT_STATUS,
     MAPPORT_JSON          actor dump <Map>-actors.json (first source of the author's value),
     MAPPORT_KILLZ_MAPSRC  the map's mapsrc directory (map.json = second source; default <MAPPORT_DATA>/mapsrc-out/<Map>/mapsrc),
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
new_killz, reason = killz_rule.decide_author(author)
# evidence for the KILLZ-CHECK guard only (it does not move the value): path nodes, the author's kill volumes, lowest start / pickup
nodes=[]; boxes=[]
if exports is not None:
    try: nodes=killz_rule.path_node_floors(exports); boxes=killz_rule.kill_boxes(exports)
    except Exception as ex: m("WARN guard evidence unreadable (%r)" % ex)
    del exports
world=ue.load_map(MAP)
acts=ue.actors().get_all_level_actors()
WALK=("PlayerStart","Pickup","Weapon","Ammo","Health","Armor","Powerup","FlagBase","FlagSpawner","DeliveryPoint","SupplyChest","JumpPad","Rally")
zs=[a.get_actor_location().z for a in acts if any(k.lower() in a.get_class().get_name().lower() for k in WALK)]
zs=[z for z in zs if math.isfinite(z)]
actor_min=min(zs) if zs else None
ws=world.get_world_settings()
old=ws.get_editor_property("kill_z")
m("KillZ: %.1f -> %.1f  rule=%s" % (old,new_killz,reason))
m("KILLZ-SET %.1f rule=%s" % (new_killz, reason))
if DRY:
    m("DRYRUN: KillZ not set, map not saved")
else:
    ws.set_editor_property("kill_z", new_killz)
    ok=ue.save_map(world, MAP)
    m("map saved ok=%s"%ok)
m(killz_rule.check(new_killz, author is not None, nodes, actor_min, boxes))
m("done")
