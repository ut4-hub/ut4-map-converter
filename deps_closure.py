"""Compute the recursive /Game package dependency closure of a map (editor
AssetRegistry). Output: one package path per line. The pak step ships every
closure package whose cooked files are NOT in the shipped base pak."""
import unreal, os
PKG = os.environ.get("MAPPORT_OUTPKG", "/Game/RecoveredMaps/FR-Morbias")
OUT = os.environ.get("MAPPORT_CLOSURE_OUT", "/mnt/vms/work-mapport/FR-Morbias-closure.txt")
SF = os.environ.get("MAPPORT_STATUS", "/mnt/vms/work-mapport/deps_closure_status.txt")
open(SF, "w").close()
def m(s):
    with open(SF, "a") as f: f.write(str(s)+"\n"); f.flush()
    unreal.log("CLOSURE: " + str(s))
ar = unreal.AssetRegistryHelpers.get_asset_registry()
ar.wait_for_completion()
opts = unreal.AssetRegistryDependencyOptions(include_soft_package_references=True,
                                             include_hard_package_references=True)
seen = set()
frontier = [PKG]
while frontier:
    cur = frontier.pop()
    if cur in seen:
        continue
    seen.add(cur)
    deps = ar.get_dependencies(cur, opts) or []
    for d in deps:
        d = str(d)
        if d.startswith(("/Game/", "/Engine/")) and d not in seen:
            frontier.append(d)
m("closure size=%d" % len(seen))
with open(OUT, "w") as f:
    for p in sorted(seen):
        f.write(p + "\n")
m("wrote %s" % OUT)
m("done")
