import unreal, traceback
import sys as _sys, os as _os
_f = globals().get('__file__') or ''
for _p in (_os.environ.get('MAPPORT_SCRIPTS') or _os.environ.get('MAPPORT_WORK', ''), _os.path.dirname(_os.path.abspath(_f)) if _f else '', _os.path.dirname(_os.path.dirname(_os.path.abspath(_f))) if _f else ''):
    if _p and _p not in _sys.path: _sys.path.insert(0, _p)
import ue_compat as ue
OUT=(__import__("os").environ.get("MAPPORT_WORK") or "/path/to/work-mapport") + "/introspect_lights_out.txt"
open(OUT,"w").close()
def L(s):
    with open(OUT,"a") as f: f.write(str(s)+"\n"); f.flush()
try:
    w=ue.load_map("/Game/RecoveredMaps/FR-Morbias")
    eas=ue.actors()
    rows=[]
    for a in eas.get_all_level_actors():
        loc=a.get_actor_location()
        h=(loc.x**2+loc.y**2)**0.5
        # gather any light components
        for ctype,cname in ((unreal.PointLightComponent,"Point"),(unreal.SpotLightComponent,"Spot")):
            for c in a.get_components_by_class(ctype):
                try: inten=c.get_editor_property("intensity")
                except Exception: inten=None
                rows.append((h,a.get_actor_label(),a.get_class().get_name(),cname,round(loc.x),round(loc.y),round(loc.z),inten))
    rows.sort()
    L("=== light components sorted by horizontal dist from origin (first 25) ===")
    for r in rows[:25]:
        L("h=%.0f %s [%s] %s (%d,%d,%d) I=%s"%r)
    L("DONE total=%d"%len(rows))
except Exception: L("EXC "+traceback.format_exc())
