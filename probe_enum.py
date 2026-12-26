import unreal, os
import sys as _sys, os as _os
_f = globals().get('__file__') or ''
for _p in (_os.environ.get('MAPPORT_SCRIPTS') or _os.environ.get('MAPPORT_WORK', ''), _os.path.dirname(_os.path.abspath(_f)) if _f else '', _os.path.dirname(_os.path.dirname(_os.path.abspath(_f))) if _f else ''):
    if _p and _p not in _sys.path: _sys.path.insert(0, _p)
import ue_compat as ue
SF = (__import__("os").environ.get("MAPPORT_WORK") or "/path/to/work-mapport") + "/probe_enum_status.txt"
open(SF, "w").close()
def m(s):
    with open(SF, "a") as f: f.write(str(s)+"\n"); f.flush()
et = getattr(unreal, "E_TeamDeco", None)
m("E_TeamDeco exposed: %s" % (et is not None))
if et:
    m("members: %s" % [x for x in dir(et) if not x.startswith("_")])
    try:
        m("call with 1: %r" % et(1))
    except Exception as ex:
        m("call err %r" % ex)
# also test setting on a spawned door
world = ue.load_map("/Game/RecoveredMaps/FR-Morbias")
eas = ue.actors()
for a in eas.get_all_level_actors():
    if a.get_actor_label() == "RESTORED_BP_TeamDoor2":
        for name in ("MyTeam", "my_team"):
            for val in ([et(1)] if et else []) + [1]:
                try:
                    a.set_editor_property(name, val)
                    m("SET OK %s = %r; readback=%r" % (name, val, a.get_editor_property(name)))
                    raise SystemExit
                except SystemExit:
                    raise
                except Exception as ex:
                    m("set %s %r failed: %r" % (name, val, ex))
m("done")
