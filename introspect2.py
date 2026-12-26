import unreal, traceback
import sys as _sys, os as _os
_f = globals().get('__file__') or ''
for _p in (_os.environ.get('MAPPORT_SCRIPTS') or _os.environ.get('MAPPORT_WORK', ''), _os.path.dirname(_os.path.abspath(_f)) if _f else '', _os.path.dirname(_os.path.dirname(_os.path.abspath(_f))) if _f else ''):
    if _p and _p not in _sys.path: _sys.path.insert(0, _p)
import ue_compat as ue
OUT=(__import__("os").environ.get("MAPPORT_WORK") or "/path/to/work-mapport") + "/introspect2_out.txt"
open(OUT,"w").close()
def L(s):
    with open(OUT,"a") as f: f.write(str(s)+"\n"); f.flush()
try:
    w=ue.load_map("/Game/RecoveredMaps/FR-Morbias")
    eas=ue.actors()
    door=None; rally=None
    for a in eas.get_all_level_actors():
        cn=a.get_class().get_name()
        if cn=="BP_TeamDoor_C" and door is None: door=a
        if cn=="BP_RallyPoint_C" and rally is None: rally=a
    def props_of(a,label):
        L("=== %s %s ==="%(label, a.get_actor_label()))
        # enumerate exposed properties via dir(), filter getters
        seen=set()
        for nm in sorted(dir(a)):
            if nm.startswith("_"): continue
            if any(t in nm.lower() for t in ["team","door","lock","rally","open","permission","overlap","target","link","control","partner"]):
                try:
                    v=a.get_editor_property(nm)
                    L("  %s = %r (%s)"%(nm, v, type(v).__name__))
                    seen.add(nm)
                except Exception as e:
                    pass
    if door: props_of(door,"DOOR")
    if rally: props_of(rally,"RALLY")
    # also try exact-name reads across all doors
    L("=== per-door exact reads ===")
    NAMES=["MyTeam","bStartsGameLocked","OpenOnceOnly","bRallyPointControlled","AlwaysOpenFromInside","PermissionsEnabled"]
    for a in eas.get_all_level_actors():
        if a.get_class().get_name()!="BP_TeamDoor_C": continue
        d={}
        for n in NAMES:
            try: d[n]=a.get_editor_property(n)
            except Exception: pass
        L("  %s %s"%(a.get_actor_label(), d))
    L("DONE")
except Exception:
    L("EXC "+traceback.format_exc())
