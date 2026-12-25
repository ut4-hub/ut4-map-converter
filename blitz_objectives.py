"""Flag Run objectives of a map, read from the source dump BY CLASS (pure Python; `python3 test_blitz_objectives.py`).

The dump (`<Map>-actors.json`, a list of exports) names an actor's class in `ClassPath`
(".../UTBlitzFlagSpawner.UTBlitzFlagSpawner_C") or, for older dumps, in `Type`.  The actor's NAME is the author's:
24 of the first 50 Flag Run sources call their spawner `UTRedFlagBase_N` and their delivery point `UTBlueFlagBase_N`,
so a lookup by name misses them (that put their objectives at another map's coordinates).

  objectives(exports) -> {"spawner": [obj...], "delivery": [obj...]},  obj = {"name", "class", "loc": (x,y,z),
                          "rot": (pitch,yaw,roll), "team": int or None}
  plan(truth, live, tol) -> (keep, spawn, remove)   live = [{"id", "kind", "loc"}]
"""
KINDS = (("spawner", "BlitzFlagSpawner"), ("delivery", "BlitzDeliveryPoint"))
DEFAULT_TEAM = {"spawner": 0, "delivery": 1}


def class_of(e):
    for k in ("ClassPath", "Class", "Type"):
        v = e.get(k)
        if isinstance(v, dict):
            v = v.get("ObjectPath") or v.get("ObjectName")
        if isinstance(v, str) and v and v != "UObject":
            return v.rsplit(".", 1)[-1].rsplit("/", 1)[-1].strip("'\"")
    return ""


def kind_of_class(cn):
    for kind, sub in KINDS:
        if sub in (cn or ""):
            return kind
    return None


def _resolve(exports, ref):
    if not isinstance(ref, dict):
        return None
    p = ref.get("ObjectPath", "") or ""
    if "." in p:
        try:
            i = int(p.rsplit(".", 1)[1])
        except ValueError:
            return None
        if 0 <= i < len(exports) and isinstance(exports[i], dict):
            return exports[i]
    return None


def objectives(exports):
    out = {k: [] for k, _ in KINDS}
    for e in exports:
        if not isinstance(e, dict) or e.get("Outer") not in (None, "PersistentLevel"):
            continue
        kind = kind_of_class(class_of(e))
        if kind is None:
            continue
        props = e.get("Properties") or {}
        rc = _resolve(exports, props.get("RootComponent"))
        rp = (rc.get("Properties") if rc else None) or {}
        L = rp.get("RelativeLocation")
        if not isinstance(L, dict):
            continue                      # no transform in the dump: not usable as ground truth
        R = rp.get("RelativeRotation") or {}
        team = props.get("TeamNum")
        out[kind].append({"name": str(e.get("Name", "")), "class": class_of(e),
                          "loc": (float(L.get("X", 0.0)), float(L.get("Y", 0.0)), float(L.get("Z", 0.0))),
                          "rot": (float(R.get("Pitch", 0.0)), float(R.get("Yaw", 0.0)), float(R.get("Roll", 0.0))),
                          "team": int(team) if isinstance(team, (int, float)) else None})
    return out


def dist(a, b):
    return abs(a[0] - b[0]) + abs(a[1] - b[1]) + abs(a[2] - b[2])


def plan(truth, live, tol=1.5, ztol=64.0):
    """Match live objective actors to the dump's, per kind, nearest first.  A live actor IS the source's when it is within
    tol in XY (the tolerance faithful_restore uses to recognise an actor as already there) and within ztol in Z: the
    later floor-snap leg (snap_gameplay_actors.py, "floor-snap ... was buried below floor") lifts a restored objective
    by 12-21 uu, and such an actor must be kept, not replaced, when this leg runs on an already built map.
    -> keep [(truth_obj, live_id)], spawn [(kind, truth_obj)], remove [live_id] (objective actors that are at no source
    position, or a second actor at a source position that already has its one)."""
    keep, spawn, used = [], [], set()
    for kind, _ in KINDS:
        for t in truth.get(kind, []):
            best = None
            for a in live:
                if a["kind"] != kind or a["id"] in used:
                    continue
                dxy = abs(a["loc"][0] - t["loc"][0]) + abs(a["loc"][1] - t["loc"][1]); dz = abs(a["loc"][2] - t["loc"][2])
                if dxy <= tol and dz <= ztol and (best is None or dxy + dz < best[0]):
                    best = (dxy + dz, a["id"])
            if best:
                used.add(best[1]); keep.append((t, best[1]))
            else:
                spawn.append((kind, t))
    remove = [a["id"] for a in live if a["id"] not in used]
    return keep, spawn, remove


def verdict(truth, n_live_after):
    """-> (ok, text) for the OBJECTIVE-CHECK line.  n_live_after = {"spawner": n, "delivery": n} in the saved map."""
    ns, nd = len(truth["spawner"]), len(truth["delivery"])
    if ns == 0 or nd == 0:
        return False, "source dump has spawner=%d delivery=%d with a transform (looked up by class): nothing to place them from" % (ns, nd)
    if n_live_after.get("spawner") != ns or n_live_after.get("delivery") != nd:
        return False, "map has spawner=%s delivery=%s, source has spawner=%d delivery=%d" % (
            n_live_after.get("spawner"), n_live_after.get("delivery"), ns, nd)
    return True, "spawner=%d delivery=%d from=source" % (ns, nd) + (
        "" if (ns, nd) == (1, 1) else " (as authored: the source itself has %d spawner(s) and %d delivery point(s))" % (ns, nd))
