#!/usr/bin/env python3
"""lift_exits.py - lift exit points for the nav build, from the author's own path graph (pure Python; nav_editor_build.py spawns the actors).

Why: UT finds the exits of a lift itself, by testing a character capsule a little above the lift's top face on each side of the lift.  On a level whose floor
is a triangle-mesh (the converted BSP: complex-as-simple), that test fails at most exits (the capsule is moved sideways when it is pushed out of the floor),
so the graph had no lift link at all (FR-HighRoad-UC, FR-LavaGiant, FR-CaveAssault ...).  UT also takes an exit actor (UTLiftExit: a point and its lift) that
skips this test.  The author's graph (<mapsrc>/<Map>/bundle/level/nav.json.gz) holds every UTReachSpec_Lift with the exit point it was built from
(LiftExitLoc) and the lift's centre; one exit actor per distinct exit point gives back the author's links.
A map without that file gets nothing from here (the build is as before)."""
import gzip, json, os, re

MAX_CENTER_DIST = 400.0     # uu: the author's lift centre and the bounds centre of the lift that takes the exit


def author_exits(path):
    """[(center (x,y,z), exit (x,y,z))] of the author's lift specs, one per distinct exit point and lift centre; [] when the file is missing or unreadable."""
    try: d = json.load(gzip.open(path, "rt"))
    except Exception: return []
    out, seen = [], set()
    def walk(o):
        if isinstance(o, dict):
            if str(o.get("class", "")).endswith(".UTReachSpec_Lift") or o.get("class") == "UTReachSpec_Lift":
                p = o.get("props") or {}; c, x = p.get("LiftCenter"), p.get("LiftExitLoc")
                if isinstance(c, dict) and isinstance(x, dict) and "X" in c and "X" in x:
                    key = tuple(round(v) for v in (x["X"], x["Y"], x["Z"]))
                    ck = (round(c["X"] / 8), round(c["Y"] / 8))
                    if (key, ck) not in seen:
                        seen.add((key, ck)); out.append(((c["X"], c["Y"], c["Z"]), (x["X"], x["Y"], x["Z"])))
            for v in o.values(): walk(v)
        elif isinstance(o, list):
            for v in o: walk(v)
    walk(d)
    return out


def nav_json_path(map_name, root=None):
    root = root or os.environ.get("MAPPORT_ORIG_NAV_ROOT") or os.path.join(os.environ.get("MAPPORT_DATA", ""), "mapsrc-out")
    return os.path.join(root, map_name, "bundle", "level", "nav.json.gz")


def plan(exits, lifts, have=()):
    """exits: author_exits(); lifts: [(name, x, y)] bounds centres of the lifts in the level; have: [(x, y, z)] exit actors already there.
    -> (to_place [(lift name, (x,y,z))], skipped [(exit, why)]).  An exit goes to the lift whose centre is nearest to the author's lift centre (xy), when within
    MAX_CENTER_DIST; the same exit point is not placed twice."""
    place, skip, taken = [], [], list(have)
    for c, x in exits:
        if any(abs(x[0] - h[0]) < 1.0 and abs(x[1] - h[1]) < 1.0 and abs(x[2] - h[2]) < 1.0 for h in taken):
            skip.append((x, "already there")); continue
        best = min(lifts, key=lambda l: (l[1] - c[0]) ** 2 + (l[2] - c[1]) ** 2, default=None)
        if best is None: skip.append((x, "no lift in the level")); continue
        dist = ((best[1] - c[0]) ** 2 + (best[2] - c[1]) ** 2) ** 0.5
        if dist > MAX_CENTER_DIST: skip.append((x, "nearest lift %.0f uu from the author's lift centre" % dist)); continue
        place.append((best[0], x)); taken.append(x)
    return place, skip


if __name__ == "__main__":
    import sys
    ex = author_exits(sys.argv[1]); print(len(ex), "exits"); [print(e) for e in ex]
