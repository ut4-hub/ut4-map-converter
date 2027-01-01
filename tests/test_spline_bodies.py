#!/usr/bin/env python3
"""test_spline_bodies.py - the trace's ignore list holds no destroyed actor (FR-Mars), and an unfinished leg is not silent."""
import ast, os
HERE = os.path.dirname(os.path.abspath(__file__))
def src(name, folder):
    return open(next(p for p in (os.path.join(HERE, name), os.path.join(HERE, "..", folder, name)) if os.path.exists(p))).read()
code = src("spline_bodies.py", "collision")
fn = next(n for n in ast.parse(code).body if isinstance(n, ast.FunctionDef) and n.name == "_others")
class Eas:
    def __init__(self): self.actors = ["rock", "old_body", "new_body"]
    def get_all_level_actors(self): return list(self.actors)
ns = {"eas": Eas()}
exec(compile(ast.Module(body=[fn], type_ignores=[]), "spline_bodies", "exec"), ns)
assert ns["_others"]("new_body") == ["rock", "old_body"]
ns["eas"].actors.remove("old_body")                       # a re-run destroys the earlier body
assert ns["_others"]("new_body") == ["rock"], "a destroyed actor must not be handed to the trace"
assert 'step_dead "spline bodies leg' in src("convert_map.sh", "convert")
assert src("rebake.sh", "convert").count("SPLINE-BODY-CHECK FAIL the leg did not finish") >= 2
print("test_spline_bodies OK")
