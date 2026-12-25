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
assert bo.verdict(t3, {"spawner": 1, "delivery": 2}) == (True, "spawner=1 delivery=2 from=source")
assert bo.verdict(t, {"spawner": 2, "delivery": 2})[0] is False
assert bo.verdict({"spawner": [], "delivery": []}, {"spawner": 0, "delivery": 0})[0] is False
print("ok")
