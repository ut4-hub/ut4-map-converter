"""Remove LineUpZone actors: their camera/stage spots are per-instance-edited in
the source map, which the dump cannot restore; class-default spots put the intro
camera and staged pawns at/below floor level (below-map camera + spawn bounce)."""
import unreal, os
import sys as _sys, os as _os
_f = globals().get('__file__') or ''
for _p in (_os.environ.get('MAPPORT_SCRIPTS') or _os.environ.get('MAPPORT_WORK', ''), _os.path.dirname(_os.path.abspath(_f)) if _f else '', _os.path.dirname(_os.path.dirname(_os.path.abspath(_f))) if _f else ''):
    if _p and _p not in _sys.path: _sys.path.insert(0, _p)
import ue_compat as ue
PKG = os.environ.get("MAPPORT_OUTPKG", "/Game/RecoveredMaps/FR-Morbias")
SF = os.environ.get("MAPPORT_STATUS", (__import__("os").environ.get("MAPPORT_WORK") or "/path/to/work-mapport") + "/remove_lineup_status.txt")
open(SF, "w").close()
def m(s):
    with open(SF, "a") as f: f.write(str(s)+"\n"); f.flush()
    unreal.log("LINEUP: " + str(s))
world = ue.load_map(PKG)
eas = ue.actors()
n = 0
for a in list(eas.get_all_level_actors()):
    if a.get_class().get_name().startswith("LineUpZone"):
        m("removing %s (%s)" % (a.get_actor_label(), a.get_class().get_name()))
        eas.destroy_actor(a); n += 1
m("removed=%d" % n)
m("save_map ok=%s" % ue.save_map(world, PKG))
m("done")
