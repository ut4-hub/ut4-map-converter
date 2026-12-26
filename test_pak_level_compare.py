"""pak_level_compare.compare: what counts as a loss.  Stand-in describe(); no pak, no engine."""
import collections, importlib.util, os, sys
H = os.path.dirname(os.path.abspath(__file__))
sp = importlib.util.spec_from_file_location("plc", os.path.join(H, "pak_level_compare.py")); P = importlib.util.module_from_spec(sp); sp.loader.exec_module(P)

def run(old, new, allow=None):
    D = {"old": old, "new": new}; P.level = lambda pak, mp: pak; P.describe = lambda d: D[d]
    return P.compare("old", "new", "FR-X")

def d(classes, meshes): return (collections.Counter(classes), meshes)
base = d({"StaticMeshActor": 3, "UTPathNode": 400, "UTReachSpec_JumpPad": 4},
         {"A1": [("SMC0", ("SM_a",))], "A2": [("SMC0", ("SM_b",))], "A3": [("SMC0", ("SM_c",))]})
# nothing lost, navigation smaller, a mesh replaced: no loss
new = d({"StaticMeshActor": 3, "UTPathNode": 364, "UTReachSpec_JumpPad": 3, "Extra": 2},
        {"A1": [("SMC0", ("SM_a",))], "A2": [("SMC0", ("SM_b2",))], "A3": [("SMC0", ("SM_c",))]})
lost, info, a, b = run(base, new); assert not lost, lost
assert any("UTPathNode" in i for i in info) and any("replaced by SM_b2" in i for i in info), info
# an actor gone, a component without any mesh, a class falling = loss, with names
new = d({"StaticMeshActor": 2, "UTPathNode": 400}, {"A1": [("SMC0", ())], "A3": [("SMC0", ("SM_c",))]})
lost, info, a, b = run(base, new); t = "\n".join(lost)
assert "class StaticMeshActor: 3 -> 2" in t and "A2" in t and "A1.SMC0 lost its mesh SM_a" in t, t
# a name the repair removed on purpose is allowed
import tempfile
f = tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False); f.write("# duplicates\nA2\nclass StaticMeshActor\n"); f.close()
keep, drop = P.allowed(lost, f.name); os.unlink(f.name)
assert all("A2" not in k and "class StaticMeshActor" not in k for k in keep) and len(drop) == 2, (keep, drop)
print("ok")
