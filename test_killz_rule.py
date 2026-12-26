"""test_killz_rule.py -- python3 test_killz_rule.py
The KillZ decision (killz_rule.py) on inputs RECORDED from built maps (test_killz_rule.json: <Map>_killz.txt floor + margin,
<Map>_oow.txt geometry KillZ, <Map>-actors.json source KillZ + volume hull z ranges; host-a/host-b, 2026-12-25 03:05Z),
plus the dump readers on a synthetic dump.  Prints old -> new per map."""
import json, os, sys
import killz_rule as K

HERE = os.path.dirname(os.path.abspath(__file__))
fail = []
def check(cond, what):
    if not cond:
        fail.append(what); print("FAIL " + what)

print("%-18s %-6s %8s %8s %9s %8s %-28s %s" % ("map", "host", "srcKZ", "floor", "old", "new", "rule", "lowest liquid bottom"))
for r in json.load(open(os.path.join(HERE, "test_killz_rule.json"))):
    old = K.decide_old(r["floor"], r["margin"])
    new, reason, notes = K.decide(r["floor"], r["margin"], r["src_killz"], r["volumes"])
    liq = [v["zmin"] for v in r["volumes"] if K.is_liquid_type(v["type"])]
    low = min(liq) if liq else None
    print("%-18s %-6s %8s %8.0f %9.0f %8.0f %-28s %s" % (r["map"], r["host"], "-" if r["src_killz"] is None else "%.0f" % r["src_killz"],
          r["floor"], old, new, reason[:28], "none" if low is None else "%.0f" % low))
    check(old == r["recorded_killz"], "%s: old rule reproduces the recorded KillZ %s (got %s)" % (r["map"], r["recorded_killz"], old))
    check(abs(new - r["expect_new"]) < 1e-3, "%s: new KillZ %s, expected %s" % (r["map"], new, r["expect_new"]))
    if r["src_killz"] is None:
        check(new <= old, "%s: the fall-through net never moves up" % r["map"])
        check(low is None or new < low, "%s: KillZ below every liquid bottom" % r["map"])
        check(new == old or low is not None, "%s: unchanged without liquid volumes" % r["map"])
        check(r["geom_killz"] is None or new >= r["geom_killz"], "%s: not below the geometry KillZ of fix_out_of_world" % r["map"])
    else:
        check(new == r["src_killz"], "%s: source KillZ wins" % r["map"])

# classes
for t, want in (("UTWaterVolume", True), ("UTPainVolume", True), ("PainCausingVolume", True), ("PhysicsVolume", True),
                ("KillZVolume", False), ("UTKillZVolume", False), ("UTGameVolume", False), ("BlockingVolume", False),
                ("DefaultPhysicsVolume", False), ("PostProcessVolume", False), ("MyLavaVolume_C", True)):
    check(K.is_liquid_type(t) is want, "is_liquid_type(%s) is %s" % (t, want))

# dump readers: a 200x200x100 box hull, scaled z*2, pitched 90 degrees, at z=-1000
hull = [{"X": x, "Y": y, "Z": z} for x in (-100, 100) for y in (-100, 100) for z in (-50, 50)]
def dump(ws_props, rot):
    return [
        {"Type": "UTWorldSettings", "Name": "UTWorldSettings", "Outer": "PersistentLevel", "Properties": ws_props},
        {"Type": "UTWaterVolume", "Name": "W", "Outer": "PersistentLevel", "Properties": {"BrushComponent": {"ObjectPath": "M.2"}}},
        {"Type": "BrushComponent", "Name": "BrushComponent0", "Properties": {
            "RelativeLocation": {"X": 0, "Y": 0, "Z": -1000}, "RelativeScale3D": {"X": 1, "Y": 1, "Z": 2},
            "RelativeRotation": rot, "BrushBodySetup": {"ObjectPath": "M.3"}}},
        {"Type": "BodySetup", "Name": "BodySetup", "Properties": {"AggGeom": {"ConvexElems": [{"VertexData": hull}]}}},
        {"Type": "KillZVolume", "Name": "K", "Outer": "PersistentLevel", "Properties": {}},
    ]
d = dump({"bAllowSideSwitching": True}, {})
check(K.source_killz(d) == (None, False), "no KillZ property = engine default, not authored")
check(K.source_killz(dump({"KillZ": -250.0}, {})) == (-250.0, True), "KillZ property = the source's own")
check(K.source_killz(dump({"KillZ": 0.0}, {})) == (0.0, True), "KillZ 0.0 in the dump is still the source's own")
v = K.dump_volumes(d)
check([x["name"] for x in v] == ["W", "K"] and v[0]["liquid"] and not v[1]["liquid"], "liquid and KillZ volumes listed")
check(abs(v[0]["zmin"] + 1100) < 1e-6 and abs(v[0]["zmax"] + 900) < 1e-6, "scaled hull z range %s..%s" % (v[0]["zmin"], v[0]["zmax"]))
check(v[1]["zmin"] is None, "volume without hull has no box")
v = K.dump_volumes(dump({}, {"Pitch": 90.0}))
check(abs(v[0]["zmin"] + 1100) < 1e-6 and abs(v[0]["zmax"] + 900) < 1e-6, "pitch 90: x extent 100 becomes the z extent (%s..%s)" % (v[0]["zmin"], v[0]["zmax"]))
v = K.dump_volumes(dump({}, {"Roll": 90.0, "Yaw": 30.0}))
check(abs(v[0]["zmin"] + 1100) < 1e-6, "roll 90: y extent 100 becomes the z extent (%s)" % v[0]["zmin"])
# decisions on edge inputs
check(K.decide(None, 120, None, [])[0] is None, "no evidence -> None (the leg stops)")
check(K.decide(None, 120, None, [{"type": "UTWaterVolume", "name": "w", "zmin": -500.0}])[0] == -620.0, "liquid only")
check(K.decide(100.0, 120, None, [{"type": "KillZVolume", "name": "k", "zmin": -9000.0}])[0] == -20.0, "a KillZVolume does not move KillZ")
check(K.decide(100.0, 120, None, [{"type": "UTWaterVolume", "name": "w", "zmin": 300.0}])[0] == -20.0, "liquid above the floor: floor rule")
check(K.decide(100.0, 120, None, [{"type": "UTWaterVolume", "name": "w", "zmin": -500.0}], 300)[0] == -800.0, "own liquid margin")
print("FAILED %d" % len(fail) if fail else "OK")
sys.exit(1 if fail else 0)
