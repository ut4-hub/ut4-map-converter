"""Generated mesh actors at the origin are never the live twin of a source actor (faithful_restore.is_shell_label)."""
import ast, os
src = open(os.path.join(os.path.dirname(__file__), "..", "restore", "faithful_restore.py")).read()
ns = {}
for n in ast.parse(src).body:      # the module imports unreal: take the two pure definitions only
    if (isinstance(n, ast.Assign) and getattr(n.targets[0], "id", "") == "SHELL_PREFIXES") or (isinstance(n, ast.FunctionDef) and n.name == "is_shell_label"):
        exec(compile(ast.Module([n], []), "fr", "exec"), ns)
for lab in ("COLLISION_BSP_3", "COLLISION_Landscape", "COLLISION_BlockingVolumes"):
    assert ns["is_shell_label"](lab), lab
assert not ns["is_shell_label"]("Floor")
print("OK")
