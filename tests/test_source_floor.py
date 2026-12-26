#!/usr/bin/env python3
"""Unit test of source_floor.py and its use in qa_findings.py.  One failing case per rule: landscape, plane height at the node,
every level Model, real mesh bounds (unknown = floor), nosource is its own finding, hazard is exact.  python3 test_source_floor.py"""
import math, os, shutil, sys, tempfile
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
import source_floor as sf, qa_findings as qf
fails = []
def ok(c, w):
    print(("ok   " if c else "FAIL ") + w)
    if not c: fails.append(w)
def model(polys):
    V, N = [], []
    for poly, pl in polys:
        N.append({"NumVertices": len(poly), "Plane": {"X": pl[0], "Y": pl[1], "Z": pl[2]}})
        V += [{"Position": {"X": p[0], "Y": p[1], "Z": p[2]}} for p in poly]
    return {"Type": "Model", "Name": "Model_0", "Outer": "PersistentLevel", "VertexBuffer": {"Vertices": V}, "Nodes": N}
def cls(x, y, z, dump, bounds=None):
    return sf.classify_nodes([("n", x, y, z)], dump, bounds)["n"]
flat = ([(0, 0, 0), (1000, 0, 0), (1000, 1000, 0), (0, 1000, 0)], (0, 0, 1))
# 2. plane height at the node, not the polygon's mean: a ramp rising 1000 over 1000 (mean z 500)
nz = 1 / math.sqrt(2)
ramp = ([(0, 0, 0), (1000, 0, 1000), (1000, 1000, 1000), (0, 1000, 0)], (-nz, 0, nz))
D = [model([ramp])]
ok(cls(950, 500, 960, D) == "floor", "ramp: node standing on the high end (plane z 950, polygon mean 500) has a floor")
ok(cls(50, 500, 60, D) == "floor", "ramp: node at the low end has a floor")
ok(cls(950, 500, 300, D) == "nosource", "ramp: plane 650 above the node's head window: no floor in the source")
# 3. every level Model, not the biggest
small = ([(5000, 5000, 0), (5100, 5000, 0), (5100, 5100, 0), (5000, 5100, 0)], (0, 0, 1))
D = [model([flat, flat, flat]), model([small])]
ok(cls(5050, 5050, 50, D) == "floor", "a floor in the second (smaller) Model counts")
ok(cls(5050, 5050, 50, [model([flat, flat, flat])]) == "nosource", "... and is not there when that Model is absent")
# 1. landscape: root yawed 30 degrees, scaled 128,128,256 (class default), one 7-quad component at section base 0
land = [{"Type": "Landscape", "Name": "Landscape_1", "Outer": "PersistentLevel", "Properties": {"RootComponent": {"ObjectName": "SceneComponent'Landscape_1.RootComponent0'"}}},
        {"Type": "SceneComponent", "Name": "RootComponent0", "Outer": "Landscape_1", "Properties": {"RelativeLocation": {"X": 10000.0, "Y": 0.0, "Z": 0.0}, "RelativeRotation": {"Pitch": 0, "Yaw": 30.0, "Roll": 0}}},
        {"Type": "LandscapeComponent", "Name": "LC0", "Outer": "Landscape_1", "Properties": {"SectionBaseX": 0, "SectionBaseY": 0, "ComponentSizeQuads": 7, "RelativeLocation": {"X": 0, "Y": 0, "Z": 0}}}]
