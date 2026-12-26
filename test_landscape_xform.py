#!/usr/bin/env python3
"""Unit test of landscape_xform.py against source numbers (reduced dumps of six maps: test_landscape_xform.json,
written by tools/batch59/landscape_scan.py --fixture).  python3 test_landscape_xform.py"""
import json, os, sys
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
import landscape_xform as lx
FX = json.load(open(os.path.join(HERE, "test_landscape_xform.json")))
fails = []
def ok(cond, what):
    print(("ok   " if cond else "FAIL ") + what)
    if not cond: fails.append(what)
def near(a, b, tol=1.0): return abs(a - b) <= tol

def setup(name):
    d = FX[name]; comps = d["landheights"]["comps"]
    acts = lx.landscape_actors(d["exports"])
    placed, unmatched = lx.assign(comps, acts)
    return d["landheights"], comps, acts, placed, unmatched

def bounds(acts, comps, placed, ai):
    lo = [1e30] * 3; hi = [-1e30] * 3
    for i, c in enumerate(comps):
        if placed[i] and placed[i][0] == ai:
            b0, b1 = lx.comp_bounds(acts[ai]["xf"], placed[i][1], c.get("heights"), c.get("hmin"), c.get("hmax"))
            for k in range(3): lo[k] = min(lo[k], b0[k]); hi[k] = max(hi[k], b1[k])
    return lo, hi

def ground(lh, comps, acts, placed, px, py):
    new = []; old = []
    oxf = (tuple(lh["rootLoc"]), (0.0, 0.0, 0.0, 1.0), tuple(lh["rootScale"]))
    for i, c in enumerate(comps):
        if "heights" not in c: continue
        z = lx.height_at(acts[placed[i][0]]["xf"], placed[i][1], c["heights"], px, py)
        if z is not None: new.append(z)
        z = lx.height_at(oxf, {"size": c["size"], "rel": (c["bx"], c["by"], 0.0)}, c["heights"], px, py)
        if z is not None: old.append(z)
    return old, new

# (a) FR-City: root without RelativeScale3D = class default 128,128,256 (the dumper said 100,100,100)
lh, comps, acts, placed, un = setup("FR-City")
ok(len(acts) == 1 and acts[0]["scale_defaulted"] and acts[0]["xf"][2] == (128.0, 128.0, 256.0), "City: default scale 128,128,256")
ok(not un and all(placed), "City: 12 of 12 grids placed")
lo, hi = bounds(acts, comps, placed, 0)
ok(near(lo[0], -15183) and near(hi[0], 9009) and near(lo[1], -15632) and near(hi[1], 16624), "City: landscape spans x -15183..9009, y -15632..16624 (was x ..189)")
ok(near(max(lx.old_point(lh["rootLoc"], lh["rootScale"], c["bx"] + c["size"], 0, 32768)[0] for c in comps), 189), "City: old code ended at x 189")
for (px, py, lo_z, hi_z) in ((288, -4320, -5, 5), (570, -4434, -5, 5), (900, -4300, 15, 35), (4068, -4131, -5, 5)):
    o, n = ground(lh, comps, acts, placed, px, py)
    ok(not o and len(n) == 1 and lo_z <= n[0] <= hi_z, "City: client's dying point (%d,%d) had no landscape, now ground z %s" % (px, py, ["%.1f" % z for z in n]))

# (b) FR-CanyonWIP4: root roll -2.8125 (scale really 100)
lh, comps, acts, placed, un = setup("FR-CanyonWIP4")
ok(len(acts) == 1 and not acts[0]["scale_defaulted"] and near(acts[0]["rot"][2], -2.8125, 1e-6) and near(acts[0]["rot"][0], 0, 1e-6) and near(acts[0]["rot"][1], 0, 1e-6), "Canyon: roll -2.8125 carried")
ok(not un and len([p for p in placed if p]) == 59, "Canyon: 59 grids placed")
o, n = ground(lh, comps, acts, placed, 230, 7150)
ok(len(o) == 1 and near(o[0], -1503, 3) and len(n) == 1 and near(n[0], -226, 3), "Canyon: ground under node (230,7150,-218): was -1503, now -226 (%s -> %s)" % (o, n))
# a point on the far edge (y +31000 from the root) is lifted by sin(2.8125 deg) * 31000 = 1521
p = lx.world_point(acts[0]["xf"], 0, 310, 32768)
ok(near(p[2], -1870 + 1521.1, 1.0) and near(p[1], -18700 + 31000 * 0.998795, 1.0), "Canyon: far edge lifted 1521 uu by the roll (%.1f)" % p[2])

