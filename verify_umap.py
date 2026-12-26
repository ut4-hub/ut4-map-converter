import unreal
import sys as _sys, os as _os
_f = globals().get('__file__') or ''
for _p in (_os.environ.get('MAPPORT_SCRIPTS') or _os.environ.get('MAPPORT_WORK', ''), _os.path.dirname(_os.path.abspath(_f)) if _f else '', _os.path.dirname(_os.path.dirname(_os.path.abspath(_f))) if _f else ''):
    if _p and _p not in _sys.path: _sys.path.insert(0, _p)
import ue_compat as ue
OUT=(__import__("os").environ.get("MAPPORT_WORK") or "/path/to/work-mapport") + "/verify_umap_out.txt"; open(OUT,"w").close()
def L(s):
    with open(OUT,"a") as f: f.write(str(s)+"\n")
w=ue.load_map("/Game/RecoveredMaps/FR-Morbias")
eas=ue.actors()
for a in eas.get_all_level_actors():
    cn=a.get_class().get_name(); lbl=a.get_actor_label()
    if cn=="BP_RallyPoint_C":
        try:
            ca=a.get_editor_property("ControlledActors")
            if ca: L("RALLY %s ControlledActors=%s"%(lbl,[x.get_actor_label() for x in ca]))
        except Exception as e: L("rally err %r"%e)
    if lbl in ("RESTORED_BP_TeamDeco_Chevrons10","RESTORED_PowerupBase_86"):
        for c in a.get_components_by_class(unreal.PointLightComponent):
            L("LIGHT %s I=%s"%(lbl,c.get_editor_property("intensity")))
L("DONE")
