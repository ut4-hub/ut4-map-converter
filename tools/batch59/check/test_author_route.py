#!/usr/bin/env python3
"""Tests of author_route.py (offline, stdlib): python3 tools/batch59/check/test_author_route.py - exit 0 when every case passes.
Real maps: set AUTHOR_ROUTE_SRC to a folder of map sources (<Map>/bundle/level/nav.json.gz + <Map>/mapsrc/map.json); then FR-Platforms must be NO,
FR-LavaGiant and FR-EternalCave-V5 YES when those folders are there."""
import os, sys, traceback
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
import author_route as A

CASES = []
def case(f): CASES.append(f); return f
P = "Nav."

def nav(nodes):
    """nodes: {name: dict(pois=[...], paths=[(end, kind, rz)], start=(x,y,z))} -> nav.json structure"""
    sub = []
    for n, d in nodes.items():
        specs, paths = [], []
        for i, (e, kind, rz) in enumerate(d.get("paths", [])):
            ref = None
            if kind != "walk":
                sid = "%s%s.UTReachSpec_%s_%d" % (P, n, kind, i); ref = {"$ref": sid}
                pr = {"RequiredJumpZ": rz}
                if "start" in d: pr["JumpStart"] = dict(zip("XYZ", d["start"]))
                specs.append({"id": sid, "class": "/Script/UT.UTReachSpec_" + kind, "props": pr})
            paths.append({"End": {"$ref": P + e}, "Spec": ref})
        if "start" in d and not specs:
            specs.append({"id": "%s%s.UTReachSpec_HighJump_x" % (P, n), "class": "/Script/UT.UTReachSpec_HighJump", "props": {"JumpStart": dict(zip("XYZ", d["start"]))}})
        sub.append({"id": P + n, "class": "UTPathNode", "props": {"Paths": paths, "POIs": [{"$ref": q} for q in d.get("pois", [])]}, "sub": specs})
    return {"objects": [{"class": "x"}, {"class": "/Script/UT.UTRecastNavMesh", "sub": sub}]}

def mapjson(mode="blitz", flag=(0, 0, 0), deliv=(5000, 0, 0), starts=((10, 0, 0),)):
    def act(i, c, p): return {"id": i, "class": c, "props": {"RootComponent": {"$ref": i + ".R"}}, "sub": [{"id": i + ".R", "props": {"RelativeLocation": dict(zip("XYZ", p))}}]}
    if mode == "blitz":
        a = [act("Spawner", "/Script/UT.UTBlitzFlagSpawner_C", flag), act("Deliver", "/Script/UT.UTBlitzDeliveryPoint_C", deliv)]
    else:
        a = [act("UTRedFlagBase", "/Script/UT.UTCTFFlagBase", flag), act("UTBlueFlagBase", "/Script/UT.UTCTFFlagBase", deliv)]
    a += [act("S%d" % i, "/Script/UT.UTTeamPlayerStart", p) for i, p in enumerate(starts)]
    return {"actors": a}

def run(nodes, **kw):
    mk = kw.pop("map", None) or mapjson(**kw.pop("mj", {}))
    return A.evaluate(nav(nodes), mk, **kw)

@case
def blitz_classes_without_the_C_suffix():
    """FR-MiddlePoint's objectives are UTBlitzFlagSpawner / UTBlitzDeliveryPoint (no _C): they are found, not NA"""
    mk = mapjson()
    for a in mk["actors"]:
        a["class"] = a["class"].replace("_C", "")
    d = A.evaluate(nav({"A": dict(pois=["Spawner"], paths=[("B", "walk", 0)]), "B": dict(pois=["Deliver"])}), mk)
    assert d["verdict"].startswith("YES"), d

@case
def walk_route_yes():
    d = run({"A": dict(pois=["Spawner"], paths=[("B", "walk", 0)], start=(0, 0, 0)), "B": dict(paths=[("C", "walk", 0)]), "C": dict(pois=["Deliver"])})
    assert d["verdict"] == "YES" and d["flag"] == "A(poi)" and d["deliv"] == "C(poi)", d

@case
def sealed_room_no_exact_match():
    d = run({"A": dict(pois=["Spawner"], paths=[("B", "walk", 0)]), "B": dict(), "C": dict(pois=["Deliver"])})
    assert d["verdict"] == "NO" and d["unlimited"] == "no", d

@case
def team_link_counts():
    d = run({"A": dict(pois=["Spawner"], paths=[("D", "walk", 0)]), "D": dict(paths=[("C", "Team", 0)]), "C": dict(pois=["Deliver"])})
    assert d["verdict"] == "YES", d

@case
def highjump_limit():
    n = {"A": dict(pois=["Spawner"], paths=[("C", "HighJump", 2500)]), "C": dict(pois=["Deliver"])}
    d = run(n)
    assert d["verdict"] == "NO" and d["unlimited"] == "yes", d      # needs equipment: not a normal route, but the author's graph does join them
    n["A"]["paths"] = [("C", "HighJump", 1000)]
    assert run(n)["verdict"] == "YES-SPECIAL"                       # between the normal jump and the dodge jump
    n["A"]["paths"] = [("C", "HighJump", 500)]
    assert run(n)["verdict"] == "YES"