# (c) FR-Double_Loh_Heaven: two actors of 33 components with the SAME section bases; Landscape2 yawed 180
lh, comps, acts, placed, un = setup("FR-Double_Loh_Heaven")
names = [a["name"] for a in acts]
ok(sorted(names) == ["Landscape2", "Landscape_0"] and all(len(a["comps"]) == 33 for a in acts), "Double_Loh: two actors, 33 + 33")
ok(not un and sorted(p[0] for p in placed) == [0] * 33 + [1] * 33, "Double_Loh: 66 grids placed, 33 per actor (texture name decides between equal section bases)")
i2 = names.index("Landscape2"); i0 = names.index("Landscape_0")
ok(near(abs(acts[i2]["rot"][1]), 180, 1e-3) and all(near(a, b, 0.02) for a, b in zip(acts[i2]["xf"][0], (33730.0, 13470.0, -300.0))), "Double_Loh: Landscape2 root (33730,13470,-300) yaw 180")
lo, hi = bounds(acts, comps, placed, i2)
ok(near(lo[0], -9670) and near(hi[0], 33730) and near(lo[1], -36130) and near(hi[1], 7270), "Double_Loh: Landscape2 spans x -9670..33730, y -36130..7270 (was put on top of Landscape_0)")
lo, hi = bounds(acts, comps, placed, i0)
ok(near(lo[0], -31300) and near(hi[0], 12100) and near(lo[1], -7850) and near(hi[1], 35550), "Double_Loh: Landscape_0 unchanged x -31300..12100, y -7850..35550")

# (c) FR-Kingscoast01: two actors, different roots, no rotation
lh, comps, acts, placed, un = setup("FR-Kingscoast01")
ok(len(acts) == 2 and not un, "Kingscoast01: two actors")
ok(sorted(a["xf"][0] for a in acts) == [(-16400.0, -7500.0, -700.0), (-9500.0, 18300.0, -700.0)], "Kingscoast01: roots (-16400,-7500,-700) and (-9500,18300,-700)")

# (d) FR-Mars: the actor is called "Terrain" (the dumper only read a root whose actor name starts with Landscape)
lh, comps, acts, placed, un = setup("FR-Mars")
ok(len(acts) == 1 and acts[0]["name"] == "Terrain" and acts[0]["xf"][2] == (40.0, 40.0, 80.0) and not acts[0]["scale_defaulted"], "Mars: actor 'Terrain', scale 40,40,80 (landheights said 100)")
ok(lh["rootScale"] == [100.0, 100.0, 100.0] and not un, "Mars: grids placed")

# (b) FR-MoonPatrol: yaw -135
lh, comps, acts, placed, un = setup("FR-MoonPatrol")
ok(near(acts[0]["rot"][1], -135, 1e-3), "MoonPatrol: yaw -135 carried (-134.9995)")
p = lx.world_point(acts[0]["xf"], 10, 0, 32768)
ok(near(p[0], 3073.1177 - 707.107, 0.02) and near(p[1], 35904.570 - 707.107, 0.02), "MoonPatrol: local +X runs to world (-0.707,-0.707)")

# synthetic: equal section bases AND equal texture name in two actors -> dump order decides; a stray grid is unmatched
ex = [{"Type": "Landscape", "Name": "A", "Outer": "PersistentLevel", "Properties": {}},
      {"Type": "SceneComponent", "Name": "RootComponent0", "Outer": "A", "Properties": {"RelativeLocation": {"X": 1.0, "Y": 2.0, "Z": 3.0}}},
      {"Type": "LandscapeComponent", "Name": "c0", "Outer": "A", "Properties": {"ComponentSizeQuads": 7, "HeightmapTexture": {"ObjectName": "Texture2D'T'"}}},
      {"Type": "LandscapeProxy", "Name": "B", "Outer": "PersistentLevel", "Properties": {}},
      {"Type": "SceneComponent", "Name": "RootComponent0", "Outer": "B", "Properties": {"RelativeScale3D": {"X": 50.0, "Y": 50.0, "Z": 50.0}}},
      {"Type": "LandscapeComponent", "Name": "c0", "Outer": "B", "Properties": {"ComponentSizeQuads": 7, "HeightmapTexture": {"ObjectName": "Texture2D'T'"}}}]
acts = lx.landscape_actors(ex)
placed, un = lx.assign([{"bx": 0, "by": 0, "size": 7, "tex": "T"}, {"bx": 0, "by": 0, "size": 7, "tex": "T"}], acts)
ok([p[0] for p in placed] == [0, 1] and not un, "synthetic: same key in two actors -> dump order")
ok(acts[0]["scale_defaulted"] and lx.world_point(acts[0]["xf"], 1, 1, 32768 + 128) == (129.0, 130.0, 259.0), "synthetic: default scale vertex (1,1,+128) -> (129,130,259)")
placed, un = lx.assign([{"bx": 0, "by": 0, "size": 7, "tex": "T"}, {"bx": 9, "by": 9, "size": 7, "tex": "X"}, {"bx": 0, "by": 0, "size": 7, "tex": "T"}], acts)
ok(un == [1] and placed[0] and placed[2], "synthetic: a grid that is no component of the dump is reported unmatched")
print("%d failed" % len(fails)); sys.exit(1 if fails else 0)
