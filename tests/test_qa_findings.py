#!/usr/bin/env python3
"""Unit test of qa_findings.py, buildwarn_lines.sh's use of it and batch59_check.sh's acceptance filter, on real
status files of built maps (testdata/qa: FR-City, FR-BrokenStreet, FR-Aquarium, FR-Coastal as they were on host-a
2026-12-25).  python3 test_qa_findings.py"""
import os, re, shutil, subprocess, sys, tempfile, time
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
import qa_findings as qf
D = os.path.join(HERE, "testdata", "qa")
fails = []
def ok(cond, what):
    print(("ok   " if cond else "FAIL ") + what)
    if not cond: fails.append(what)

T = tempfile.mkdtemp()
for f in os.listdir(D): shutil.copy(os.path.join(D, f), T)
def bw(m, status="=== [1/7]\n  PREP-CHECK OK\nREBAKE OK: x\n"):
    open(os.path.join(T, m + "_rebake.status"), "w").write(status)
    return subprocess.run(["bash", os.path.join(HERE, "buildwarn_lines.sh"), os.path.join(T, m + "_rebake.status")], capture_output=True, text=True).stdout.strip()

f = qf.findings(T, "FR-City")
ok(f[0].startswith("FLOORNODE-CHECK FAIL 18 of 263 author path nodes have no pawn floor: n700.JumpEnd(-2682,-6606,-350)"), "City: FLOORNODE-CHECK FAIL 18 of 263 with names")
ok(f[1].startswith("HOLEPATCH-CHECK FAIL 40 invisible HolePatch colliders"), "City: HOLEPATCH-CHECK FAIL 40")
b = bw("FR-City")
ok("FLOORNODE-CHECK FAIL 18 of 263" in b and "HOLEPATCH-CHECK FAIL 40" in b and "; " in b, "City: both reach the buildwarn line of a rebake whose status has no finding")
ok(len(b) <= 300, "City: the line fits the checker's 300 characters (%d)" % len(b))
f = qf.findings(T, "FR-BrokenStreet")
ok(f == ["FLOORNODE-CHECK OK 0 of 178 author path nodes without pawn floor", "HOLEPATCH-CHECK FAIL 1 invisible HolePatch colliders in the map stand in for missing ground: (-9297,16083)"], "BrokenStreet: no floor-node finding (0 of 178); its one hole patch is reported")
b = bw("FR-BrokenStreet", "  PREP-CHECK FAIL zero_normal_meshes=3\nREBAKE OK\n")
ok(b.startswith("PREP-CHECK FAIL zero_normal_meshes=3; HOLEPATCH-CHECK FAIL 1 ") and "FLOORNODE" not in b, "BrokenStreet: status finding first, no FLOORNODE item (the OK line does not hold)")
ok(qf.findings(T, "FR-Coastal") == ["FLOORNODE-CHECK OK 0 of 149 author path nodes without pawn floor"] and bw("FR-Coastal") == "", "Coastal (no patch run, 0 nodes): no finding, empty buildwarn")
f = qf.findings(T, "FR-RuinCombat_FlagRun_Demo")
ok(f == ["SUBLEVEL-CHECK FAIL 1 streaming sublevel(s) of the source are not in the map (only the persistent level is converted): FR-Ruins_Landscape"], "RuinCombat: a streamed sublevel (FR-Ruins_Landscape) is a holding finding: %r" % f)
open(os.path.join(T, "FR-Aquarium-actors.json"), "w").write('[{"Type": "Level", "Name": "PersistentLevel"}]')
ok(not [x for x in qf.findings(T, "FR-Aquarium") if x.startswith("SUBLEVEL")], "a dump without a LevelStreaming export: no finding")
ok("SUBLEVEL-CHECK FAIL 1" in bw("FR-RuinCombat_FlagRun_Demo"), "RuinCombat: it reaches the buildwarn line")
ok(qf.findings(T, "FR-NoSuchMap") == [] and bw("FR-NoSuchMap") == "", "a map without convert statuses (found source): nothing")
f = qf.findings(T, "FR-Aquarium")
ok(f[0].startswith("FLOORNODE-CHECK FAIL 1 of 256 author path nodes have no pawn floor: n212.JumpEnd(19912,1307,-116)") and f[1].startswith("HOLEPATCH-CHECK FAIL 4 "), "Aquarium: 1 of 256 + 4 patches")

