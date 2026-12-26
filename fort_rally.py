import unreal, traceback
import sys as _sys, os as _os
_f = globals().get('__file__') or ''
for _p in (_os.environ.get('MAPPORT_SCRIPTS') or _os.environ.get('MAPPORT_WORK', ''), _os.path.dirname(_os.path.abspath(_f)) if _f else '', _os.path.dirname(_os.path.dirname(_os.path.abspath(_f))) if _f else ''):
    if _p and _p not in _sys.path: _sys.path.insert(0, _p)
import ue_compat as ue
OUT=(__import__("os").environ.get("MAPPORT_WORK") or "/path/to/work-mapport") + "/fort_rally_out.txt"; open(OUT,"w").close()
def L(s):
    with open(OUT,"a") as f: f.write(str(s)+"\n")
try:
    for umap in ["/Game/RestrictedAssets/Maps/WIP/FR-Fort","/Game/RestrictedAssets/Maps/WIP/FR-MeltDown"]:
        ue.load_map(umap)
        eas=ue.actors()
        L("### %s"%umap)
        for a in eas.get_all_level_actors():
            if a.get_class().get_name()=="BP_RallyPoint_C":
                ca=a.get_editor_property("ControlledActors")
                if ca: L("  %s ControlledActors=%s"%(a.get_actor_label(),[(x.get_actor_label(),x.get_class().get_name()) for x in ca]))
    L("DONE")
except Exception: L("EXC "+traceback.format_exc())
