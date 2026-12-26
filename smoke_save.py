import unreal, os
import sys as _sys, os as _os
_f = globals().get('__file__') or ''
for _p in (_os.environ.get('MAPPORT_SCRIPTS') or _os.environ.get('MAPPORT_WORK', ''), _os.path.dirname(_os.path.abspath(_f)) if _f else '', _os.path.dirname(_os.path.dirname(_os.path.abspath(_f))) if _f else ''):
    if _p and _p not in _sys.path: _sys.path.insert(0, _p)
import ue_compat as ue

log = unreal.log

log("SMOKE: start")

# New blank map (in-memory), don't prompt to save existing
world = ue.new_blank_map(False)
log("SMOKE: new_blank_map -> %s" % world)

# spawn an engine cube so the map is non-empty
cube = ue.assets.load_asset("/Engine/BasicShapes/Cube.Cube")
log("SMOKE: loaded cube -> %s" % cube)
eas = ue.actors()
actor = eas.spawn_actor_from_object(cube, unreal.Vector(0,0,0))
log("SMOKE: spawned actor -> %s" % actor)

pkg = "/Game/RecoveredMaps/_pytest"
ok = ue.save_map(world, pkg)
log("SMOKE: save_map ok=%s pkg=%s" % (ok, pkg))
log("SMOKE: done")
