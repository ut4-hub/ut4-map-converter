"""collision_verdict.word and the gate reading of a NOT-JUDGED collision file (no engine)."""
import importlib.util, os, tempfile, shutil
H = os.path.dirname(os.path.abspath(__file__))
def load(rel, name):
    sp = importlib.util.spec_from_file_location(name, os.path.join(H, rel)); m = importlib.util.module_from_spec(sp); sp.loader.exec_module(m); return m
V = load("collision_verdict.py", "cv"); G = load("gates/blitz_gates.py", "bg")
assert V.word(0, 0, 276) == "PASS" and V.word(2, 0, 276) == "FAIL" and V.word(0, 0, 0) == "NOT-JUDGED" and V.word(3, 0, 0) == "FAIL"
T = tempfile.mkdtemp()
try:
    open(os.path.join(T, "FR-X_cqa.txt"), "w").write("QA-COLLISION: NOT-JUDGED no author points nodes_nofloor=0/0 reach_fail=0/0\\n".replace("\\n", "\n"))
    g4, g5 = G.gates_from_cqa(T, "FR-X")
    assert g4["status"] == "COULD-NOT-VERIFY" and g5["status"] == "COULD-NOT-VERIFY", (g4, g5)
    open(os.path.join(T, "FR-X_cqa.txt"), "w").write("QA-COLLISION: PASS nodes_nofloor=0/12 grid_passthrough=0 reach_fail=0/30\n")
    g4, g5 = G.gates_from_cqa(T, "FR-X"); assert g4["status"] == "PASS" and g5["status"] == "PASS"
finally: shutil.rmtree(T)
print("ok")
