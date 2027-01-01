import os, sys
sys.path.insert(0, os.environ.get("MAPPORT_SCRIPTS") or os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "lib"))
import launchers as L

EX = [{"Type": "ComponentDelegateBinding", "Name": "B", "Properties": {"ComponentDelegateBindings": [{"DelegatePropertyName": "OnComponentBeginOverlap"}]}},
      {"Type": "ObjectProperty", "Name": "K2Node_DynamicCast_AsUTCharacter"},
      {"Type": "FreeJump_C", "Name": "Default__FreeJump_C", "Properties": {"Boost": {"X": -1200.0, "Y": 100.0, "Z": 2000.0}}}]
assert L.launch_variable(EX) == ("Boost", (-1200.0, 100.0, 2000.0))
assert L.launch_variable(EX[1:]) is None and L.launch_variable([EX[0], EX[2]]) is None

class D:                       # class dumps
    def get(self, cp): return type("C", (), {"ex": EX})()
A = {"class": "/Game/x.FreeJump_C", "actor_props": {"Boost": {"X": 0.0, "Y": -500.0, "Z": 2300.0}},
     "comps": [{"class": "/Script/Engine.BoxComponent", "props": {"BoxExtent": {"X": 16, "Y": 16, "Z": 16}},
                "world": {"loc": [1, 2, 3], "scale": [5, 5, 5]}}]}
r = L.launch_of(A, D())
assert r["velocity"] == (0.0, -500.0, 2300.0) and r["extent"] == (80.0, 80.0, 80.0) and r["loc"] == (1, 2, 3)
for v in ((1920.0, 0.0, 2000.0), (0.0, 0.0, 2380.0), (770.0, -659.0, 1280.0)):
    (x, y, z), t = L.pad_values(v)           # the engine's own formula gives the velocity back
    got = (x / t, y / t, z / t + 0.5 * 980.0 * t)
    assert max(abs(a - b) for a, b in zip(got, v)) < 1e-6, got
assert L.launch_of(dict(A, comps=[]), D()) is None
print("test_launchers OK")
