"""zn_precheck.py -- early WRONG-HOST check for a host whose content tree is read-only (MAPPORT_CONTENT_RO=1, convert_map.sh runs this leg right after the import).

rebake.sh ends a build with exit 29 "FATAL: WRONG-HOST" when a mesh without normals cannot be replaced in a content tree that cannot be written.  It found
that at step [2/7] of the rebake, after an hour of conversion (FR-Fallen-v13: 59 minutes lost).  The same test, early: the loaded level's visible meshes with more than
25 % zero normals (ue.visible_zero_normal_meshes, the function rebake_prep.py uses too), of which this leg keeps the ones a repoint to a "<name>_N" clone cannot help
and an in-place replacement cannot reach:
  converter-built (ue.converter_built), outside /Game/RecoveredMaps (the worker's own, writable), no existing "<name>_N" clone, and the file not writable here
  (ue.asset_unwritable).
env: MAPPORT_OUTPKG, MAPPORT_STATUS.  Output lines: "ZN-PRE <package>: ...", then "ZN-PRECHECK WRONG-HOST n=<n>" or "ZN-PRECHECK OK", then "done".
"""
import unreal, os
import sys as _sys, os as _os
_f = globals().get('__file__') or ''
for _p in (_os.environ.get('MAPPORT_SCRIPTS') or _os.environ.get('MAPPORT_WORK', ''), _os.path.dirname(_os.path.abspath(_f)) if _f else '', _os.path.dirname(_os.path.dirname(_os.path.abspath(_f))) if _f else ''):
    if _p and _p not in _sys.path: _sys.path.insert(0, _p)
import ue_compat as ue
PKG = os.environ["MAPPORT_OUTPKG"]
SF = os.environ.get("MAPPORT_STATUS", "/tmp/zn_precheck.txt")
open(SF, "w").close()
def m(s):
    with open(SF, "a") as f: f.write(str(s) + "\n")
    unreal.log("ZNPRECHECK: " + str(s))
def check():
    ue.load_map(PKG)
    bad = []
    for pp, zf in ue.visible_zero_normal_meshes(log=m):
        if pp.startswith("/Game/RecoveredMaps/"): continue
        if not ue.converter_built(pp): continue
        if ue.asset_exists(pp + "_N"): continue
        why = ue.asset_unwritable(pp)
        if why:
            bad.append(pp); m("ZN-PRE %s: %.0f%% zero normals, no _N clone, %s" % (pp, 100 * zf, why))
    m("ZN-PRECHECK %s" % (("WRONG-HOST n=%d" % len(bad)) if bad else "OK"))
try:
    check()
except Exception as ex:
    m("ZN-PRECHECK ERROR %r" % ex)
m("done")
try:
    unreal.SystemLibrary.quit_editor()
except Exception:
    pass
