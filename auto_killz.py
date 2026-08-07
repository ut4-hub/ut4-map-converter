import unreal, os, math
SF=os.environ.get("MAPPORT_STATUS","/tmp/auto_killz.txt")
MAP=os.environ.get("MAPPORT_OUTPKG","/Game/RecoveredMaps/FR-Horus_WIP03")
MARGIN=float(os.environ.get("MAPPORT_KILLZ_MARGIN","200"))
open(SF,"w").close()
def m(s):
    with open(SF,"a") as f: f.write(str(s)+"\n"); f.flush()
    unreal.log("KILLZ: "+str(s))
world=unreal.EditorLoadingAndSavingUtils.load_map(MAP)
acts=unreal.get_editor_subsystem(unreal.EditorActorSubsystem).get_all_level_actors()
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
ok=unreal.EditorLoadingAndSavingUtils.save_map(world, MAP)
m("walkable refs=%d lowest_floor_z=%.1f  KillZ: %.1f -> %.1f (margin %.0f)"%(len(zs),floor_min,old,new_killz,MARGIN))
m("map saved ok=%s"%ok)
m("done")
