import unreal
SF="/mnt/vms/work-mapport/probe_reach_status.txt"
open(SF,"w").close()
def m(s):
    with open(SF,"a") as f: f.write(str(s)+"\n")
    unreal.log("REACH: "+str(s))
w=unreal.EditorLoadingAndSavingUtils.load_map("/Game/RecoveredMaps/FR-Morbias")
eas=unreal.get_editor_subsystem(unreal.EditorActorSubsystem)
acts=eas.get_all_level_actors()
def floor_under(loc):
    # trace down 6000 units to find floor
    start=unreal.Vector(loc.x,loc.y,loc.z+50)
    end=unreal.Vector(loc.x,loc.y,loc.z-6000)
    hit=unreal.SystemLibrary.line_trace_single(w,start,end,unreal.TraceTypeQuery.TRACE_TYPE_QUERY1,False,[],unreal.DrawDebugTrace.NONE,True)
    return hit
spawner=delivery=None
reds=[]; blues=[]; starts=[]
for a in acts:
    cn=a.get_class().get_name()
    if "BlitzFlagSpawner" in cn: spawner=a
    elif "BlitzDeliveryPoint" in cn: delivery=a
    elif "PlayerStart" in cn:
        loc=a.get_actor_location()
        tn=None
        try: tn=a.get_editor_property("team_num")
        except Exception:
            try: tn=a.get_editor_property("TeamNum")
            except Exception: pass
        starts.append((cn,tn,loc))
for name,act in [("SPAWNER(red/team0)",spawner),("DELIVERY(blue/team1)",delivery)]:
    if act is None: m("%s = MISSING"%name); continue
    loc=act.get_actor_location()
    tn=None
    try: tn=act.get_editor_property("team_num")
    except Exception: pass
    m("%s at (%.0f,%.0f,%.0f) team=%s"%(name,loc.x,loc.y,loc.z,tn))
    hr=floor_under(loc)
    if hr[0]:
        imp=hr[4]  # impact point
        m("   floor hit z=%.0f  -> flag is %.0f units above floor"%(imp.z, loc.z-imp.z))
    else:
        m("   NO FLOOR within 6000 below -> FLOATING/unreachable")
m("player starts: %d total"%len(starts))
for cn,tn,loc in starts:
    m("   start team=%s at (%.0f,%.0f,%.0f)"%(tn,loc.x,loc.y,loc.z))
m("DONE")
