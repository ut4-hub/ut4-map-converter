import unreal, json
import sys as _sys, os as _os
_f = globals().get('__file__') or ''
for _p in (_os.environ.get('MAPPORT_SCRIPTS') or _os.environ.get('MAPPORT_WORK', ''), _os.path.dirname(_os.path.abspath(_f)) if _f else '', _os.path.dirname(_os.path.dirname(_os.path.abspath(_f))) if _f else ''):
    if _p and _p not in _sys.path: _sys.path.insert(0, _p)
import ue_compat as ue
SF = (__import__("os").environ.get("MAPPORT_WORK") or "/path/to/work-mapport") + "/verify2.txt"
open(SF, "w").close()
def m(s):
    with open(SF, "a") as f:
        f.write(str(s) + "\n"); f.flush()
    unreal.log("VERIFY2: " + str(s))

PKG = "/Game/RecoveredMaps/FR-Morbias"
JSON_IN = (__import__("os").environ.get("MAPPORT_WORK") or "/path/to/work-mapport") + "/FR-Morbias-actors.json"

# is_cooked via AssetRegistry
ar = unreal.AssetRegistryHelpers.get_asset_registry()
ar.scan_paths_synchronous(["/Game/RecoveredMaps"], force_rescan=True)
ad = ar.get_asset_by_object_path(PKG + ".FR-Morbias")
v = ad.is_cooked
m("umap is_cooked = %s" % (v() if callable(v) else v))

# load map and enumerate actors
ue.load_map(PKG)
eas = ue.actors()
actors = eas.get_all_level_actors()
m("total level actors = %d" % len(actors))
import collections
bycls = collections.Counter(a.get_class().get_name() for a in actors)
for c, n in bycls.most_common():
    m("  %-28s %d" % (c, n))

# find collision actors + report their mesh triangle/collision info
coll = [a for a in actors if a.get_actor_label().startswith("COLLISION_")]
m("collision actors found = %d" % len(coll))
for a in coll:
    smc = a.static_mesh_component
    sm = smc.get_static_mesh()
    bs = sm.get_editor_property("body_setup")
    ctf = bs.get_editor_property("collision_trace_flag") if bs else None
    try:
        ntri = sm.get_num_triangles(0)
    except Exception:
        ntri = "n/a"
    m("  %-28s mesh=%s tris=%s trace_flag=%s bounds_ext=%s"
      % (a.get_actor_label(), sm.get_name(), ntri, ctf, sm.get_bounds().box_extent))

# downward line traces from player starts -> prove a floor blocks
world = ue.editor_world()
exports = json.load(open(JSON_IN))
starts = [e for e in exports if "PlayerStart" in e.get("Type", "")]
def loc_of(e):
    pr = e.get("Properties", {}) or {}
    # capsule component holds RelativeLocation
    for c in exports:
        o = c.get("Outer")
        if o == e.get("Name") and c.get("Type") == "CapsuleComponent":
            rl = (c.get("Properties", {}) or {}).get("RelativeLocation") or {}
            return (float(rl.get("X", 0)), float(rl.get("Y", 0)), float(rl.get("Z", 0)))
    return None
hits = 0
tested = 0
for e in starts[:8]:
    L = loc_of(e)
    if not L:
        continue
    tested += 1
    start = unreal.Vector(L[0], L[1], L[2] + 200.0)
    end = unreal.Vector(L[0], L[1], L[2] - 400.0)
    hit = unreal.SystemLibrary.line_trace_single(
        world, start, end, unreal.TraceTypeQuery.TRACE_TYPE_QUERY1,
        False, [], unreal.DrawDebugTrace.NONE, True)
    if hit:
        hits += 1
        m("  trace %-20s HIT z=%.1f actor=%s" % (e.get("Name"), hit.impact_point.z, hit.get_editor_property("hit_actor")))
    else:
        m("  trace %-20s MISS (start z=%.1f)" % (e.get("Name"), L[2] + 200))
m("TRACE RESULT: %d/%d player-start down-traces hit a surface" % (hits, tested))
m("done")