# a patch status older than the map's QA gate status is from an earlier convert: not counted
now = time.time()
open(os.path.join(T, "FR-BrokenStreet_qa.txt"), "w").write("QA-GATE: PASS\n")
os.utime(os.path.join(T, "FR-BrokenStreet_patchnf.txt"), (now - 5000, now - 5000))
ok(qf.findings(T, "FR-BrokenStreet") == ["FLOORNODE-CHECK OK 0 of 178 author path nodes without pawn floor"], "stale patch status (older than <Map>_qa.txt) is ignored")
os.utime(os.path.join(T, "FR-BrokenStreet_qa.txt"), (now - 9000, now - 9000))
ok(len(qf.findings(T, "FR-BrokenStreet")) == 2, "patch status newer than the QA gate counts")

# the report-only leg's status ("placed 0 patches"): only the floor nodes hold
open(os.path.join(T, "FR-City_patchnf.txt"), "w").write("no-floor nodes to patch: 18\nHOLEPATCH report-only: 18 no-floor nodes, 0 patched (MAPPORT_HOLEPATCH=1 = old behaviour): (1,2,3)\nplaced 0 patches\ndone\n")
f = qf.findings(T, "FR-City")
ok(len(f) == 1 and f[0].startswith("FLOORNODE-CHECK FAIL 18 of 263"), "report-only patch leg: FLOORNODE only")

# patches removed by the removal leg: the patched nodes count as floorless again
open(os.path.join(T, "FR-Aquarium_holepatch_rm.txt"), "w").write("HOLEPATCH removed=4 saved=True\ndone\n")
f = qf.findings(T, "FR-Aquarium")
ok(len(f) == 1 and f[0].startswith("FLOORNODE-CHECK FAIL 5 of 256") and "carried a hole patch" in f[0], "Aquarium after patch removal: FLOORNODE 5 of 256, no HOLEPATCH item")
open(os.path.join(T, "FR-Aquarium_holepatch_rm.txt"), "w").write("HOLEPATCH removed=0 saved=False\ndone\n")
f = qf.findings(T, "FR-Aquarium")
ok(len(f) == 1 and f[0].startswith("FLOORNODE-CHECK FAIL 1 of 256"), "removal leg found no patch in the map: no HOLEPATCH item")

# repair mode: patches removed AND the floor QA repeated after it: the new QA speaks for itself, no double count
open(os.path.join(T, "FR-Aquarium_holepatch_rm.txt"), "w").write("HOLEPATCH removed=4 saved=True\ndone\n")
_c = os.path.join(T, "FR-Aquarium_cqa.txt"); os.utime(_c, (time.time() + 60, time.time() + 60))
f = qf.findings(T, "FR-Aquarium")
ok(len(f) == 1 and f[0].startswith("FLOORNODE-CHECK FAIL 1 of 256") and "carried" not in f[0], "QA repeated after the removal: its own count only")

# landscape verdict repeated
open(os.path.join(T, "FR-Coastal_land.txt"), "w").write("LANDSCAPE-CHECK FAIL 2 of 12 height grids belong to no LandscapeComponent of the dump (placed under the landheights root)\ndone\n")
ok("LANDSCAPE-CHECK FAIL 2 of 12" in bw("FR-Coastal"), "LANDSCAPE-CHECK FAIL reaches the buildwarn line")

# the checker's acceptance (claims/<Map>/acceptfloornodes): the very sed expression of batch59_check.sh
src = open(os.path.join(HERE, "batch59_check.sh")).read()
mo = re.search(r"sed -E '([^']*)'\)\s+# FLOORACCEPT-FILTER", src)
ok(bool(mo), "batch59_check.sh carries the acceptance filter")
def accept(line):
    return subprocess.run(["sed", "-E", mo.group(1)], input=line, capture_output=True, text=True).stdout.strip()
city = "FLOORNODE-CHECK FAIL 18 of 263 author path nodes have no pawn floor: n700.JumpEnd(-2682,-6606,-350); HOLEPATCH-CHECK FAIL 40 invisible HolePatch colliders in the map stand in for missing ground: (-5445,-6435)"
ok(accept(city) == "", "acceptance removes the floor findings: nothing left")
ok(accept("PREP-CHECK FAIL zero_normal_meshes=3; " + city) == "PREP-CHECK FAIL zero_normal_meshes=3", "acceptance keeps another finding in front")
ok(accept(city + "; NAV-CHECK FAIL on_nav=0/15") == "NAV-CHECK FAIL on_nav=0/15", "acceptance keeps another finding behind")
ok(accept("FLOOR-CHECK FAIL fall=6 deep=1; BAKE-CHECK FAIL x") == "FLOOR-CHECK FAIL fall=6 deep=1; BAKE-CHECK FAIL x", "FLOOR-CHECK (the client-model guard) is not covered by this acceptance")
mo2 = re.search(r"sed -E '([^']*)'\)\s+# FLOORCHECK-ACCEPT-FILTER", src)
ok(bool(mo2), "batch59_check.sh carries the FLOOR-CHECK acceptance filter (claims/<Map>/acceptfloor)")
def accept2(line):
    return subprocess.run(["sed", "-E", mo2.group(1)], input=line, capture_output=True, text=True).stdout.strip()
