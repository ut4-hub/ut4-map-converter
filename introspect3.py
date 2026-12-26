import unreal, traceback
import sys as _sys, os as _os
_f = globals().get('__file__') or ''
for _p in (_os.environ.get('MAPPORT_SCRIPTS') or _os.environ.get('MAPPORT_WORK', ''), _os.path.dirname(_os.path.abspath(_f)) if _f else '', _os.path.dirname(_os.path.dirname(_os.path.abspath(_f))) if _f else ''):
    if _p and _p not in _sys.path: _sys.path.insert(0, _p)
import ue_compat as ue
OUT=(__import__("os").environ.get("MAPPORT_WORK") or "/path/to/work-mapport") + "/introspect3_out.txt"
open(OUT,"w").close()
def L(s):
    with open(OUT,"a") as f: f.write(str(s)+"\n"); f.flush()
NAMES=["MyTeam","bStartsGameLocked","OpenOnceOnly","bRallyPointControlled","AlwaysOpenFromInside","PermissionsEnabled"]
def go(umap):
    w=ue.load_map(umap)
    eas=ue.actors()
    L("### %s"%umap)
    for a in eas.get_all_level_actors():
        if a.get_class().get_name()!="BP_TeamDoor_C": continue
        d={}
        for n in NAMES:
            try: d[n]=a.get_editor_property(n)
            except Exception: pass
        loc=a.get_actor_location()
        L("  %s (%.0f,%.0f,%.0f) %s"%(a.get_actor_label(),loc.x,loc.y,loc.z,d))
try:
    go("/Game/RestrictedAssets/Maps/WIP/FR-Fort")
    go("/Game/RestrictedAssets/Maps/WIP/FR-MeltDown")
    go("/Game/RestrictedAssets/Maps/Community/FR-Fort5")
    L("DONE")
except Exception: L("EXC "+traceback.format_exc())
