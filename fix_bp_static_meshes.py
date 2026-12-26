"""fix_bp_static_meshes.py -- bind the mesh of Blueprint StaticMeshActors on a BUILT level (repair; see bp_mesh_bind.py).

env: MAPPORT_OUTPKG, MAPPORT_JSON (actors.json dump), MAPPORT_STATUS.  Saves the level when something was bound.
Status lines: BPMESH bound=n already=n ...; BPMESH-CHECK OK|FAIL (FAIL = a wanted mesh could not be bound).
"""
import os, sys, json
import unreal
_f = globals().get("__file__") or ""
for _p in reversed((os.environ.get("MAPPORT_LEGS_DIR", ""), os.path.dirname(os.path.abspath(_f)) if _f else "", os.environ.get("MAPPORT_SCRIPTS") or os.environ.get("MAPPORT_WORK", ""))):
    if _p and _p not in sys.path: sys.path.insert(0, _p)
import ue_compat as ue
import bp_mesh_bind as bb

PKG = os.environ["MAPPORT_OUTPKG"]
SF = os.environ.get("MAPPORT_STATUS", "/tmp/fix_bp_static_meshes.txt")
open(SF, "w").close()
def m(s):
    with open(SF, "a") as fh: fh.write(str(s) + "\n")
    unreal.log("BPMESH: " + str(s))

dump = json.load(open(os.environ["MAPPORT_JSON"], encoding="utf-8"))
world = ue.load_map(PKG)
live = {}
for a in ue.actors().get_all_level_actors():
    try:
        lab = a.get_actor_label()
    except Exception:
        continue
    live[lab] = a
by_name = {}
for n, _c, _mesh, _mats, _p in bb.wanted(dump):
    by_name[n] = live.get(n) or live.get("RESTORED_" + n)
cnt = bb.bind(dump, by_name, lambda p: bool(ue.asset_exists(p)), m)
m("BPMESH %s" % cnt)
ok = True
if cnt["set"]:
    ok = bool(ue.save_map(world, PKG))
    m("saved map ok=%s" % ok)
bad = cnt["asset_missing"] + cnt["failed"]      # no_actor / not_sma: map-local Blueprint classes, built by restore_bp_actors as another class
m("BPMESH-CHECK %s wanted=%d bound=%d already=%d not_bound=%d" % ("FAIL" if (bad or not ok) else "OK", cnt["wanted"], cnt["set"], cnt["already"], bad))
m("done")