fl = "FLOOR-CHECK FAIL fall=0 deep=1 high=0 of 117 [start:1]: START:Player Start(0,0,112)deep2279 (start=25 obj=2 pickup=90) tie=0 hole=0"
ok(accept2(fl) == "" and accept2("NAV-CHECK FAIL on_nav=0/15; " + fl) == "NAV-CHECK FAIL on_nav=0/15", "acceptfloor removes the FLOOR-CHECK item only")
ok(accept2(city) == city and accept(fl) == fl, "the two acceptances do not touch each other's items")

# KILLZ-CHECK / BVHULL-CHECK of the convert legs reach the buildwarn line (2026-12-25: they were in no status a worker reads)
KZF = "KILLZ-CHECK FAIL killz=-45.0 source=no nodes=30 below=30 in_author_kill_volume=0 first=(0, 0, -520)"
open(os.path.join(T, "FR-Coastal_killz.txt"), "w").write("rule=floor\n" + KZF + "\nmap saved ok=True\ndone\n")
f = qf.findings(T, "FR-Coastal")
ok(any(x.startswith("KILLZ-CHECK FAIL killz=-45.0") for x in f), "KILLZ-CHECK FAIL of <Map>_killz.txt is a finding")
ok("KILLZ-CHECK FAIL killz=-45.0" in bw("FR-Coastal"), "KILLZ-CHECK FAIL reaches the buildwarn line")
open(os.path.join(T, "FR-Coastal_killz.txt"), "w").write(KZF + "\nKILLZ-CHECK OK killz=-600.0 source=no nodes=30 below=0 in_author_kill_volume=0\n")
ok(not any("KILLZ" in x for x in qf.findings(T, "FR-Coastal")), "the LAST KILLZ-CHECK line counts (OK after FAIL: nothing)")
open(os.path.join(T, "FR-Coastal_killz.txt"), "w").write("rule=source\nmap saved ok=True\n")
ok(not any("KILLZ" in x for x in qf.findings(T, "FR-Coastal")), "no KILLZ-CHECK line (old leg): no finding here (the ready gate holds it)")
open(os.path.join(T, "FR-Coastal_bvh.txt"), "w").write("blocking volumes=6 hulls=6 faces=0\nBVHULL-CHECK FAIL 2 blocking hull(s) gave no faces: their collision is missing\ndone\n")
ok(any(x.startswith("BVHULL-CHECK FAIL 2 blocking hull") for x in qf.findings(T, "FR-Coastal")), "BVHULL-CHECK FAIL of <Map>_bvh.txt is a finding")
ok("BVHULL-CHECK FAIL 2" in bw("FR-Coastal"), "BVHULL-CHECK FAIL reaches the buildwarn line")
open(os.path.join(T, "FR-Coastal_splinebodies.txt"), "w").write("SPLINE-BODIES 1 actors 6 hulls, check failures=2\ndone\n")
ok(any(x.startswith("SPLINEBODY-CHECK FAIL 2") for x in qf.findings(T, "FR-Coastal")), "spline body guard failures are a finding")
open(os.path.join(T, "FR-Coastal_splinebodies.txt"), "w").write("SPLINE-BODIES 1 actors 6 hulls, check failures=0\ndone\n")
ok(not any(x.startswith("SPLINEBODY") for x in qf.findings(T, "FR-Coastal")), "spline body guard OK: no finding")
open(os.path.join(T, "FR-Coastal_splinebodies.txt"), "w").write("author spline components with convex bodies: 0 actors, 0 components\nSPLINE-BODIES NOT-JUDGED: no author body\nSPLINE-BODIES 0 actors 0 hulls, check failures=0\ndone\n")
ok(not any(x.startswith("SPLINEBODY") for x in qf.findings(T, "FR-Coastal")), "no author spline data: NOT-JUDGED, no finding, build goes on")
open(os.path.join(T, "FR-Coastal_splinebodies.txt"), "w").write("AUTHOR-HULL-CHECK FAIL table_2 table rise=90 at (1 2 3)\nAUTHOR-HULLS 3 component(s), check failures=1\nSPLINE-BODIES 0 actors 0 hulls, check failures=0\ndone\n")
_f = qf.findings(T, "FR-Coastal")
ok(any(x.startswith("AUTHORHULL-CHECK FAIL 1") and "table_2" in x for x in _f) and not any(x.startswith("SPLINEBODY") for x in _f), "a hull body failure is named as one, not as a spline")
os.remove(os.path.join(T, "FR-Coastal_splinebodies.txt"))
os.remove(os.path.join(T, "FR-Coastal_bvh.txt")); os.remove(os.path.join(T, "FR-Coastal_killz.txt"))

