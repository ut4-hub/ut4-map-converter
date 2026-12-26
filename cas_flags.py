"""cas_flags.py - complex-only meshes need allow_cpu_access (check, and repair without a rebuild).

A mesh whose only collision is its render triangles (complex-as-simple, no simple shape) and that lacks allow_cpu_access gives
Recast no walkable surface (FR-SteakIsland: 2 of 13 starts on the nav mesh; allow_cpu_access set in memory, same level and path
step: 13 of 13; double_sided_geometry alone: still 2 of 13) and is suspected of passing pawns in the cooked client (FR-BrokenStreet Tentacle2_N).  The flag touches no UVs
and no lightmap data.

Mode (env MAPPORT_CASFLAGS):  check (default: counts, writes nothing)  |  fix (sets the flag on every such mesh the converter
built - ue_compat.converter_built - and saves it; a stock mesh of the shared tree is never written and is reported).
Prints  CAS-FLAGS-CHECK OK|FAIL n of m complex-only meshes of the level lack the flags (owned a, stock b)  and one
CAS-FLAGS <mesh> <owned|stock> line per mesh.   env: MAPPORT_OUTPKG  MAPPORT_STATUS  MAPPORT_CASFLAGS"""
import os, sys
import unreal
_f = globals().get("__file__") or ""
for _p in (os.environ.get("MAPPORT_SCRIPTS") or os.environ.get("MAPPORT_WORK", ""), os.path.dirname(os.path.abspath(_f)) if _f else ""):
    if _p and _p not in sys.path: sys.path.insert(0, _p)
import ue_compat as ue

SF = os.environ.get("MAPPORT_STATUS", "")
FIX = os.environ.get("MAPPORT_CASFLAGS", "check") == "fix"
def m(s):
    unreal.log(s)
    if SF:
        with open(SF, "a") as f: f.write(str(s) + "\n")

ue.load_map(os.environ["MAPPORT_OUTPKG"])
seen = {}
for a in ue.actors().get_all_level_actors():
    for c in a.get_components_by_class(unreal.StaticMeshComponent):
        try: sm = c.get_editor_property("static_mesh")
        except Exception: sm = None
        if sm is not None and sm.get_path_name() not in seen: seen[sm.get_path_name()] = sm
bad = []
for path, sm in sorted(seen.items()):
    if ue.mesh_cas_unreadable(sm): bad.append((path.split(".")[0], sm))
owned = fixed = 0
for pkg, sm in bad:
    own = ue.converter_built(pkg, sm)
    owned += bool(own)
    if own and FIX and ue.set_cas_readable(sm):
        ue.assets.save_asset(pkg); fixed += 1
    m("CAS-FLAGS %s %s" % (pkg, "owned" if own else "stock"))
left = [pkg for pkg, sm in bad if ue.mesh_cas_unreadable(sm)]
# only meshes the converter owns can fail the map (it can repair those); stock meshes are a WARN line, NAV-CHECK judges what they mean for the paths
left_owned = [pkg for pkg, sm in bad if ue.converter_built(pkg, sm) and ue.mesh_cas_unreadable(sm)]
if len(left) > len(left_owned): m("CAS-FLAGS-WARN %d stock meshes stay without allow_cpu_access" % (len(left) - len(left_owned)))
m("CAS-FLAGS-CHECK %s %d of %d complex-only meshes of the level lack allow_cpu_access (owned %d, stock %d)%s" % (
    "FAIL" if left_owned else "OK", len(left), len(seen), owned, len(bad) - owned, "; fixed %d" % fixed if FIX else ""))
m("done")
