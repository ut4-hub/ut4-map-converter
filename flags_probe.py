import unreal, os
SF = os.environ.get("MAPPORT_STATUS", "/mnt/vms/work-mapport/flags_status.txt")
def mark(s):
    with open(SF,"a") as f: f.write(str(s)+"\n"); f.flush()
    unreal.log("FLAGS: "+str(s))
open(SF,"w").close()
pkg = "/Game/RecoveredMaps/FR-Morbias"
ar = unreal.AssetRegistryHelpers.get_asset_registry()
ad = ar.get_asset_by_object_path(pkg + ".FR-Morbias")
mark("asset_data valid=%s" % (ad is not None and ad.is_valid()))
# load package and read flags off the UPackage
world = unreal.EditorLoadingAndSavingUtils.load_map(pkg)
pkgobj = world.get_outermost()
mark("package=%s" % pkgobj.get_name())
# try several ways to read flags
for attr in ["package_flags", "get_package_flags"]:
    try:
        val = getattr(pkgobj, attr)
        v = val() if callable(val) else val
        mark("%s = 0x%08X (FilterEditorOnly=%s)" % (attr, v, bool(v & 0x80000000)))
    except Exception as e:
        mark("%s n/a: %r" % (attr, e))
# authoritative: does the package have editor-only data? cooked packages return True for is_filter_editor_only
try:
    mark("has_any_flags FilterEditorOnly=%s" % pkgobj.has_any_package_flags(unreal.PackageFlags.PKG_FILTER_EDITOR_ONLY))
except Exception as e:
    mark("has_any_package_flags n/a: %r" % e)
mark("done")