@case
def weak_match_is_never_a_plain_no():
    # no POI on the objectives: nodes matched by position only; the delivery is 3000 uu from the nearest node
    n = {"A": dict(paths=[("B", "walk", 0)], start=(0, 0, 0)), "B": dict(start=(100, 0, 0)), "C": dict(start=(2000, 0, 0))}
    d = run(n, mj=dict(deliv=(5000, 0, 0)))
    assert d["verdict"] == "NA" and "weak" in d["why"], d
    d = run(n, mj=dict(deliv=(2050, 0, 0)))                         # close: a strong position match, not reachable -> NO
    assert d["verdict"] == "NO", d

@case
def weak_yes_is_marked():
    n = {"A": dict(paths=[("B", "walk", 0)], start=(0, 0, 0)), "B": dict(start=(100, 0, 0))}
    d = run(n, mj=dict(deliv=(900, 0, 0)))                          # delivery matched by position at 800 uu: weak, but reachable
    assert d["verdict"] == "YES-WEAK", d

@case
def ctf_both_legs():
    n = {"A": dict(pois=["UTRedFlagBase"], paths=[("B", "walk", 0)]), "B": dict(pois=["UTBlueFlagBase"])}
    d = run(n, mj=dict(mode="ctf"))
    assert d["verdict"] == "NO" and "B>A:no" in d["legs"] and "A>B:yes" in d["legs"], d     # one-way: the return leg fails
    n["B"]["paths"] = [("A", "walk", 0)]
    assert run(n, mj=dict(mode="ctf"))["verdict"] == "YES"

@case
def no_graph_or_no_objective_is_na():
    assert A.evaluate({"objects": []}, mapjson(), name="x")["verdict"] == "NA"
    assert A.evaluate(nav({"A": dict()}), {"actors": []}, name="x")["verdict"] == "NA"

@case
def line_has_no_path_or_host():
    l = A.line(run({"A": dict(pois=["Spawner"], paths=[("B", "walk", 0)]), "B": dict(pois=["Deliver"])}))
    assert l.startswith("AUTHOR-ROUTE YES map=") and "legs=" in l and "limit=730" in l, l

@case
def attached_root_without_location_uses_the_world_position():
    """U-Party: the flag spawner's DummyRoot is attached to a scaled, rotated house mesh and has no RelativeLocation of its own; the delivery point sits on an attached root with an offset.  Both must resolve to world positions (not NA)."""
    house = {"id": "House_0", "class": "/Script/Engine.StaticMeshActor", "props": {"RootComponent": {"$ref": "House_0.C"}},
             "sub": [{"id": "House_0.C", "props": {"RelativeLocation": {"X": 0.0, "Y": 27682.25, "Z": -20.0}, "RelativeRotation": {"Pitch": 0.0, "Yaw": -90.0, "Roll": 0.0}, "RelativeScale3D": {"X": 6.0, "Y": 6.0, "Z": 3.0}}}]}
    def act(i, c, loc):
        pr = {"AttachParent": {"$ref": "House_0.C"}, "RelativeRotation": {"Pitch": 0.0, "Roll": 0.0, "Yaw": 0.0}, "RelativeScale3D": {"X": 0.5, "Y": 0.5, "Z": 0.5}}
        if loc: pr["RelativeLocation"] = dict(zip("XYZ", loc))
        return {"id": i, "class": c, "props": {"RootComponent": {"$ref": i + ".R"}}, "sub": [{"id": i + ".R", "props": pr}]}
    mk = {"actors": [house, act("UTRedFlagBase_1", "/Game/X/UTBlitzFlagSpawner.UTBlitzFlagSpawner_C", None),
                     act("UTBlueFlagBase_1", "/Game/X/UTBlitzDeliveryPoint.UTBlitzDeliveryPoint_C", (100.0, 0.0, 0.0))]}
    mode, ob, _ = A.objectives(mk)
    f, d = ob["flag"][1], ob["deliv"][1]
    assert f is not None and d is not None, ob
    assert all(abs(a - b) < 0.01 for a, b in zip(f, (0.0, 27682.25, -20.0))), f
    # +100 local X, parent scale 6, parent yaw -90: world X axis maps to -Y -> (0, 27682.25 - 600, -20)
    assert all(abs(a - b) < 0.01 for a, b in zip(d, (0.0, 27682.25 - 600.0, -20.0))), d
    r = A.evaluate(nav({"A": dict(pois=["UTRedFlagBase_1"], paths=[("B", "walk", 0)]), "B": dict(pois=["UTBlueFlagBase_1"])}), mk)
    assert r["verdict"].startswith("YES"), r

@case
def real_maps():
    root = os.environ.get("AUTHOR_ROUTE_SRC")
    if not root:
        return
    want = {"FR-Platforms": "NO", "FR-LavaGiant": "YES", "FR-EternalCave-V5": "YES"}
    for m, v in want.items():
        d = os.path.join(root, m)
        if not os.path.isdir(d):
            continue
        got = A.evaluate(A._load(os.path.join(d, "bundle", "level", "nav.json.gz")), A._load(os.path.join(d, "mapsrc", "map.json")), 730.0, 600.0, m)
        assert got["verdict"].split("-")[0] == v, (m, got)

if __name__ == "__main__":
    bad = 0
    for f in CASES:
        try: f(); print("ok  ", f.__name__)
        except Exception: bad += 1; print("FAIL", f.__name__); traceback.print_exc()
    print("%d of %d cases passed" % (len(CASES) - bad, len(CASES))); sys.exit(1 if bad else 0)