c = math.cos(math.radians(30)); s_ = math.sin(math.radians(30))
inx, iny = 10000 + (3.5 * 128) * c - (3.5 * 128) * s_, (3.5 * 128) * s_ + (3.5 * 128) * c       # centre of the rotated component
ok(cls(inx, iny, 0, land) == "floor", "landscape (rotated, class-default scale): a node over a component is a floor, whatever its z")
ok(cls(10000 + 890, 20, 0, land) == "nosource", "landscape: a node inside the UNROTATED footprint but outside the yawed one is not")
ok(cls(inx, iny, 0, [model([flat])]) == "nosource", "the same node without a landscape: no floor in the source")
# 4. meshes: real bounds; unknown bounds and unresolvable transforms are floors
mesh = {"Type": "StaticMeshComponent", "Name": "Mesh", "Outer": "Terrain1", "Properties": {"RelativeLocation": {"X": 9000, "Y": 0, "Z": 0}}}
big = {"Terrain1": ((0, -20000, -500), (60000, 20000, 0))}
ok(cls(30000, 0, 100, [mesh], big) == "floor", "a big mesh, origin 21000 from the node, whose real bounds cover it: floor")
ok(cls(30000, 0, 800, [mesh], big) == "nosource", "... bounds top 800 below the node: no floor")
ok(cls(9500, 0, 0, [mesh], None) == "floor", "bounds unknown, origin near: possible floor, the node keeps failing")
ok(cls(30000, 0, 0, [mesh], None) == "nosource", "bounds unknown, origin 21000 away: not a candidate")
mesh2 = {"Type": "StaticMeshComponent", "Name": "Mesh", "Outer": "X", "Properties": {"AttachParent": {"ObjectName": "SceneComponent'X.Scene'", "ObjectPath": "a/b.99"}}}
ok(cls(30000, 0, 0, [mesh2], None) == "floor", "a component whose attach parent cannot be resolved: floor for every node")
# 6. hazard: exact box, no tolerance, rotation kept; the Scene is scaled like FR-MiddlePoint's fan
fan = [{"Type": "SceneComponent", "Name": "Scene", "Outer": "BP_DeathFan2", "Properties": {"RelativeLocation": {"X": 1000.0, "Y": 2000.0, "Z": 0.0}, "RelativeScale3D": {"X": 2.0, "Y": 1.0, "Z": 1.0}}},
       {"Type": "BoxComponent", "Name": "KillVolume", "Outer": "BP_DeathFan2", "Properties": {"AttachParent": {"ObjectName": "SceneComponent'X.BP_DeathFan2.Scene'", "ObjectPath": "p/q.0"}, "BoxExtent": {"X": 100.0, "Y": 50.0, "Z": 40.0}}}]
ok(cls(1190, 2000, 0, fan) == "hazard", "inside the death fan box (half extent 100 x scale 2 = 200)")
ok(cls(1201, 2000, 0, fan) == "nosource", "1 uu outside the box sideways: not a hazard (no tolerance)")
ok(cls(1000, 2000, 41, fan) == "nosource", "1 uu above the box: not a hazard (no vertical tolerance either)")
fan[0]["Properties"]["RelativeRotation"] = {"Pitch": 0, "Yaw": 90.0, "Roll": 0}
ok(cls(1000, 2190, 0, fan) == "hazard" and cls(1190, 2000, 0, fan) == "nosource", "a yawed fan box is tested in its own frame")
# 7. terrain height and placeholder z (FR-TheObservatory: 95 of 129 nodes at z=5325 under terrain 5260..11000)
quad = [{"Type": "Landscape", "Name": "Landscape_1", "Outer": "PersistentLevel", "Properties": {"RootComponent": {"ObjectName": "SceneComponent'Landscape_1.RootComponent0'"}}},
        {"Type": "SceneComponent", "Name": "RootComponent0", "Outer": "Landscape_1", "Properties": {"RelativeLocation": {"X": 0.0, "Y": 0.0, "Z": 0.0}, "RelativeScale3D": {"X": 100.0, "Y": 100.0, "Z": 100.0}}},
        {"Type": "LandscapeComponent", "Name": "LC0", "Outer": "Landscape_1", "Properties": {"SectionBaseX": 0, "SectionBaseY": 0, "ComponentSizeQuads": 100, "RelativeLocation": {"X": 0, "Y": 0, "Z": 0}}}]
def cls2(x, y, z, terrain, allp=None):
    return sf.classify_nodes([("n", x, y, z)], quad, None, terrain, allp)["n"]
