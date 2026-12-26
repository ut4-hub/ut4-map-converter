"""editor_export_t3d.py -- export a loaded (uncooked) map as T3D text.

T3D is the editor's own text form of a level: every actor with its class,
components, non-default properties and - unlike a cooked package - the BSP
SOURCE BRUSHES with their polygons.  t3d_to_dump.py turns it into the
dump-shaped export list mapsrc.py consumes, so real uncooked sources reach
mapsrc v1 through the same exporter as reconstructed ones.
env: MAPPORT_ORACLE_MAP (package path), MAPPORT_T3D_OUT, MAPPORT_STATUS
"""
import unreal, os
import sys as _sys, os as _os
_f = globals().get('__file__') or ''
for _p in (_os.environ.get('MAPPORT_SCRIPTS') or _os.environ.get('MAPPORT_WORK', ''), _os.path.dirname(_os.path.abspath(_f)) if _f else '', _os.path.dirname(_os.path.dirname(_os.path.abspath(_f))) if _f else ''):
    if _p and _p not in _sys.path: _sys.path.insert(0, _p)
import ue_compat as ue
MAP = os.environ["MAPPORT_ORACLE_MAP"]; OUT = os.environ["MAPPORT_T3D_OUT"]
SF = os.environ.get("MAPPORT_STATUS", OUT + ".status")
open(SF, "w").close()
def m(s):
    with open(SF, "a") as f: f.write(str(s) + "\n")
    unreal.log("T3DEXPORT: " + str(s))
world = ue.load_map(MAP)
if not world:
    m("FATAL: cannot load " + MAP); raise SystemExit(1)
if os.path.exists(OUT):
    os.remove(OUT)
unreal.SystemLibrary.execute_console_command(world, "MAP EXPORT FILE=" + OUT)
if not os.path.exists(OUT):
    task = unreal.AssetExportTask()
    task.object = world; task.filename = OUT; task.automated = True; task.prompt = False
    task.replace_identical = True; task.selected = False
    ok = unreal.Exporter.run_asset_export_task(task)
    m("export task ok=%s" % ok)
m("t3d bytes=%d" % (os.path.getsize(OUT) if os.path.exists(OUT) else -1))
# The exporter walks the level's inner objects (grouped by class, by name), not Level->Actors.  That array is the CSG
# order of the brushes, so it is written beside the T3D and t3d_to_dump.py puts the actor blocks back into it.
try:
    import json
    order = [a.get_name() for a in ue.actors().get_all_level_actors()]
    json.dump(order, open(OUT + ".order.json", "w"))
    m("level order: %d actors" % len(order))
except Exception as ex:
    m("level order FAILED %r" % ex)
m("done")
