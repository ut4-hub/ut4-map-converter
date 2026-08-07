import unreal, os
PKG=os.environ.get("MAPPORT_OUTPKG","/Game/RecoveredMaps/FR-Horus_WIP03")
SF=os.environ.get("MAPPORT_STATUS","/mnt/vms/work-mapport/killz.txt"); open(SF,"w").close()
def m(s): open(SF,"a").write(str(s)+"\n"); unreal.log("KILLZ: "+str(s))
world=unreal.EditorLoadingAndSavingUtils.load_map(PKG)
ws=world.get_world_settings()
m("KillZ=%s" % ws.get_editor_property("kill_z"))
try: m("bEnableWorldBoundsChecks=%s" % ws.get_editor_property("enable_world_bounds_checks"))
except Exception as e: m("wbchk err %r"%e)
# floor z range from player starts + blocking meshes
zs=[]; startz=[]
eas=unreal.get_editor_subsystem(unreal.EditorActorSubsystem)
for a in eas.get_all_level_actors():
    cn=a.get_class().get_name()
    if "PlayerStart" in cn:
        startz.append(a.get_actor_location().z)
    for c in a.get_components_by_class(unreal.StaticMeshComponent):
        if c.get_editor_property("static_mesh"):
            zs.append(c.get_world_location().z)
if startz: m("PlayerStart z: min=%.0f max=%.0f" % (min(startz),max(startz)))
if zs: m("static-mesh actor z: min=%.0f max=%.0f" % (min(zs),max(zs)))
m("done")