hill = lambda x, y: 9000.0                                  # terrain 9000 everywhere
allp = [("p%d" % i, 100 + i * 20, 500, 9060.0) for i in range(100)] + [("q%d" % i, 100 + i * 20, 700, 5325.0) for i in range(40)]
ok(cls2(500, 500, 5325.0, hill, allp) == "placeholder", "40 of 140 points at z=5325, 3700 below the terrain: placeholder")
ok(cls2(500, 500, 9060.0, hill, allp) == "floor", "a node standing on the terrain (z 9060 over 9000) is a floor")
ok(cls2(500, 500, 9500.0, hill, allp) == "air", "a node 500 above the terrain, no other floor: air (counted apart)")
ok(cls2(500, 500, 6000.0, hill, allp) == "nosource", "a node 3000 below the terrain with a z of its own: nosource (the 15 buried points stay a finding)")
ok(cls2(500, 500, 5325.0, hill, allp[:100]) == "nosource", "the same z with no other point sharing it: not a placeholder")
few = allp[:100] + [("q%d" % i, 100 + i * 20, 700, 5325.0) for i in range(5)]
ok(cls2(500, 500, 5325.0, hill, few) == "nosource", "5 points at one z (below the minimum count of 20): not a placeholder")
flat_t = lambda x, y: 5262.0                                 # a flat map: many nodes rightly share one z, ON the terrain
flatp = [("f%d" % i, 100 + i * 20, 500, 5325.0) for i in range(120)]
ok(cls2(500, 500, 5325.0, flat_t, flatp) == "floor", "flat map, 120 nodes share z=5325 on terrain 5262: not a placeholder, node has a floor")
flat_missing = lambda x, y: 5262.0
ok(sf.find_placeholders(flatp, flat_t) == {}, "find_placeholders: nothing on a flat map")
ok(sf.find_placeholders(allp, hill) == {5325: 40}, "find_placeholders: z=5325 with its count")
plat = [model([([(0, 0, 7565), (3000, 0, 7565), (3000, 3000, 7565), (0, 3000, 7565)], (0, 0, 1))])]
platp = [("r%d" % i, 100 + i * 20, 500, 7565.0) for i in range(120)]
ok(sf.find_placeholders(platp, hill, sf.up_polys(plat)) == {}, "a plateau of 120 nodes at z 7565 on a BSP floor (far from the terrain 9000): not a placeholder")
ok(sf.find_placeholders(platp, hill, []) == {7565: 120}, "... the same nodes without a BSP floor under them are")
ok(cls2(500, 500, 5325.0, None, allp) == "floor", "without terrain data nothing is proven: the old rule (landscape = floor) stays")
ok(cls([(500, 500, 5325.0)][0][0], 500, 5325.0, [model([flat])]) == "nosource", "no landscape and no floor: still nosource (a really missing floor still fails)")
# 9. a node inside the author's own BSP solid (FR-Process n228: rock between a DOWN face at 3162 and an UP face at 5819) is its own class
import bsp_region as br
def sq(z): return [{"Position": {"X": x, "Y": y, "Z": z}} for x, y in ((0, 0), (4000, 0), (4000, 4000), (0, 4000))]
rock = {"Type": "Model", "Name": "Model_0", "Outer": "PersistentLevel", "VertexBuffer": {"Vertices": sq(5819) + sq(3162)},
        "Nodes": [{"NumVertices": 4, "Plane": {"X": 0.0, "Y": 0.0, "Z": 1.0, "W": 5819.0}, "iFront": -1, "iBack": 1},
                  {"NumVertices": 4, "Plane": {"X": 0.0, "Y": 0.0, "Z": -1.0, "W": -3162.0}, "iFront": -1, "iBack": -1}]}