# buildwarn truncation: never across findings; the checker's accept filters run on whole findings, the display cut comes after
long = "\n".join(["  BAKE-CHECK FAIL " + ("x" * 150) + str(i) for i in range(6)] + ["  NAV-CHECK FAIL on_nav=0/15"])
b = bw("FR-Coastal", long + "\nREBAKE OK\n")
ok("; NAV-CHECK FAIL on_nav=0/15" in b and b.count("BAKE-CHECK FAIL") == 6 and len(b) > 600, "a late finding survives a long line (%d characters)" % len(b))
ok(all(len(i) <= 300 for i in b.split("; ")), "each finding is cut at 300")
b = bw("FR-Coastal", "  FLOORNODE-CHECK FAIL " + "n1(1,1,1) " * 60 + "\n  NAV-CHECK FAIL on_nav=0/15\nREBAKE OK\n")
ok("; NAV-CHECK FAIL on_nav=0/15" in b and len(b.split("; ")[0]) == 300, "a 600-character finding is cut to 300 and does not take the next one with it")
mc = re.search(r"bw=\$\(printf '%s' \"\$bw\" \| awk '[^\n]*?'\)\s+# BW-ITEM-CUT", src)
ok(bool(mc) and "cut -c1-300)" not in re.search(r"\n\s*bw=\$\(bh \"cat[^\n]*", src).group(0), "batch59_check.sh reads buildwarn without a cut and has the per-finding display cut (BW-ITEM-CUT)")
fl2 = "FLOORNODE-CHECK FAIL 18 of 263 author path nodes have no pawn floor: " + "n9(1,2,3) " * 40 + "; HOLEPATCH-CHECK FAIL 40 invisible x; NAV-CHECK FAIL on_nav=0/15"
ok(accept(fl2) == "NAV-CHECK FAIL on_nav=0/15", "the acceptance filter removes whole long floor findings and keeps the NAV finding behind them")
open(os.path.join(T, "FR-LavaGiant_bsptex.txt"), "w").write("materials used=8 dropped-below-z=0 polys=7302\nSTAIR-DECONFLICT slices=39 drop=True\ntotal tris=13514 buckets=8\nBSP-CHECK FAIL polys=7302 skipped_nan=0 skipped_stair=1204\n")
ok(qf.findings(T, "FR-LavaGiant") == ["BSP-CHECK FAIL polys=7302 skipped_nan=0 skipped_stair=1204"], "LavaGiant: a BSP poly left out of the shell is a finding")
open(os.path.join(T, "FR-Ok_bsptex.txt"), "w").write("BSP-CHECK OK polys=10 skipped_nan=0 skipped_stair=0\n")
ok(qf.findings(T, "FR-Ok") == [], "BSP-CHECK OK: no finding")
ok('BSP-CHECK' in open(os.path.join(HERE, "rebuild_bsp_textured.py")).read() and 'SKIPPED["stair"] > 0' in open(os.path.join(HERE, "rebuild_bsp_textured.py")).read(), "rebuild_bsp_textured.py writes BSP-CHECK and fails on any stair-dropped poly")
open(os.path.join(T, "FR-Inv_floorcheck.txt"), "w").write("FLOOR-CHECK OK points=9\nSLOT-CHECK FAIL 1 of 40 visible mesh components draw without a material: COLLISION_Landscape(no slot,1587600 verts) (default grid material on other meshes: 0)\ndone\n")
ok(qf.findings(T, "FR-Inv") == ["SLOT-CHECK FAIL 1 of 40 visible mesh components draw without a material: COLLISION_Landscape(no slot,1587600 verts) (default grid material on other meshes: 0)"], "a landscape mesh without a slot is a finding")
open(os.path.join(T, "FR-Inv2_floorcheck.txt"), "w").write("SLOT-CHECK OK 40 visible mesh components, every slot set (default grid material on other meshes: 2)\n")
ok(qf.findings(T, "FR-Inv2") == [], "SLOT-CHECK OK: no finding")
shutil.rmtree(T)
print("%d failed" % len(fails)); sys.exit(1 if fails else 0)
