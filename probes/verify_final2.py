import unreal, collections
import sys as _sys, os as _os
_f = globals().get('__file__') or ''
for _p in (_os.environ.get('MAPPORT_SCRIPTS') or _os.environ.get('MAPPORT_WORK', ''), _os.path.dirname(_os.path.abspath(_f)) if _f else '', _os.path.dirname(_os.path.dirname(_os.path.abspath(_f))) if _f else ''):
    if _p and _p not in _sys.path: _sys.path.insert(0, _p)
import ue_compat as ue
SF = (__import__("os").environ.get("MAPPORT_WORK") or "/path/to/work-mapport") + "/verify_final2.txt"
open(SF, "w").close()
def m(s):
    with open(SF, "a") as f:
        f.write(str(s) + "\n"); f.flush()
    unreal.log("VF2: " + str(s))

PKG = "/Game/RecoveredMaps/FR-Morbias"
ar = unreal.AssetRegistryHelpers.get_asset_registry()
ar.scan_paths_synchronous(["/Game/RecoveredMaps"], force_rescan=True)
ad = ar.get_asset_by_object_path(PKG + ".FR-Morbias")
v = ad.is_cooked
m("umap is_cooked = %s" % (v() if callable(v) else v))

ue.load_map(PKG)
actors = ue.actors().get_all_level_actors()
m("total actors=%d classes=%s" % (len(actors), dict(collections.Counter(a.get_class().get_name() for a in actors))))

MOV = unreal.ComponentMobility.MOVABLE
mob_counts = collections.Counter()
light_actor_count = 0
for a in actors:
    comps = a.get_components_by_class(unreal.LightComponentBase)
    if not comps:
        continue
    light_actor_count += 1
    for c in comps:
        mb = c.get_editor_property("mobility")
        mob_counts[str(mb)] += 1
m("light actors=%d  light-component mobility breakdown=%s" % (light_actor_count, dict(mob_counts)))
movable = mob_counts.get(str(MOV), 0)
total_lc = sum(mob_counts.values())
m("MOVABLE light components = %d / %d" % (movable, total_lc))

nb = [a.get_actor_label() for a in actors if a.get_class().get_name() == "NavMeshBoundsVolume"]
m("NavMeshBoundsVolume actors = %s" % nb)
m("done")