pip = lambda x, y, pts: sf._pt_in_poly(x, y, pts)
ok(br.region([rock], 2000, 2000, 4924, pip)[0] == "solid", "bsp_region: n228-like point between the down face 3162 and the up face 5819 is solid")
ok(br.region([rock], 2000, 2000, 6000, pip)[0] == "open" and br.region([rock], 2000, 2000, 3000, pip)[0] == "open", "... above the up face and below the down face it is open space")
ok(br.region([rock], 2000, 2000, 5818, pip)[0] == "solid" and br.region([rock], 2000, 2000, 5820, pip)[0] == "open", "... the up face is the exact boundary")
ok(br.region([], 0, 0, 0, pip)[0] == "unknown", "no BSP tree in the dump: unknown, never a verdict")
ok(br.region([rock], 2000, 2000, 4924, pip, [((0, 0, 4000), (4000, 4000, 5000))])[0] == "unknown", "a point inside an author static mesh's bounds: unknown (meshes decide it)")
sol = lambda x, y, z: br.walk(br._tree([rock]), x, y, z) == "solid"
r = sf.classify_nodes([("n228", 2000, 2000, 4924.0), ("open", 2000, 2000, 8000.0)], [rock], None, None, None, sol)
ok(r["n228"] == "solid", "classify_nodes: the node inside the author's solid is class 'solid' (counted apart, not a missing floor)")
ok(r["open"] == "nosource", "... an open-space node with no floor in the source stays nosource (finding)")
ok(sf.mesh_items([], {}) == [], "mesh_items on an empty dump: nothing")
src = open("collision_qa.py").read()
ok("not any(" in src and "lo[0] <= _x <= hi[0]" in src and "_anyw" in src, "collision_qa: 'solid' is never given inside the bounds of an author static mesh (meshes decide, FR-Coastal)")
# 10. drop height: floor + 110, never the node z
r1 = sf.drop_z(2000, 2000, 5819.0 + 8, [([(0, 0, 5819), (4000, 0, 5819), (4000, 4000, 5819), (0, 4000, 5819)], (0.0, 0.0, 1.0))])
ok(r1 == (5929.0, 5819.0), "drop_z: node 8 above the floor 5819 -> pawn centre 5929 (floor + 110), not the node z")
ok(sf.drop_z(2000, 2000, 7000.0, [([(0, 0, 5819), (4000, 0, 5819), (4000, 4000, 5819), (0, 4000, 5819)], (0.0, 0.0, 1.0))]) == (None, None), "drop_z: floor farther than REACH below: no BSP floor, no invented height")
ok("drop z=" in open("collision_qa.py").read() and "NOT the node z" in open("collision_qa.py").read(), "collision_qa prints the drop height as its own column on NODE-FAIL")
# 5. nosource is its own finding and reaches buildwarn; hazards only count
T = tempfile.mkdtemp()
open(os.path.join(T, "FR-X_cqa.txt"), "w").write("NODE-NOSOURCE UTPathNode_9.JumpEnd (1,2,3) - x\nNODE-HAZARD UTPathNode_1.JumpEnd (1,2,3) - x\nQA-COLLISION: PASS client_passthrough_meshes=0 stairs_fail=0 grid_passthrough=0 grid_hover=0 nodes_nofloor=0/856 nodes_hazard=3 nodes_nosource=40 reach_fail=0/10 (allowed 0)\n")
f = qf.findings(T, "FR-X")
ok(len(f) == 2 and f[0].startswith("FLOORNODE-CHECK OK 0 of 856") and "3 more in an author hazard" in f[0], "hazard nodes are counted, silent")
ok(f[1].startswith("FLOORNODE-NOSOURCE-CHECK FAIL 40 of 856") and "needs a look" in f[1] and "n9.JumpEnd(1,2,3)" in f[1], "nosource: its own FAIL finding, with names")
# 8. stale collision check (FR-Cheops n362 on BlockingVolume3_3: the check ran with 19 volume bodies, the repair then built 21)
T2 = tempfile.mkdtemp(); cq = os.path.join(T2, "FR-C_cqa.txt"); rv = os.path.join(T2, "FR-C_rebuildvols.txt")
open(cq, "w").write("NODE-FAIL UTPathNode_362.JumpStart (495,-1080,-1207) - x\nQA-COLLISION: FAIL client_passthrough_meshes=0 stairs_fail=0 grid_passthrough=0 grid_hover=0 nodes_nofloor=1/155 nodes_hazard=0 nodes_nosource=0 reach_fail=0/374 (allowed 0)\n")
open(rv, "w").write("VOLUME-BODIES OK 21\n")
os.utime(cq, (1000, 1000)); os.utime(rv, (2000, 2000))
f = qf.findings(T2, "FR-C")
ok(f and f[0].startswith("FLOORNODE-CHECK FAIL 1 of 155") and "STALE" in f[0], "check older than this repair's volume bodies, still failing: FAIL marked STALE (the repair repeats it)")
os.utime(cq, (3000, 3000))
f = qf.findings(T2, "FR-C")
ok(f and f[0].startswith("FLOORNODE-CHECK FAIL 1 of 155") and "STALE" not in f[0], "a fresh check (after the bodies) that fails: still FAIL, a really missing volume stays a finding")
open(cq, "w").write("QA-COLLISION: PASS client_passthrough_meshes=0 stairs_fail=0 grid_passthrough=0 grid_hover=0 nodes_nofloor=0/155 nodes_hazard=0 nodes_nosource=0 reach_fail=0/374 (allowed 0)\n"); os.utime(cq, (3000, 3000))
f = qf.findings(T2, "FR-C")
ok(f and f[0].startswith("FLOORNODE-CHECK OK 0 of 155"), "the repeated check passes: OK")
shutil.rmtree(T2)
rb = open(os.path.join(HERE, "rebake.sh")).read()
ok("[1b3/7] collision check repeated after the volume bodies" in rb and "-nt" in rb and "MAPPORT_CQA_REFRESH" in rb and "grep -aq '^NODE-FAIL'" in rb, "rebake.sh repeats the stored collision check after [1b/7] when it is older and lists NODE-FAIL")
import subprocess
open(os.path.join(T, "FR-X_rebake.status"), "w").write("REBAKE OK\n")
b = subprocess.run(["bash", os.path.join(HERE, "buildwarn_lines.sh"), os.path.join(T, "FR-X_rebake.status")], capture_output=True, text=True).stdout
ok("FLOORNODE-NOSOURCE-CHECK FAIL 40" in b, "... and it reaches the buildwarn line")
src = open(os.path.join(HERE, "batch59_check.sh")).read()
ok("(FLOORNODE(-NOSOURCE)?|HOLEPATCH)-CHECK FAIL" in src, "acceptfloornodes (reviewed acceptance) covers it")
ok("NODE-(?:FAIL|NOSOURCE)" in open(os.path.join(HERE, "patch_nofloor.py")).read(), "patch_nofloor.py reads NODE-NOSOURCE like NODE-FAIL (its behaviour for these nodes is unchanged)")
shutil.rmtree(T)
print("%d failed" % len(fails)); sys.exit(1 if fails else 0)
