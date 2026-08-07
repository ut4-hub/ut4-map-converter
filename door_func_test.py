import unreal, traceback
OUT="/mnt/vms/work-mapport/door_func_out.txt"; open(OUT,"w").close()
def L(s):
    with open(OUT,"a") as f: f.write(str(s)+"\n")
try:
    w=unreal.EditorLoadingAndSavingUtils.load_map("/Game/RecoveredMaps/FR-Morbias")
    eas=unreal.get_editor_subsystem(unreal.EditorActorSubsystem)
    doors=[a for a in eas.get_all_level_actors() if a.get_class().get_name()=="BP_TeamDoor_C"]
    L("doors=%d"%len(doors))
    for a in sorted(doors,key=lambda x:x.get_actor_label()):
        mt=a.get_editor_property("MyTeam")
        lock=a.get_editor_property("bStartsGameLocked")
        rc=a.get_editor_property("bRallyPointControlled")
        res={}
        for team in (0,1,255):
            try:
                r=a.call_method("IsAllowedThrough",(team,))
                res[team]=r
            except Exception as e:
                res[team]="ERR:%s"%e
        L("%s MyTeam=%s locked=%s rallyCtl=%s -> IsAllowedThrough{red0:%s blue1:%s none255:%s}"%(
            a.get_actor_label(), mt, lock, rc, res.get(0),res.get(1),res.get(255)))
    # confirm rally controls doors
    for a in eas.get_all_level_actors():
        if a.get_class().get_name()=="BP_RallyPoint_C":
            ca=a.get_editor_property("ControlledActors")
            if ca: L("RALLY %s controls %s"%(a.get_actor_label(),[x.get_actor_label() for x in ca]))
    L("DONE")
except Exception:
    L("EXC "+traceback.format_exc())
