import unreal, os, math
import sys as _sys, os as _os
_f = globals().get('__file__') or ''
for _p in (_os.environ.get('MAPPORT_WORK', ''), _os.path.dirname(_os.path.abspath(_f)) if _f else '', _os.path.dirname(_os.path.dirname(_os.path.abspath(_f))) if _f else ''):
    if _p and _p not in _sys.path: _sys.path.insert(0, _p)
import ue_compat as ue
SF=os.environ.get("MAPPORT_STATUS","/tmp/auto_killz.txt")
MAP=os.environ.get("MAPPORT_OUTPKG","/Game/RecoveredMaps/FR-Horus_WIP03")
MARGIN=float(os.environ.get("MAPPORT_KILLZ_MARGIN","200"))
open(SF,"w").close()
def m(s):
    with open(SF,"a") as f: f.write(str(s)+"\n"); f.flush()
    unreal.log("KILLZ: "+str(s))
world=ue.load_map(MAP)
acts=ue.actors().get_all_level_actors()
# lowest walkable reference: PlayerStarts + pickups + weapon bases sit ON floor
WALK=("PlayerStart","Pickup","Weapon","Ammo","Health","Armor","Powerup","FlagBase","FlagSpawner")
zs=[]
for a in acts:
    n=a.get_class().get_name()
    if any(k.lower() in n.lower() for k in WALK):
        z=a.get_actor_location().z
        if math.isfinite(z): zs.append(z)
if not zs:
    m("FATAL: no walkable-reference actors found"); raise SystemExit(1)
floor_min=min(zs)
ws=world.get_world_settings()
old=ws.get_editor_property("kill_z")
new_killz=floor_min-MARGIN
ws.set_editor_property("kill_z", new_killz)
# also ensure world-bounds check doesn't teleport-stick; keep default
ok=ue.save_map(world, MAP)
m("walkable refs=%d lowest_floor_z=%.1f  KillZ: %.1f -> %.1f (margin %.0f)"%(len(zs),floor_min,old,new_killz,MARGIN))
m("map saved ok=%s"%ok)
m("done")
