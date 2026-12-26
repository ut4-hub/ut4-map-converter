#!/usr/bin/env python3
"""Unit test of lift_exits.py: exits from the author's lift specs (as in nav.json.gz), matched to the nearest lift, no double placement.
python3 test_lift_exits.py"""
import gzip, json, os, sys, tempfile
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
import lift_exits as le
fails = []
def ok(c, w):
    print(("ok   " if c else "FAIL ") + w)
    if not c: fails.append(w)
def spec(i, cx, cy, cz, ex, ey, ez):
    return {"class": "/Script/UnrealTournament.UTReachSpec_Lift", "id": "n.UTReachSpec_Lift_%d" % i, "props": {"Lift": {"$ref": "L"}, "LiftCenter": {"X": cx, "Y": cy, "Z": cz}, "LiftExitLoc": {"X": ex, "Y": ey, "Z": ez}}}
# the shape of the real file: three specs per exit (entry + one per stop), two exits, one other lift elsewhere, plus other classes
specs = [spec(1, 875, -10000, -411, 875, -10388, 69), spec(2, 875, -10000, 69, 875, -10388, 69), spec(3, 875, -10000, 69, 875, -10388, 69),
         spec(4, 875, -10000, 69, 875, -9612, 69), spec(5, 875, -10000, -411, 875, -9612, 69), spec(6, 5000, 0, 0, 5000, 300, 10)]
doc = {"a": [{"class": "/Script/UnrealTournament.UTPathNode", "props": {}}], "b": {"c": specs}}
d = tempfile.mkdtemp(); f = os.path.join(d, "nav.json.gz"); gzip.open(f, "wt").write(json.dumps(doc))
ex = le.author_exits(f)
ok(len(ex) == 3, "distinct exit/lift-centre pairs: %d (HighRoad shape: 2 exits seen from 2 stops, plus another lift)" % len(ex))
ok(len({e[1] for e in ex}) == 3, "3 distinct exit points")
lifts = [("Generic_Lift", 875.0, -10000.0), ("Generic_Lift2", 5010.0, 5.0)]
place, skip = le.plan(ex, lifts)
ok(len(place) == 3 and not [s for s in skip if "already" not in s[1]] , "3 exits placed, one per distinct point")
ok(sorted(p[0] for p in place) == ["Generic_Lift", "Generic_Lift", "Generic_Lift2"], "exits go to the lift nearest to the author's lift centre")
place2, skip2 = le.plan(ex, lifts, have=[p[1] for p in place])
ok(not place2 and len(skip2) >= 3, "second run places nothing (exit actors are already in the level)")
place3, skip3 = le.plan(ex, [("Far", 9000.0, 9000.0)])
ok(not place3 and all("author" in s[1] for s in skip3), "a lift too far from the author's centre takes nothing")
ok(le.plan(ex, [])[0] == [], "no lift, no exit")
ok(le.author_exits(os.path.join(d, "none.gz")) == [], "missing file: no exits")
open(os.path.join(d, "bad.gz"), "wb").write(b"junk"); ok(le.author_exits(os.path.join(d, "bad.gz")) == [], "unreadable file: no exits")
s = open(os.path.join(HERE, "nav_editor_build.py")).read()
ok("import lift_exits" in s and "UTLiftExit" in s and "LIFT-EXITS" in s, "nav_editor_build.py places the exits before the build and says so")
print("%d failed" % len(fails)); sys.exit(1 if fails else 0)
