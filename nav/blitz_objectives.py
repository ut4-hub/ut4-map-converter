"""Flag Run objectives of a map, read from the source dump BY CLASS (pure Python; `python3 test_blitz_objectives.py`).

The dump (`<Map>-actors.json`, a list of exports) names an actor's class in `ClassPath`
(".../UTBlitzFlagSpawner.UTBlitzFlagSpawner_C") or, for older dumps, in `Type`.  The actor's NAME is the author's:
24 of the first 50 Flag Run sources call their spawner `UTRedFlagBase_N` and their delivery point `UTBlueFlagBase_N`,
so a lookup by name misses them (that put their objectives at another map's coordinates).

  objectives(exports) -> {"spawner": [obj...], "delivery": [obj...]},  obj = {"name", "class", "loc": (x,y,z),
                          "rot": (pitch,yaw,roll), "team": int or None}
  plan(truth, live, tol) -> (keep, spawn, remove)   live = [{"id", "kind", "loc"}]

Other game types (the objective checks must not report Flag Run findings on them):
  game_type(map_name, gametype=None) -> "FR" | "CTF" | "OTHER"   (mapsrc/record gametype when given, else the name prefix)
  flag_bases(exports) -> {"red": [obj...], "blue": [obj...]}      CTF flag bases of the dump, by class (BP_CTFFlagBase: and TeamNum)
  ctf_verdict(n_src, n_live, on_nav) -> (ok, text)                 "red=1 blue=1 on_nav=2/2"
  `python3 blitz_objectives.py type <Map> [<gametype>]` prints FR | CTF | OTHER (rebake.sh).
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


def game_type(map_name, gametype=None):
    """Which objective rules apply.  gametype = the mapsrc map.json / manifest value ("FlagRun", "CTF", "FR", "ICTF", ...);
    without one the map-name prefix decides (FR-* Flag Run, CTF-* CTF)."""
    g = (gametype or "").strip().upper().replace(" ", "")
    if not g:
        g = map_name.split("-", 1)[0].strip().upper() if "-" in (map_name or "") else ""
    if g in ("FR", "FLAGRUN", "BLITZ"):
        return "FR"
    if g in ("CTF", "ICTF"):
        return "CTF"
    return "OTHER"


def base_kind_of_class(cn, team=None):
    """CTF flag base by class: UTRedFlagBase(_C) -> "red", UTBlueFlagBase(_C) -> "blue" (the Flag Run classes are not bases);
    BP_CTFFlagBase(_C), the one class for both teams, by its TeamNum (0 or not saved = red, 1 = blue)."""
    cn = cn or ""
    if kind_of_class(cn):
        return None
    if cn.startswith("UTRedFlagBase"):
        return "red"
    if cn.startswith("UTBlueFlagBase"):
        return "blue"
    if cn.startswith("BP_CTFFlagBase"):
        return {0: "red", 1: "blue"}.get(int(team or 0))
    return None


import xform_chain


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
        R = rp.get("RelativeRotation") or {}
        ci = xform_chain.ref_index(props.get("RootComponent"), len(exports))
        if ci is not None and xform_chain.ref_index(rp.get("AttachParent"), len(exports)) is not None:
            # a root attached to ANOTHER actor's component (FR-U-Party: UTRedFlagBase_1 sits on House_0, its root has no RelativeLocation):
            # the numbers are parent-space, the truth is the world transform up the attach chain
            wl, wr, _ = xform_chain.world_of(exports, ci)
            L = {"X": wl[0], "Y": wl[1], "Z": wl[2]}; R = {"Pitch": wr[0], "Yaw": wr[1], "Roll": wr[2]}
        if not isinstance(L, dict):
            continue                      # no transform in the dump: not usable as ground truth
        team = props.get("TeamNum")
        out[kind].append({"name": str(e.get("Name", "")), "class": class_of(e),
                          "loc": (float(L.get("X", 0.0)), float(L.get("Y", 0.0)), float(L.get("Z", 0.0))),
                          "rot": (float(R.get("Pitch", 0.0)), float(R.get("Yaw", 0.0)), float(R.get("Roll", 0.0))),
                          "team": int(team) if isinstance(team, (int, float)) else None})
    return out


def flag_bases(exports):
    out = {"red": [], "blue": []}
    for e in exports:
        if not isinstance(e, dict) or e.get("Outer") not in (None, "PersistentLevel"):
            continue
        kind = base_kind_of_class(class_of(e), (e.get("Properties") or {}).get("TeamNum"))
        if kind is None:
            continue
        rc = _resolve(exports, (e.get("Properties") or {}).get("RootComponent"))
        L = ((rc.get("Properties") if rc else None) or {}).get("RelativeLocation") or {}
        out[kind].append({"name": str(e.get("Name", "")), "class": class_of(e),
                          "loc": (float(L.get("X", 0.0)), float(L.get("Y", 0.0)), float(L.get("Z", 0.0)))})
    return out


def ctf_verdict(n_src, n_live, on_nav):
    """CTF: exactly one red and one blue flag base (or as many as the source itself has), each on the nav mesh.
    n_src / n_live = {"red": n, "blue": n} (n_src None = no dump), on_nav = bases with a nav poly under them."""
    r, b = n_live.get("red", 0), n_live.get("blue", 0); info = "red=%d blue=%d on_nav=%d/%d" % (r, b, on_nav, r + b)
    want = (1, 1)
    if n_src and (n_src.get("red", 0), n_src.get("blue", 0)) != (0, 0):
        want = (n_src.get("red", 0), n_src.get("blue", 0))
    if (r, b) != want:
        return False, "%s (want red=%d blue=%d%s)" % (info, want[0], want[1], "" if want == (1, 1) else ", as the source")
    if on_nav != r + b:
        return False, "%s (a flag base is off the nav mesh: bots cannot reach it)" % info
    return True, info + ("" if want == (1, 1) else " (as authored)")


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


if __name__ == "__main__":
    import sys
    if len(sys.argv) >= 3 and sys.argv[1] == "type":
        print(game_type(sys.argv[2], sys.argv[3] if len(sys.argv) > 3 else None))
    else:
        sys.exit("usage: blitz_objectives.py type <Map> [<gametype>]")
