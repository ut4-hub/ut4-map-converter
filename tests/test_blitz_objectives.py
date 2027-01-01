"""python3 test_blitz_objectives.py  (pure Python)"""
import blitz_objectives as bo

def actor(name, cls, root_i, team=None, typ="UObject"):
    p = {"RootComponent": {"ObjectName": "SceneComponent'X'", "ObjectPath": "/Game/M.%d" % root_i}}
    if team is not None: p["TeamNum"] = team
    return {"Type": typ, "Name": name, "Outer": "PersistentLevel", "Properties": p, "ClassPath": cls}
def root(x, y, z, yaw=0.0):
    return {"Type": "SceneComponent", "Name": "DummyRoot", "Outer": "x",
            "Properties": {"RelativeLocation": {"X": x, "Y": y, "Z": z}, "RelativeRotation": {"Pitch": 0, "Yaw": yaw, "Roll": 0}}}
SP = "/Game/RestrictedAssets/Proto/UT3_Pickups/Flag/UTBlitzFlagSpawner.UTBlitzFlagSpawner_C"
DP = "/Game/RestrictedAssets/Proto/UT3_Pickups/Flag/UTBlitzDeliveryPoint.UTBlitzDeliveryPoint_C"

# FR-andAction: Blitz classes under the author's names UTRedFlagBase_4 / UTBlueFlagBase_5
ex = [root(-7.1, 7513.6, 250.0, -90), root(0, -1750, 300, 90), actor("UTRedFlagBase_4", SP, 0), actor("UTBlueFlagBase_5", DP, 1),
      {"Type": "StaticMeshComponent", "Name": "FlagBase", "Outer": "UTRedFlagBase_4", "Properties": {}}]
t = bo.objectives(ex)
assert [o["name"] for o in t["spawner"]] == ["UTRedFlagBase_4"] and t["spawner"][0]["loc"] == (-7.1, 7513.6, 250.0), t
assert [o["name"] for o in t["delivery"]] == ["UTBlueFlagBase_5"] and t["delivery"][0]["rot"][1] == 90, t
# old dumps: class only in Type, name as the class
t2 = bo.objectives([root(1, 2, 3), actor("UTBlitzFlagSpawner_30", None, 0, typ="UTBlitzFlagSpawner_C")])
assert len(t2["spawner"]) == 1 and not t2["delivery"]
# a component named like the class is not an actor
assert bo.objectives([{"Type": "UTBlitzFlagSpawner_C", "Name": "x", "Outer": "SomeActor", "Properties": {}}]) == {"spawner": [], "delivery": []}

# restored actors at the source transform are kept; the pair at another map's coordinates is removed
live = [{"id": "r", "kind": "spawner", "loc": (-7.1, 7513.6, 250.0)}, {"id": "b", "kind": "delivery", "loc": (0, -1750, 300)},
        {"id": "fr", "kind": "spawner", "loc": (0, 9500, 1500)}, {"id": "fb", "kind": "delivery", "loc": (0, -8400, 512)}]
keep, spawn, remove = bo.plan(t, live)
assert [k[1] for k in keep] == ["r", "b"] and not spawn and remove == ["fr", "fb"], (keep, spawn, remove)
# nothing live: both are spawned from the dump
keep, spawn, remove = bo.plan(t, [])
assert not keep and [s[0] for s in spawn] == ["spawner", "delivery"] and not remove
# two authored delivery points (FR-CYA) both stay
t3 = bo.objectives([root(0, 0, 0), root(5, 5, 5), root(9, 9, 9), actor("S", SP, 0), actor("D1", DP, 1), actor("D2", DP, 2)])
keep, spawn, remove = bo.plan(t3, [{"id": "d", "kind": "delivery", "loc": (5, 5, 5)}])
assert len(keep) == 1 and len(spawn) == 2 and not remove
assert bo.verdict(t3, {"spawner": 1, "delivery": 2}) == (True, "spawner=1 delivery=2 from=source (as authored: the source itself has 1 spawner(s) and 2 delivery point(s))")
assert bo.verdict(t, {"spawner": 1, "delivery": 1}) == (True, "spawner=1 delivery=1 from=source")
# a restored objective the floor-snap leg lifted (12-21 uu observed) is still the source's: kept, never replaced
keep, spawn, remove = bo.plan(t, [{"id": "r", "kind": "spawner", "loc": (-7.1, 7513.6, 266.0)}, {"id": "b", "kind": "delivery", "loc": (0, -1750, 321)}])
assert [k[1] for k in keep] == ["r", "b"] and not spawn and not remove, (keep, spawn, remove)
# ... but not one that is somewhere else in XY, or a floor away in Z
keep, spawn, remove = bo.plan(t, [{"id": "r", "kind": "spawner", "loc": (-7.1, 7520.0, 250.0)}, {"id": "b", "kind": "delivery", "loc": (0, -1750, 600)}])
assert not keep and len(spawn) == 2 and remove == ["r", "b"]
# FR-City: two delivery actors at the author's XY (z 265 exact and a second one at z 277): the exact one stays, the other goes
c = bo.objectives([root(10, 20, 30), root(100, 200, 265), actor("S", SP, 0), actor("UTBlitzDeliveryPoint_0", DP, 1)])
keep, spawn, remove = bo.plan(c, [{"id": "s", "kind": "spawner", "loc": (10, 20, 30)}, {"id": "c1", "kind": "delivery", "loc": (100, 200, 277)},
                                  {"id": "d0", "kind": "delivery", "loc": (100, 200, 265)}])
