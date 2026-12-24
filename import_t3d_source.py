"""import_t3d_source.py -- build an uncooked-origin map from its T3D source text.

mapsrc (origin=uncooked-source) -> dump_to_t3d.py -> THIS leg: a blank map,
the editor's level factory imports every actor (brushes with their polygons,
components, real property text), the BSP is rebuilt from the source brushes,
and the map is saved as /Game/RecoveredMaps/<Map>.  No per-class logic: the
T3D is the map.
env: MAPPORT_T3D_IN, MAPPORT_OUTPKG, MAPPORT_STATUS
"""
import unreal, os
import sys as _sys, os as _os
for _p in (_os.environ.get('MAPPORT_WORK', ''),):
    if _p and _p not in _sys.path: _sys.path.insert(0, _p)
import ue_compat as ue
T3D = os.environ["MAPPORT_T3D_IN"]; PKG = os.environ["MAPPORT_OUTPKG"]
SF = os.environ.get("MAPPORT_STATUS", "/tmp/import_t3d_source.txt")
open(SF, "w").close()
def m(s):
    with open(SF, "a") as f: f.write(str(s) + "\n")
    unreal.log("T3DSRC: " + str(s))
m("start %s -> %s (%s)" % (T3D, PKG, ue.banner()))
world = ue.new_blank_map(False)
n0 = len(ue.actors().get_all_level_actors())
unreal.SystemLibrary.execute_console_command(world, "MAP IMPORTADD FILE=" + T3D)
# the import leaves the world cleaned-up: save + reload before touching it
ok = ue.save_map(world, PKG)
world = ue.load_map(PKG)
acts = ue.actors().get_all_level_actors()
m("imported actors %d -> %d (save=%s)" % (n0, len(acts), ok))
import collections
cc = collections.Counter(a.get_class().get_name() for a in acts)
m("classes: %s" % dict(cc.most_common(12)))
# source brushes -> BSP
unreal.SystemLibrary.execute_console_command(world, "MAP REBUILD ALLVISIBLE")
ok = ue.save_map(world, PKG)
m("bsp rebuilt, save=%s brushes=%d" % (ok, cc.get("Brush", 0)))
m("done")
