#!/usr/bin/env python3
"""Level A: components a Blueprint's construction script made (spline-mesh ramps, ledges, walkways) on actors built without that script.
Fixture: FR-HornWood04's RampSplineMesh (3 spline mesh segments, cut from the dump) and its class package.  Pure python, no engine.
Old code: the script's components were skipped for every kind, so the ramp was an empty root and BP-ACTOR-CHECK counted 0 meshes expected."""
import gzip, json, os, sys
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
import bp_templates as bt
fails = []
def ok(c, w):
    print(("ok   " if c else "FAIL ") + w)
    if not c: fails.append(w)
ex = json.load(gzip.open(os.path.join(HERE, "testdata", "hornwood04_ramp_cut.json.gz"), "rt"))
cd = bt.ClassDumps([os.path.join(HERE, "testdata", "bpclasses_ucs")])
plan = bt.plan_actors(ex, cd, lambda c: cd.get(c) is not None)
ok(len(plan) == 1 and plan[0]["name"] == "RampSplineMesh", "plan: the ramp actor")
A = plan[0]
seg = [c for c in A["comps"] if c["method"] == "UserConstructionScript"]
ok(len(seg) == 3 and all(bt.leaf(c["class"]) == "SplineMeshComponent" for c in seg), "three script-made spline mesh components in the instance")
ok(all((c["mesh"] or "").endswith("/ramp_array_01") for c in seg), "their mesh comes from the class's script node template (the instance does not carry it)")
ok(bt.ucs_node("NODE_AddSplineMeshComponent-1_2") == "NODE_AddSplineMeshComponent-1" and bt.ucs_node("Spline") is None, "pass suffix maps to the node")
# plain Actor (no script runs): the segments are added with spline params and the bent collision's source data
exp_names = bt.ucs_expected(A, "/Script/Engine.Actor")
ok(len(exp_names) == 3, "plain Actor: 3 script-made components expected, got %s" % exp_names)
txt, expected = bt.actor_t3d(A, "/Script/Engine.Actor", set(), None, lambda p: True, stats={})
ok(txt.count("Class=/Script/Engine.SplineMeshComponent") == 3 and len(expected) == 3, "T3D adds the 3 spline mesh components with their mesh (old code: none)")
blk = txt.split('Begin Object Name="NODE_AddSplineMeshComponent_1_1"')[1].split("End Object")[0]
ok("SplineParams=(EndPos=(X=701.18" in blk and "StartPos=(X=236.64" in blk and "AttachParent=DefaultSceneRoot" in blk, "segment 1 carries its spline params and attaches to the root")
ok("CollisionProfileName=\"BlockAll\"" in blk and "QueryAndPhysics" in blk, "collision is the author's (BlockAll, query and physics)")
ok("CachedMeshBodySetupGuid" not in txt and "BodySetup=" not in txt, "the cached body setup guid is not written (the component builds the bent collision from the deformed mesh)")
ok("Name=\"DefaultSceneRoot\"" in txt and "RelativeLocation=(X=4103.378" in txt, "the actor root is added at the author's place")
# the check: nothing built -> missing; everything built -> none
ok(len(bt.ucs_missing(A, "/Script/Engine.Actor", set())) == 3, "BP-ACTOR-CHECK input: an empty actor misses 3 script-made components (old code: expected 0, class 'ok' with meshes=0/0)")
live = set(bt.safe_name(n) for n in exp_names)
ok(bt.ucs_missing(A, "/Script/Engine.Actor", live) == [], "all three present: nothing missing")
# counterexample: a stock Blueprint (BP_SplineMesh) runs its own script on spawn; the components are not added a second time
stock = "/Game/RestrictedAssets/Blueprints/NickD/BP_SplineMesh.BP_SplineMesh_C"
ok(bt.ucs_expected(A, stock) == [] and bt.ucs_missing(A, stock, set()) == [], "stock twin: nothing expected, nothing missing")
txt2, expected2 = bt.actor_t3d(A, stock, {"DefaultSceneRoot", "Spline"}, "DefaultSceneRoot", lambda p: True, stats={})
ok("SplineMeshComponent" not in txt2 and expected2 == [], "stock twin: no spline mesh component is added")
ok(bt.ucs_expected(A, "/Script/UnrealTournament.UTJumpPad") != [] , "a native parent has no script either: components added")
print("FAIL" if fails else "PASS", len(fails))
sys.exit(1 if fails else 0)
