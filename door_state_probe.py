import unreal, os
import sys as _sys, os as _os
_f = globals().get('__file__') or ''
for _p in (_os.environ.get('MAPPORT_SCRIPTS') or _os.environ.get('MAPPORT_WORK', ''), _os.path.dirname(_os.path.abspath(_f)) if _f else '', _os.path.dirname(_os.path.dirname(_os.path.abspath(_f))) if _f else ''):
    if _p and _p not in _sys.path: _sys.path.insert(0, _p)
import ue_compat as ue
SF=(__import__("os").environ.get("MAPPORT_WORK") or "/path/to/work-mapport") + "/door_state_probe.txt"; open(SF,"w").close()
def m(s): open(SF,"a").write(str(s)+"\n"); unreal.log("DOORP: "+str(s))
world=ue.load_map("/Game/RecoveredMaps/FR-Horus_WIP03")
eas=ue.actors()
for a in eas.get_all_level_actors():
    n=a.get_actor_label()
    if "TeamDoor" not in n and "TeamDoor" not in a.get_class().get_name(): continue
    cls=a.get_class().get_name()
    props={}
    for p in ("MyTeam","bStartsGameLocked","OpenOnceOnly","AlwaysOpenFromInside","bRallyPointControlled","StartLocked","bLocked"):
        for attempt in (p, p.lower(), p[1:].lower() if p.startswith("b") else None):
            if not attempt: continue
            try:
                props[p]=str(a.get_editor_property(attempt)); break
            except Exception: pass
    loc=a.get_actor_location()
    m("%s class=%s loc=(%.0f,%.0f,%.0f) %s"%(n,cls,loc.x,loc.y,loc.z,props))
m("done")
