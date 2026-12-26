import unreal
import sys as _sys, os as _os
_f = globals().get('__file__') or ''
for _p in (_os.environ.get('MAPPORT_SCRIPTS') or _os.environ.get('MAPPORT_WORK', ''), _os.path.dirname(_os.path.abspath(_f)) if _f else '', _os.path.dirname(_os.path.dirname(_os.path.abspath(_f))) if _f else ''):
    if _p and _p not in _sys.path: _sys.path.insert(0, _p)
import ue_compat as ue
SF = (__import__("os").environ.get("MAPPORT_WORK") or "/path/to/work-mapport") + "/probe_enum2_status.txt"
open(SF, "w").close()
def m(s):
    with open(SF, "a") as f: f.write(str(s)+"\n"); f.flush()
world = ue.load_map("/Game/RecoveredMaps/FR-Morbias")
eas = ue.actors()
door = None
for a in eas.get_all_level_actors():
    if a.get_actor_label() == "RESTORED_BP_TeamDoor2":
        door = a
m("readback current MyTeam: %r" % (door.get_editor_property("MyTeam"),))
for val in ("NewEnumerator1", "E_TeamDeco::NewEnumerator1", b"\x01"):
    try:
        door.set_editor_property("MyTeam", val)
        m("SET OK with %r; readback=%r" % (val, door.get_editor_property("MyTeam")))
        break
    except Exception as ex:
        m("set %r failed: %r" % (val, str(ex)[:160]))
m("done")
