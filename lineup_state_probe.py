import unreal, os
import sys as _sys, os as _os
_f = globals().get('__file__') or ''
for _p in (_os.environ.get('MAPPORT_SCRIPTS') or _os.environ.get('MAPPORT_WORK', ''), _os.path.dirname(_os.path.abspath(_f)) if _f else '', _os.path.dirname(_os.path.dirname(_os.path.abspath(_f))) if _f else ''):
    if _p and _p not in _sys.path: _sys.path.insert(0, _p)
import ue_compat as ue
SF=(__import__("os").environ.get("MAPPORT_WORK") or "/path/to/work-mapport") + "/lineup_state_probe.txt"; open(SF,"w").close()
def m(s): open(SF,"a").write(str(s)+"\n"); unreal.log("LUP: "+str(s))
cls=ue.assets.load_blueprint_class("/Game/RestrictedAssets/Blueprints/LineUpZone")
cdo=unreal.get_default_object(cls)
for p in ("zone_type","b_is_team_spawn_list","b_snap_to_floor","b_use_custom_camera_transform","b_use_custom_spawn_list","camera_location","team_intro_camera_location","solo_intro_camera_location"):
    try: m("CDO %s = %s"%(p,cdo.get_editor_property(p)))
    except Exception as e: m("CDO %s ERR %r"%(p,e))
world=ue.load_map("/Game/RecoveredMaps/FR-Horus_WIP03")
eas=ue.actors()
for a in eas.get_all_level_actors():
    if "LineUpZone" not in a.get_class().get_name(): continue
    loc=a.get_actor_location(); rot=a.get_actor_rotation()
    row="%s loc=(%.0f,%.0f,%.0f) yaw=%.1f"%(a.get_actor_label(),loc.x,loc.y,loc.z,rot.yaw)
    for p in ("zone_type","b_is_team_spawn_list","b_snap_to_floor","b_use_custom_camera_transform"):
        try: row+=" %s=%s"%(p,a.get_editor_property(p))
        except Exception: pass
    try:
        cl=a.get_editor_property("camera_location")
        row+=" camloc=%s"%cl.translation
    except Exception: pass
    # actual camera component world pose
    for c in a.get_components_by_class(unreal.CameraComponent):
        wt=c.get_world_transform() if hasattr(c,"get_world_transform") else None
        try:
            wl=c.get_world_location(); wr=c.get_world_rotation()
            row+=" CAMWORLD=(%.0f,%.0f,%.0f) yaw=%.1f pitch=%.1f"%(wl.x,wl.y,wl.z,wr.yaw,wr.pitch)
        except Exception:
            t=c.get_editor_property("relative_location"); row+=" camrel=(%.0f,%.0f,%.0f)"%(t.x,t.y,t.z)
    m(row)
m("done")
