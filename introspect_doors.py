import unreal, os, traceback
OUT="/mnt/vms/work-mapport/introspect_doors_out.txt"
open(OUT,"w").close()
def L(s):
    with open(OUT,"a") as f: f.write(str(s)+"\n"); f.flush()

try:
    # enum members
    for enp in ["/Game/RestrictedAssets/Environments/ShellResources/Blueprints/E_TeamDeco.E_TeamDeco"]:
        en = unreal.load_object(None, enp)
        L("ENUM %s loaded=%s"%(enp, en is not None))
    def dump_cdo(bp_path, label, props):
        cls = unreal.EditorAssetLibrary.load_blueprint_class(bp_path)
        L("CDO %s cls=%s"%(label, cls.get_name() if cls else None))
        if not cls: return
        cdo = unreal.get_default_object(cls)
        for p in props:
            try:
                v=cdo.get_editor_property(p)
                L("  %s.%s = %r (%s)"%(label,p, v, type(v).__name__))
            except Exception: pass
    DP=["my_team","team","team_num","starts_game_locked","open_once_only","rally_point_controlled","always_open_from_inside","permissions_enabled","overlap_size","door_open_position"]
    dump_cdo("/Game/RestrictedAssets/Blueprints/Doors/BP_TeamDoor","BP_TeamDoor",DP)
    dump_cdo("/Game/RestrictedAssets/Blueprints/FlagRunBPs/BP_RallyPoint","BP_RallyPoint",["team_num","my_team","door","rally_door","controlled_door"])

    def introspect_map(umap, fields):
        w = unreal.EditorLoadingAndSavingUtils.load_map(umap)
        eas = unreal.get_editor_subsystem(unreal.EditorActorSubsystem)
        L("### MAP %s"%umap)
        for a in eas.get_all_level_actors():
            cn = a.get_class().get_name()
            if cn not in ("BP_TeamDoor_C","BP_RallyPoint_C"): continue
            vals={}
            for f in fields:
                try: vals[f]=repr(a.get_editor_property(f))
                except Exception: pass
            loc=a.get_actor_location()
            L("  %s [%s] (%.0f,%.0f,%.0f) %s"%(a.get_actor_label(), cn, loc.x,loc.y,loc.z, vals))
    F=DP+["team_num"]
    introspect_map("/Game/RestrictedAssets/Maps/WIP/FR-Fort", F)
    introspect_map("/Game/RestrictedAssets/Maps/WIP/FR-MeltDown", F)
    introspect_map("/Game/RecoveredMaps/FR-Morbias", F)
    L("DONE")
except Exception:
    L("EXC "+traceback.format_exc())
