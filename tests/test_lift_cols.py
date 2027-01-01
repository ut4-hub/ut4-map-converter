#!/usr/bin/env python3
"""Unit test of lift_cols.py: lifts found by parent class, by destination property and by the author's UTReachSpec_Lift records
(FR-Aycombohon, 40 records, host-a 2026-12-25), not only by class name.  Also: collision_qa.py and patch_nofloor.py use it.
python3 test_lift_cols.py"""
import json, os, sys
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
import lift_cols as lc
fails = []
def ok(c, w):
    print(("ok   " if c else "FAIL ") + w)
    if not c: fails.append(w)
D = json.load(open(os.path.join(HERE, "testdata", "lift_aycombohon.json")))
ok(lc.class_is_lift(["Generic_Lift_C", "Actor"]), "stock lift by its own class name")
ok(not lc.class_is_lift(["BP_Mover_C", "Actor"]), "a map's own Blueprint (BP_Mover_C, parent Actor): not a lift by name")
ok(lc.class_is_lift(["BP_Mover_C", "Generic_Lift_C", "Actor"]), "own Blueprint derived from Generic_Lift: a lift by its parent class")
g = lambda n: (0.0, 0.0, 4500.0) if n == "Lift Destination" else None
ok(lc.actor_column((100, 200, 300), ["BP_Mover_C", "Actor"], g) == (100, 200, 100, 200, 240.0, 4920.0), "own Blueprint with a Lift Destination (FR-Aycombohon Generic_Lift2: 0,0,4500): column 240..4920")
ok(lc.actor_column((100, 200, 300), ["BP_Mover_C", "Actor"], lambda n: None) is None, "own Blueprint without any lift sign: no column")
ok(lc.actor_column((0, 0, 0), ["Generic_Lift_C"], lambda n: None) == (0, 0, 0, 0, -60.0, 632.0), "stock class without destination: the old 512 default")
cols = lc.reachspec_columns(D["specs"])
ok(len(D["specs"]) == 40 and 0 < len(cols) <= 40, "Aycombohon: %d unique columns from %d UTReachSpec_Lift records" % (len(cols), len(D["specs"])))
c0 = D["specs"][0]["Properties"]["LiftCenter"]
ok(lc.in_column(cols, c0["X"], c0["Y"], c0["Z"]), "the author's lift centre is inside its column")
ok(not lc.in_column(cols, c0["X"] + 9000, c0["Y"], c0["Z"]), "a point 9000 away is not")
ok(not lc.in_column(cols, c0["X"], c0["Y"], c0["Z"] + 3000), "a point far above the column is not")
own = {"Lift Destination": {"Z": 800}, "Lift Move": {}, "Mesh": {}, "Top Preview": {}, "Scene1": {}}
ok(lc.has_stock_lift_parts(own), "a map's own copy of Generic_Lift (FR-Lifted01 Generic_Lift_2way) is placed as the stock lift")
ok(not lc.has_stock_lift_parts({"Lift Destination": {"Z": 800}, "Mesh": {}}), "a mover with only a destination is not")
ok(not lc.has_stock_lift_parts(None), "no properties")
ok(lc.has_stock_lift_parts({"Lift Move": {}, "Mesh": {}, "Top Preview": {}}), "a lift that keeps the class's destination is a lift (FR-CYA Generic_Lift_1335)")
import json, tempfile
with tempfile.TemporaryDirectory() as d_:
    json.dump([{"Name": "Default__L_C", "Properties": {"Lift Destination": {"X": 0, "Y": 0, "Z": 200}, "Lift Time": 2.0, "Other": 1}}], open(os.path.join(d_, "Game_A_L.json"), "w"))
    got_, added_ = lc.with_class_defaults({"Lift Time": 5.0}, lc.class_defaults("/Game/A/L.L_C", ["", d_]))
    ok(got_ == {"Lift Time": 5.0, "Lift Destination": {"X": 0, "Y": 0, "Z": 200}} and added_ == ["Lift Destination"], "class defaults fill what the placement leaves unset, never what it sets")
    ok(lc.class_defaults("/Game/A/Missing.Missing_C", [d_]) is None, "no dump")
# the dump's type of such an actor is its class name, not "UObject": the placing leg must not drop it there (first build of the fix did)
e_ = {"Type": "Generic_Lift_2way_C", "ClassPath": "/Game/X/Generic_Lift_2way.Generic_Lift_2way_C", "Properties": own}
ok(lc.is_own_lift(e_, lambda p: False), "own lift class, not in the tree")
ok(not lc.is_own_lift(e_, lambda p: True), "a class that is in the tree is left to the legs that load it")
ok(not lc.is_own_lift(dict(e_, Properties={}), lambda p: False), "another Blueprint actor is not taken")
ok("is_own_lift" in open(os.path.join(HERE, "import_gameplay.py")).read(), "import_gameplay.py takes it past its type filter")
g_ = open(os.path.join(HERE, "import_gameplay.py")).read()
ok("has_stock_lift_parts" in g_ and "STOCK_LIFT" in g_ and "LIFT-STOCK" in g_, "import_gameplay.py places such a class as the stock lift and says so")
ok('"RESTORED_" + a["name"] not in live' in open(os.path.join(HERE, "restore_bp_actors.py")).read(), "restore_bp_actors.py builds no second actor on the stock lift")
for f in ("collision_qa.py", "patch_nofloor.py"):
    s = open(os.path.join(HERE, f)).read()
    ok("import lift_cols" in s and "reachspec_columns" in s and "get_super_class" in s, f + " takes its lift columns from lift_cols (parent class, property, reach specs)")
    ok('re.search(r"(Generic_?Lift|UTLiftAuto' not in s and '_re.search(r"(Generic_?Lift' not in s, f + " no longer matches the class name alone")
print("%d failed" % len(fails)); sys.exit(1 if fails else 0)
