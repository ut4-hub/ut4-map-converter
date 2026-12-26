import unreal
import sys as _sys, os as _os
_f = globals().get('__file__') or ''
for _p in (_os.environ.get('MAPPORT_SCRIPTS') or _os.environ.get('MAPPORT_WORK', ''), _os.path.dirname(_os.path.abspath(_f)) if _f else '', _os.path.dirname(_os.path.dirname(_os.path.abspath(_f))) if _f else ''):
    if _p and _p not in _sys.path: _sys.path.insert(0, _p)
import ue_compat as ue
SF=(__import__("os").environ.get("MAPPORT_WORK") or "/path/to/work-mapport") + "/probe_shipped_status.txt"
open(SF,"w").close()
def m(s):
    with open(SF,"a") as f: f.write(str(s)+"\n")
    unreal.log("PROBE: "+str(s))

def dump_actor(a):
    n=a.get_class().get_name()
    loc=a.get_actor_location()
    m("  ACTOR %s label=%s loc=(%.0f,%.0f,%.0f)"%(n,a.get_actor_label(),loc.x,loc.y,loc.z))
    for prop in ["team_num","team_flag_types","carried_object_class","my_flag"]:
        try:
            v=a.get_editor_property(prop)
            m("     %s = %r"%(prop,v))
        except Exception as e:
            m("     %s ERR %s"%(prop,e))

def probe_cdo(path):
    m("== CDO %s =="%path)
    bpcls=ue.assets.load_blueprint_class(path)
    if not bpcls:
        m("   load_blueprint_class FAILED"); return
    cdo=unreal.get_default_object(bpcls)
    m("   class=%s parent-ok"%(bpcls.get_name()))
    for prop in ["team_num","team_flag_types","carried_object_class"]:
        try:
            v=cdo.get_editor_property(prop)
            m("   CDO %s = %r"%(prop,v))
        except Exception as e:
            m("   CDO %s ERR %s"%(prop,e))

for mp in ["/Game/RestrictedAssets/Maps/WIP/FR-Fort","/Game/RestrictedAssets/Maps/WIP/FR-MeltDown"]:
    m("###### MAP %s ######"%mp)
    try:
        w=ue.load_map(mp)
        eas=ue.actors()
        for a in eas.get_all_level_actors():
            cn=a.get_class().get_name()
            if any(k in cn for k in ["Blitz","Flag","Delivery","Spawner","FlagBase"]):
                dump_actor(a)
    except Exception as e:
        m("  MAP LOAD ERR %s"%e)

probe_cdo("/Game/RestrictedAssets/Proto/UT3_Pickups/Flag/UTBlitzFlagSpawner")
probe_cdo("/Game/RestrictedAssets/Proto/UT3_Pickups/Flag/UTBlitzDeliveryPoint")
m("DONE")