assert [k[1] for k in keep] == ["s", "d0"] and not spawn and remove == ["c1"], (keep, spawn, remove)
assert bo.verdict(t, {"spawner": 2, "delivery": 2})[0] is False
assert bo.verdict({"spawner": [], "delivery": []}, {"spawner": 0, "delivery": 0})[0] is False
# game type: the mapsrc gametype when given, else the name prefix
assert bo.game_type("FR-Fort5") == "FR" and bo.game_type("CTF-Face2-UT99_metal-4") == "CTF" and bo.game_type("DM-Mik14b") == "OTHER"
assert bo.game_type("Face2", "CTF") == "CTF" and bo.game_type("CTF-Odd", "FlagRun") == "FR" and bo.game_type("NoPrefix") == "OTHER"
# CTF bases by class; a Blitz spawner the author NAMED UTRedFlagBase_4 is not a CTF base
RB = "/Game/RestrictedAssets/Proto/UT3_Pickups/Flag/UTRedFlagBase.UTRedFlagBase_C"
BB = "/Game/RestrictedAssets/Proto/UT3_Pickups/Flag/UTBlueFlagBase.UTBlueFlagBase_C"
fb = bo.flag_bases([root(1, 2, 3), root(4, 5, 6), actor("RedBase", RB, 0), actor("Whatever", BB, 1)] + ex)
assert [o["name"] for o in fb["red"]] == ["RedBase"] and fb["blue"][0]["loc"] == (4.0, 5.0, 6.0), fb
assert bo.flag_bases(ex) == {"red": [], "blue": []}
assert bo.ctf_verdict({"red": 1, "blue": 1}, {"red": 1, "blue": 1}, 2) == (True, "red=1 blue=1 on_nav=2/2")
assert bo.ctf_verdict(None, {"red": 1, "blue": 1}, 2)[0] is True
assert bo.ctf_verdict({"red": 1, "blue": 1}, {"red": 2, "blue": 1}, 3) == (False, "red=2 blue=1 on_nav=3/3 (want red=1 blue=1)")
assert bo.ctf_verdict({"red": 1, "blue": 1}, {"red": 1, "blue": 1}, 1)[0] is False
assert bo.ctf_verdict({"red": 1, "blue": 1}, {"red": 0, "blue": 0}, 0)[0] is False
print("ok")

# FR-U-Party: the spawner's root has no RelativeLocation and hangs on another actor's component (House_0): world transform from the chain
def comp(name, props): return {"Type": "SceneComponent", "Name": name, "Outer": "x", "Properties": props}
ex3 = [comp("HouseMesh", {"RelativeLocation": {"X": 1000, "Y": 2000, "Z": 300}, "RelativeRotation": {"Pitch": 0, "Yaw": 90, "Roll": 0}}),
       comp("DummyRoot", {"AttachParent": {"ObjectName": "StaticMeshComponent'M:PersistentLevel.House_0.StaticMeshComponent0'", "ObjectPath": "/Game/M.0"}, "RelativeLocation": {"X": 100, "Y": 0, "Z": 10}}),
       actor("UTRedFlagBase_1", SP, 1)]
t3 = bo.objectives(ex3)
assert len(t3["spawner"]) == 1, t3
l = t3["spawner"][0]["loc"]; assert abs(l[0] - 1000) < 0.01 and abs(l[1] - 2100) < 0.01 and abs(l[2] - 310) < 0.01, l      # +100 along the parent's yaw 90 = +Y
assert abs(t3["spawner"][0]["rot"][1] - 90) < 0.01
ex4 = [comp("DummyRoot", {}), actor("UTRedFlagBase_1", SP, 0)]
assert bo.objectives(ex4)["spawner"] == [], "no transform and no parent: still not usable"
print("blitz_objectives: attached root ok")

# BP_CTFFlagBase: one class for both teams, the team is TeamNum (not saved when 0); it was counted as no base at all (red=0 blue=0 on working maps)
CB = "/Game/RestrictedAssets/Proto/UT3_Pickups/Flag/BP_CTFFlagBase.BP_CTFFlagBase_C"
blue = actor("BP_CTFFlagBase_2", CB, 1); red = actor("BP_CTFFlagBase2", CB, 0); red["Properties"].pop("TeamNum", None); blue["Properties"]["TeamNum"] = 1
fb = bo.flag_bases([root(1, 2, 3), root(4, 5, 6), red, blue] + ex)
assert [o["name"] for o in fb["red"]] == ["BP_CTFFlagBase2"] and [o["name"] for o in fb["blue"]] == ["BP_CTFFlagBase_2"], fb
assert bo.base_kind_of_class("BP_CTFFlagBase_C", 0) == "red" and bo.base_kind_of_class("BP_CTFFlagBase_C", 1) == "blue"
print("blitz_objectives: BP_CTFFlagBase ok")
