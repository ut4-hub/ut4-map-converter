"""rebuild_volumes.py - give every brush volume of the map its collision body, and measure that it has one.

A volume imported as T3D by faithful_restore.py ("MAP IMPORTADD") gets its brush polygons and nothing else: the
T3D object import prepares brushes but leaves out volumes (EditorObject.cpp: `IsChildOf<ABrush>() &&
!IsChildOf<AVolume>()` before FBSPOps::csgPrepMovingBrush), so the brush model has no BSP nodes and the
component no BrushBodySetup.  In the cooked client such a volume has no body: a BlockingVolume does not block
(a pawn dropped onto its top face falls through), no other volume can be hit or overlapped.

Two editor commands exist:
  REBUILDVOLUMES  UBrushComponent::BuildSimpleBrushCollision on every AVolume.  It converts the brush MODEL's BSP
                  nodes into hulls (UBodySetup::CreateFromModel needs Nodes > 0): on a model without nodes it
                  leaves an empty body setup.
  MAP REBUILD     csgRebuild: FBSPOps::csgPrepMovingBrush on every non-static brush of the level (AVolume is
                  never static) = BSP nodes from the polygons, then BuildSimpleBrushCollision.

The leg measures instead of assuming: PROBE = for flat top faces of the dump's pawn-blocking BlockingVolumes
(bv_tops.py) a small sphere just under the top face must overlap the body of that very volume.

env: MAPPORT_OUTPKG, MAPPORT_JSON, MAPPORT_STATUS
     MAPPORT_VOLUMES_MODE = staged (default: probe, REBUILDVOLUMES, probe, and MAP REBUILD + probe only when volumes
                            are still without a body) | maprebuild | rebuildvolumes | probe (read-only)
Status: `VOLUME-BODIES OK|FAIL|INFO mode=... samples=N before=a after_rebuildvolumes=b after_maprebuild=c saved=..`
"""
import unreal, os, collections, json, time
import sys as _sys
_f = globals().get('__file__') or ''
for _p in (os.path.dirname(os.path.abspath(_f)) if _f else '', os.environ.get('MAPPORT_WORK', ''),
           os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(_f)))) if _f else ''):
    if _p and _p not in _sys.path: _sys.path.append(_p)
import ue_compat as ue
import bv_tops

PKG = os.environ["MAPPORT_OUTPKG"]
SF = os.environ["MAPPORT_STATUS"]
MODE = os.environ.get("MAPPORT_VOLUMES_MODE", "staged").lower()
open(SF, "w").close()
T0 = time.time()
def m(s):
    open(SF, "a").write(str(s) + "\n"); unreal.log("REBUILDVOLS: " + str(s))

smp = []
try:
    smp = bv_tops.samples(json.load(open(os.environ["MAPPORT_JSON"], encoding="utf-8")), 60)["samples"]
except Exception as ex:
    m("no samples from the dump: %r" % ex)

world = ue.load_map(PKG)
vols = [a for a in ue.actors().get_all_level_actors() if isinstance(a, unreal.Volume)]
by = collections.Counter(a.get_class().get_name() for a in vols)
m("volumes=%d by_class=%s" % (len(vols), dict(sorted(by.items()))))
label_of = {}
for a in vols:
    try: label_of[a.get_path_name()] = a.get_actor_label()
    except Exception: pass
have = set(label_of.values())
smp = [s for s in smp if s["name"] in have]
OBJ = []
for _i in range(1, 33):
    _v = getattr(unreal.ObjectTypeQuery, "OBJECT_TYPE_QUERY%d" % _i, None)
    if isinstance(_v, unreal.ObjectTypeQuery):
        OBJ.append(_v)

def probe(tag):
    """how many sampled volumes have a body under their top face"""
    hit, miss = 0, []
    for s in smp:
        got = None
        try:
            got = unreal.SystemLibrary.sphere_overlap_actors(world, unreal.Vector(s["x"], s["y"], s["top"] - 12.0), 6.0, OBJ, unreal.Volume, [])
        except Exception as ex:
            m("probe error: %r" % ex); return -1
        if isinstance(got, tuple):
            got = got[-1]
        if any(label_of.get(a.get_path_name()) == s["name"] for a in (got or [])):
            hit += 1
        else:
            miss.append(s["name"])
    m("PROBE %s: %d of %d sampled blocking volumes have a body%s (t=%.0fs)" % (
        tag, hit, len(smp), (" missing: " + ", ".join(miss[:10])) if miss else "", time.time() - T0))
    return hit

res = {"before": probe("before")}
changed = False
if res["before"] < 0 and MODE != "probe":
    m("the probe does not work in this editor: nothing changed")
    MODE = "probe-error"
if MODE in ("staged", "rebuildvolumes") and vols:
    unreal.SystemLibrary.execute_console_command(world, "REBUILDVOLUMES")
    changed = True
    res["after_rebuildvolumes"] = probe("after REBUILDVOLUMES")
if vols and (MODE == "maprebuild" or (MODE == "staged" and res.get("after_rebuildvolumes", 0) < len(smp))):
    unreal.SystemLibrary.execute_console_command(world, "MAP REBUILD")
    changed = True
    res["after_maprebuild"] = probe("after MAP REBUILD")
saved = "-"
if changed:
    saved = ue.save_map(world, PKG)
    m("save_map ok=%s" % saved)
    # what the saved package holds is what the cook sees: load it again and probe
    world = ue.load_map(PKG)
    vols = [a for a in ue.actors().get_all_level_actors() if isinstance(a, unreal.Volume)]
    label_of = {}
    for a in vols:
        try: label_of[a.get_path_name()] = a.get_actor_label()
        except Exception: pass
    res["after_reload"] = probe("after save + reload")
final = res.get("after_reload", res["before"])
verdict = "INFO" if not smp else ("OK" if final == len(smp) else "FAIL")
m("VOLUME-BODIES %s mode=%s volumes=%d samples=%d %s saved=%s t=%.0fs" % (
    verdict, MODE, len(vols), len(smp), " ".join("%s=%d" % kv for kv in res.items()), saved, time.time() - T0))
m("done")
