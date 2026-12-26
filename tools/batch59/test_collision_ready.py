"""test_collision_ready.py: collision_ready.gate / count with a fake unreal (no editor)."""
import os, sys, types
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
import collision_ready as cr

class CE: QUERY_AND_PHYSICS = "qp"; QUERY_ONLY = "q"; PHYSICS_ONLY = "p"; NO_COLLISION = "n"
class G:
    def __init__(s, n): s.n = n
    def get_editor_property(s, k): return [1] * s.n if k == "box_elems" else []
class BS:
    def __init__(s, shapes, flag="CTF_USE_SIMPLE_AND_COMPLEX"): s.g = G(shapes); s.f = flag
    def get_editor_property(s, k): return s.g if k == "agg_geom" else s.f
class SM:
    def __init__(s, bs): s.bs = bs
    def get_editor_property(s, k): return s.bs
    def get_name(s): return "SM_x"
class BI:
    def __init__(s, ce): s.ce = ce
    def get_editor_property(s, k): return s.ce
class Comp:
    def __init__(s, sm, ce=CE.QUERY_AND_PHYSICS): s.sm = sm; s.ce = ce
    def get_editor_property(s, k): return s.sm if k == "static_mesh" else BI(s.ce)
class Act:
    def __init__(s, *c): s.c = c
    def get_components_by_class(s, k): return list(s.c)
class SMC: pass
U = types.SimpleNamespace(StaticMeshComponent=SMC, CollisionEnabled=CE, AutomationLibrary=types.SimpleNamespace(finish_loading_before_screenshot=lambda: None))
fail = 0
def ok(n, c):
    global fail
    print(("PASS " if c else "FAIL ") + n); fail += (not c)

good = Act(Comp(SM(BS(1)))); bad = Act(Comp(SM(BS(0)))); nobs = Act(Comp(SM(None))); cx = Act(Comp(SM(BS(0, "CTF_USE_COMPLEX_AS_SIMPLE")))); nocoll = Act(Comp(SM(BS(0)), CE.NO_COLLISION))
ok("count: 1 good body = 0 missing", cr.count(U, [good])[:2] == (1, 0))
ok("count: a body without shape and one without setup are missing", cr.count(U, [good, bad, nobs])[:2] == (3, 2))
ok("count: complex-as-simple and no-collision bodies are not counted as missing", cr.count(U, [cx, nocoll])[:2] == (1, 0))
logs = []; ue = types.SimpleNamespace(actors=lambda: types.SimpleNamespace(get_all_level_actors=lambda: [good]))
ok("gate: ready level passes with the status line", cr.gate(U, ue, logs.append, sleep=lambda s: None) and any(l.startswith("COLLISION-READY bodies=1 without_geometry=0") for l in logs))
# collision appears after a few flushes (async cook): the gate waits and then passes
state = {"n": 0}
def flush(): state["n"] += 1; bad.c[0].sm.bs = BS(1) if state["n"] >= 4 else BS(0)
U2 = types.SimpleNamespace(StaticMeshComponent=SMC, CollisionEnabled=CE, AutomationLibrary=types.SimpleNamespace(finish_loading_before_screenshot=flush))
ue2 = types.SimpleNamespace(actors=lambda: types.SimpleNamespace(get_all_level_actors=lambda: [bad]))
logs = []; ok("gate: waits for the async collision, then passes", cr.gate(U2, ue2, logs.append, sleep=lambda s: None) and state["n"] >= 4 and any("without_geometry=0" in l for l in logs))
# a mesh its author left without shapes never changes: the gate goes on after a few equal rounds and names the number
t = {"t": 0}; tick = lambda s: t.__setitem__("t", t["t"] + s)
logs = []; bad2 = Act(Comp(SM(BS(0)))); ue3 = types.SimpleNamespace(actors=lambda: types.SimpleNamespace(get_all_level_actors=lambda: [bad2]))
os.environ["MAPPORT_COLL_WAIT_S"] = "60"
ok("gate: a mesh without shapes by design does not stop the build", cr.gate(U, ue3, logs.append, sleep=tick, clock=lambda: t["t"]) and t["t"] < 20 and any("without_geometry=1" in l for l in logs))
# never settles: timeout -> False + NAV-FAIL
t["t"] = 0; logs = []; k = {"n": 0}
def grow(): k["n"] += 1; return [bad2] * k["n"]
ue4 = types.SimpleNamespace(actors=lambda: types.SimpleNamespace(get_all_level_actors=grow))
r = cr.gate(U, ue4, logs.append, sleep=tick, clock=lambda: t["t"])
ok("gate: still changing at the timeout = False and a NAV-FAIL line with the count", r is False and any(l.startswith("NAV-FAIL collision not ready:") for l in logs))
os.environ["MAPPORT_COLL_WAIT"] = "0"; logs = []
ok("gate: switched off = passes, says so", cr.gate(U, ue3, logs.append) and "off" in logs[0])
sys.exit(1 if fail else 0)
