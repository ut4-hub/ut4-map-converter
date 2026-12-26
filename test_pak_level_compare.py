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
# the file the steps write (loss_ok.py): exact names, class falls covered only by the listed actors
import tempfile, loss_ok
class C:
    def __init__(s, n): s.n = n
    def get_name(s): return s.n
    def get_class(s): return s
    def get_actor_label(s): return "RESTORED_" + s.n
d0 = tempfile.mkdtemp(); f = os.path.join(d0, "FR-X-loss-ok.txt"); open(f, "w").close()
os.environ["MAPPORT_LOSS_OK"] = f
loss_ok.removed(C("A2"), "fix_x", "dup"); os.environ.pop("MAPPORT_LOSS_OK"); loss_ok.removed(C("A9"), "fix_x", "not written without the variable")
assert [r[0] for r in loss_ok.read(f)] == ["A2"] and loss_ok.read(f)[0][3:] == ("fix_x", "dup")
keep, drop = P.allowed(lost, f)
assert any("actor A2" in x for x in drop) and any("A1.SMC0 lost" in k for k in keep), (keep, drop)   # A1 not listed: stays a loss
# prefix names do not match: A2 must not allow A22
assert P.allowed(["actor A22 (with 1 mesh component(s)) is gone"], f)[1] == []
# an empty file allows nothing (job start)
open(f, "w").close(); assert P.allowed(lost, f)[1] == []
print("ok")
