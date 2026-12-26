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
        `VOLUME-PROPS-CHECK OK|FAIL volumes=.. with_author_props=.. props=.. differ_before=.. set=.. still_different=.. unreadable=..`
        (volume_props.py: the author's gameplay properties from the dump - pain, entry pain, damage type, interval, water, priority,
         terminal velocity, fluid friction, team and spawn-protection flags - compared with every volume and set where they differ)
"""
import unreal, os, collections, json, time, re
import sys as _sys
_f = globals().get('__file__') or ''
for _p in (os.path.dirname(os.path.abspath(_f)) if _f else '', os.environ.get('MAPPORT_SCRIPTS') or os.environ.get('MAPPORT_WORK', ''),
           os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(_f)))) if _f else ''):
    if _p and _p not in _sys.path: _sys.path.append(_p)
import ue_compat as ue
import bv_tops
import volume_props as vp
import volume_priority as vpri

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
# ---- the author's gameplay properties (volume_props.py): compare every volume with the dump, set what differs, verify -----------
def _cur(a, key):
    for pn in vp.py_names(key):
        try:
            v = a.get_editor_property(pn)
        except Exception:
            continue
        if isinstance(v, (bool, int, float, str)): return pn, v
        if isinstance(v, unreal.Vector2D) or isinstance(v, unreal.Vector): return pn, {"X": v.x, "Y": v.y, **({"Z": v.z} if hasattr(v, "z") else {})}
        try: return pn, ({"ObjectName": "Class'%s'" % v.get_name()} if hasattr(v, "get_name") else str(v))
        except Exception: return pn, str(v)
    return None, None
def _set(a, pn, key, w, cur):
    try:
        if isinstance(w, bool) or isinstance(w, (int, float)):
            a.set_editor_property(pn, bool(w) if isinstance(w, bool) else (type(cur)(w) if isinstance(cur, (int, float)) and not isinstance(cur, bool) else w)); return True
        if isinstance(w, dict) and "ObjectName" in w:
            cp = vp.class_path(w); cls = None
            if not cp.startswith("/Game/") or unreal.EditorAssetLibrary.does_asset_exist(cp.split(".")[0]): cls = unreal.load_class(None, cp)
            if cls is None:
                if key == "DamageType": vp.NOCLASS.append("%s.%s %s" % (a.get_actor_label(), key, cp))
                return False
            a.set_editor_property(pn, cls); return True
        if isinstance(w, dict) and "X" in w:
            a.set_editor_property(pn, unreal.Vector2D(w.get("X", 0.0), w.get("Y", 0.0)) if "Z" not in w else unreal.Vector(w["X"], w["Y"], w["Z"])); return True
        if isinstance(w, str):
            e = type(a.get_editor_property(pn)); nm = vp.norm(w)
            for cand in (re.sub(r"(?<=[a-z0-9])(?=[A-Z])", "_", nm).upper(), nm.upper()):
                if hasattr(e, cand): a.set_editor_property(pn, getattr(e, cand)); return True
    except Exception as ex:
        m("  WARN set %s on %s failed: %r" % (pn, a.get_actor_label(), ex))
    return False
def props_pass(dump_entries, actors_, set_values):
    stats = {"with": 0, "props": 0, "before": 0, "set": 0}
    still, unread = [], []
    have = set()
    for a in actors_:
        lab = a.get_actor_label(); have.add(lab); have.add(lab.replace("Recon_Vol_", "", 1))
    stats["missing"] = [n for n, e in dump_entries.items() if vp.wanted(e) and n not in have]
    for a in actors_:
        lab = a.get_actor_label()
        e = dump_entries.get(lab) or dump_entries.get(lab.replace("Recon_Vol_", "", 1))
        if not e: continue
        want = vp.wanted(e)
        if not want: continue
        stats["with"] += 1; stats["props"] += len(want)
        got, pns = {}, {}
        for k in want:
            pn, v = _cur(a, k)
            if pn is not None: got[k] = v; pns[k] = pn
        diff, un = vp.compare(want, got)
        unread += ["%s.%s" % (lab, k) for k in un]
        stats["before"] += len(diff)
        for k, w, g in diff:
            if set_values and _set(a, pns[k], k, w, g): stats["set"] += 1
            if any(x.startswith("%s.%s " % (lab, k)) for x in vp.NOCLASS): continue
            if set_values:
                pn2, v2 = _cur(a, k)
                if vp.compare({k: w}, {k: v2})[0]: still.append("%s.%s want %s have %s" % (lab, k, vp.norm(w), vp.norm(v2)))
            else:
                still.append("%s.%s want %s have %s" % (lab, k, vp.norm(w), vp.norm(g)))
    return stats, still, unread
try:
    _dump = json.load(open(os.environ["MAPPORT_JSON"], encoding="utf-8"))
    _ent = {e["Name"]: e for e in _dump if e.get("Outer") == "PersistentLevel" and e.get("Type") in vp.PROPS}
except Exception as ex:
    _ent = {}; m(vp.skipped("no dump (%r)" % ex))
if _ent:
    _st, _still, _un = props_pass(_ent, vols, MODE != "probe")
    if _st["set"]:
        changed = True
        saved = ue.save_map(world, PKG); m("save_map after the property set ok=%s" % saved)
        world = ue.load_map(PKG)
        vols = [a for a in ue.actors().get_all_level_actors() if isinstance(a, unreal.Volume)]
        _st2, _still, _un = props_pass(_ent, vols, False)         # what the saved package holds is what the cook sees
        _st["missing"] = _st2["missing"]
    m(vp.verdict(len(vols), _st["with"], _st["props"], _st["before"], _st["set"], _still, _un, _st["missing"]))
    for s_ in _still[:20]: m("  VOLUME-PROP-DIFF " + s_)
    for s_ in _un[:10]: m("  VOLUME-PROP-UNREADABLE " + s_)
    for s_ in sorted(set(vp.NOCLASS))[:10]: m("  VOLUME-PROP-vp.NOCLASS %s (only in the author's pak: the class default stays, damage unchanged)" % s_)

# ---- priority of a team volume over an author kill slab (volume_priority.py) ----------------------------------------------------
# Two overlapping physics volumes of EQUAL priority: the pawn is in the first one of the overlap result, so a start inside both a kill slab
# and a UTGameVolume lives or dies by an undefined order (FR-BrokenStreet: 19 of 19 bot deaths).  The game volume gets kill priority + 1.
try:
    _pl = vpri.plan(_dump) if "_dump" in globals() else []
    _by = {}
    for a in ue.actors().get_all_level_actors():
        if isinstance(a, unreal.Volume):
            try: _by[a.get_actor_label()] = a
            except Exception: pass
    _done = 0
    for c in _pl:
        m(vpri.line(c))
        a = _by.get(c["volume"])
        if a is None: continue
        try:
            if MODE != "probe" and int(a.get_editor_property("priority")) != c["new"]:
                a.set_editor_property("priority", c["new"]); changed = True
            if int(a.get_editor_property("priority")) == c["new"] or MODE == "probe": _done += 1
        except Exception as ex:
            m("  VOLUME-PRIORITY set failed for %s: %r" % (c["volume"], ex))
    if _pl and MODE != "probe":
        saved = ue.save_map(world, PKG); m("save_map after the priority set ok=%s" % saved)
    m("VOLUME-PRIORITY-CHECK %s planned=%d set=%d" % ("OK" if _done == len(_pl) else "FAIL", len(_pl), _done))
except Exception as ex:
    m("VOLUME-PRIORITY-CHECK INFO not run: %r" % ex)

# ---- body EXTENT: a body must not reach outside the bounds of its authored hulls (bv_tops.extent_probes) --------------------------
# FR-SteakIsland BlockingVolume_6 got a body that reached 20000 uu (overlapping polygons of a dome and a sliver in one brush): a flat top
# over the island and a plane through it, bots stood inside it.  A kill or pain volume grown like that would be worse.  A small sphere
# at 14 points just outside the authored bounds must not overlap the volume itself.
grown = []
try:
    _px = bv_tops.extent_probes(_dump) if "_dump" in globals() else []
    _by_label = {}
    for a in ue.actors().get_all_level_actors():
        if isinstance(a, unreal.Volume):
            try: _by_label[a.get_actor_label()] = a
            except Exception: pass
    _label_of = {a.get_path_name(): lab for lab, a in _by_label.items()}
    for pr in _px:
        if pr["name"] not in _by_label: continue
        far = 0.0
        for (x, y, z) in pr["points"]:
            got = unreal.SystemLibrary.sphere_overlap_actors(world, unreal.Vector(x, y, z), 6.0, OBJ, unreal.Volume, [])
            if isinstance(got, tuple): got = got[-1]
            if any(_label_of.get(g.get_path_name()) == pr["name"] for g in (got or [])):
                far = max(far, max(max(pr["lo"][i] - (x, y, z)[i], (x, y, z)[i] - pr["hi"][i]) for i in range(3)))
        if far > 0.0:
            grown.append("%s(%s) body reaches %.0f uu outside its authored hull bounds" % (pr["name"], pr["cls"], far))
    m("VOLUME-EXTENT-CHECK %s volumes=%d probed=%d grown=%d%s" % ("FAIL" if grown else "OK", len(vols), len(_px), len(grown), (": " + "; ".join(grown[:10])) if grown else ""))
except Exception as ex:
    m("VOLUME-EXTENT-CHECK INFO not run: %r" % ex)

final = res.get("after_reload", res["before"])
verdict = "INFO" if not smp else ("OK" if final == len(smp) else "FAIL")
m("VOLUME-BODIES %s mode=%s volumes=%d samples=%d %s saved=%s t=%.0fs" % (
    verdict, MODE, len(vols), len(smp), " ".join("%s=%d" % kv for kv in res.items()), saved, time.time() - T0))
m("done")
