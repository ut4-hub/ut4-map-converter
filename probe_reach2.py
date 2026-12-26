import unreal
import sys as _sys, os as _os
_f = globals().get('__file__') or ''
for _p in (_os.environ.get('MAPPORT_SCRIPTS') or _os.environ.get('MAPPORT_WORK', ''), _os.path.dirname(_os.path.abspath(_f)) if _f else '', _os.path.dirname(_os.path.dirname(_os.path.abspath(_f))) if _f else ''):
    if _p and _p not in _sys.path: _sys.path.insert(0, _p)
import ue_compat as ue
SF=(__import__("os").environ.get("MAPPORT_WORK") or "/path/to/work-mapport") + "/probe_reach_status.txt"
open(SF,"w").close()
def m(s):
    with open(SF,"a") as f: f.write(str(s)+"\n")
    unreal.log("REACH: "+str(s))
w=ue.load_map("/Game/RecoveredMaps/FR-Morbias")
eas=ue.actors()
def teamnum(a):
    for p in ("team_num","TeamNum"):
        try: return a.get_editor_property(p)
        except Exception: pass
    return "?"
spawner=delivery=None; starts=[]; navs=[]
for a in eas.get_all_level_actors():
    cn=a.get_class().get_name()
    if "BlitzFlagSpawner" in cn: spawner=a
    elif "BlitzDeliveryPoint" in cn: delivery=a
    elif "PlayerStart" in cn or "UTPlayerStart" in cn:
        starts.append((teamnum(a),a.get_actor_location()))
    elif "Nav" in cn or "Recast" in cn:
        navs.append(cn)
for nm,act in [("SPAWNER team0/red",spawner),("DELIVERY team1/blue",delivery)]:
    if act:
        l=act.get_actor_location(); m("%s at (%.0f,%.0f,%.0f) team=%s"%(nm,l.x,l.y,l.z,teamnum(act)))
    else: m("%s MISSING"%nm)
m("nav actors: %s"%navs)
m("player starts: %d"%len(starts))
for tn,l in sorted(starts,key=lambda x:str(x[0])):
    m("  team=%s (%.0f,%.0f,%.0f)"%(tn,l.x,l.y,l.z))
m("DONE")
