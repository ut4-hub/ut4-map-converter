import unreal, os
SF = os.environ.get("MAPPORT_STATUS", "/mnt/vms/work-mapport/iscooked_status.txt")
def mark(s):
    with open(SF,"a") as f: f.write(str(s)+"\n"); f.flush()
open(SF,"w").close()
ar = unreal.AssetRegistryHelpers.get_asset_registry()
ar.scan_paths_synchronous(["/Game/RecoveredMaps"], force_rescan=True)
ad = ar.get_asset_by_object_path("/Game/RecoveredMaps/FR-Morbias.FR-Morbias")
v = ad.is_cooked
mark("recovered FR-Morbias  is_cooked = %s" % (v() if callable(v) else v))
# sanity: a known-uncooked stock map from project content
ar.scan_paths_synchronous(["/Game/StarterContent/Maps"], force_rescan=True)
sd = ar.get_asset_by_object_path("/Game/StarterContent/Maps/StarterMap.StarterMap")
if sd and sd.is_valid():
    sv = sd.is_cooked
    mark("stock StarterMap        is_cooked = %s" % (sv() if callable(sv) else sv))
mark("done")
