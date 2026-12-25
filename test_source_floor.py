#!/usr/bin/env python3
"""Unit test of source_floor.py and its use in qa_findings.py: a node in an author hazard, or with no floor in the SOURCE, is
counted apart and does not fail FLOORNODE-CHECK.  Data: FR-MiddlePoint's 40 listed nodes + the BSP polygons near them (real dump,
node3 2026-12-25).  python3 test_source_floor.py"""
import json, os, shutil, sys, tempfile
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
import source_floor as sf, qa_findings as qf
fails = []
def ok(c, w):
    print(("ok   " if c else "FAIL ") + w)
    if not c: fails.append(w)
D = json.load(open(os.path.join(HERE, "testdata", "source_floor", "FR-MiddlePoint.json")))
polys = [[tuple(q) for q in p] for p in D["up_polys_near"]]
nodes = [(n, x, y, z) for n, x, y, z in D["nodes"]]
r = [sf.classify(x, y, z, polys, [], []) for _, x, y, z in nodes]
ok(len(nodes) == 40 and r.count("nosource") >= 39, "MiddlePoint: 39+ of 40 listed nodes have no floor in the source (%d)" % r.count("nosource"))
# a floor under a node: a real BSP polygon within reach -> the node is a real failure
sq = [(0, 0, 0), (1000, 0, 0), (1000, 1000, 0), (0, 1000, 0)]
ok(sf.classify(500, 500, 100, [sq], [], []) == "floor", "BSP floor 100 below the node: floor (real failure)")
ok(sf.classify(500, 500, 700, [sq], [], []) == "nosource", "BSP floor 700 below (beyond a pawn's reach): no floor in the source")
ok(sf.classify(1500, 500, 100, [sq], [], []) == "nosource", "node outside the polygon: no floor in the source")
ok(sf.classify(500, 500, -200, [sq], [], []) == "nosource", "polygon above the node's head window: no floor in the source")
ok(sf.classify(5000, 5000, 100, [], [(5200, 5100, 0)], []) == "floor", "an author mesh component close by keeps the node a real failure")
# hazards: a death fan built like FR-MiddlePoint's Blueprint (Scene scaled, BoxComponent KillVolume)
dump = [
 {"Type": "SceneComponent", "Name": "Scene", "Outer": "BP_DeathFan_Toggleable2", "Properties": {"RelativeLocation": {"X": -7470.0, "Y": -2908.0, "Z": -451.0}, "RelativeScale3D": {"X": 2.75, "Y": 4.0, "Z": 1.0}}},
 {"Type": "BoxComponent", "Name": "KillVolume", "Outer": "BP_DeathFan_Toggleable2", "Properties": {"AttachParent": {"ObjectName": "SceneComponent'FR-MiddlePoint:PersistentLevel.BP_DeathFan_Toggleable2.Scene'"}}},
 {"Type": "BoxComponent", "Name": "Other", "Outer": "X", "Properties": {}}]
hb = sf.hazard_boxes(dump)
ok(len(hb) == 1 and hb[0][0] < -7470 < hb[0][3] and hb[0][1] < -2908 < hb[0][4], "death fan box is placed from its Scene (location, scale)")
ok(sf.classify(-7470, -2908, -440, [sq], [], hb) == "hazard", "node inside the death fan box: author hazard")
ok(sf.classify(-7470, -2908, 3000, [], [], hb) == "nosource", "same xy far above the fan: not a hazard")
# qa_findings: the counts, no failure on them
T = tempfile.mkdtemp()
open(os.path.join(T, "FR-X_cqa.txt"), "w").write("NODE-HAZARD UTPathNode_1.JumpEnd (1,2,3) - x\nQA-COLLISION: PASS client_passthrough_meshes=0 stairs_fail=0 grid_passthrough=0 grid_hover=0 nodes_nofloor=0/856 nodes_hazard=3 nodes_nosource=40 reach_fail=0/10 (allowed 0)\n")
f = qf.findings(T, "FR-X")
ok(f == ["FLOORNODE-CHECK OK 0 of 856 author path nodes without pawn floor (in author hazard 3, no floor in the source 40: not counted)"], "qa_findings: OK with 'in author hazard 3, no floor in the source 40'")
open(os.path.join(T, "FR-X_cqa.txt"), "w").write("NODE-FAIL UTPathNode_7.JumpEnd (5,6,7) - x\nQA-COLLISION: FAIL client_passthrough_meshes=0 stairs_fail=0 grid_passthrough=0 grid_hover=0 nodes_nofloor=1/856 nodes_hazard=3 nodes_nosource=40 reach_fail=0/10 (allowed 0)\n")
f = qf.findings(T, "FR-X")
ok(len(f) == 1 and f[0].startswith("FLOORNODE-CHECK FAIL 1 of 856") and "in author hazard 3" in f[0], "qa_findings: a real failing node still fails, with the counts beside it")
open(os.path.join(T, "FR-X_cqa.txt"), "w").write("QA-COLLISION: PASS client_passthrough_meshes=0 stairs_fail=0 grid_passthrough=0 grid_hover=0 nodes_nofloor=0/856 reach_fail=0/10 (allowed 0)\n")
ok(qf.findings(T, "FR-X") == ["FLOORNODE-CHECK OK 0 of 856 author path nodes without pawn floor"], "an older cqa (no counts) reads as before")
shutil.rmtree(T)
print("%d failed" % len(fails)); sys.exit(1 if fails else 0)
