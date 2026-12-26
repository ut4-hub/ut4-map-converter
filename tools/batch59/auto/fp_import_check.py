#!/usr/bin/env python3
"""fp_import_check.py <dir>: every module-level `import X` / `from X import ..` of a .py file in <dir> must be the standard library, `unreal`, a module
that is importable on this host, or a .py file/package of <dir> itself (or of gates/).  Prints one line per missing module and exits 1.
Only the top level of a file counts (not inside try/def/if): an optional import is its author's business.  Used by fp_sync.sh on the staged set
BEFORE anything goes live (2026-12: qa_gate.py imports qa_rules, the lane's copy lacked it and a 30-minute build died at the QA gate)."""
import ast, importlib.util, os, sys
d = os.path.abspath(sys.argv[1]); bad = []
local = set()
for base in (d, os.path.join(d, "gates"), os.path.join(d, "auto")):
    if os.path.isdir(base):
        for f in os.listdir(base):
            if f.endswith(".py"): local.add(f[:-3])
            elif os.path.isdir(os.path.join(base, f)): local.add(f)
std = set(getattr(sys, "stdlib_module_names", ())) | set(sys.builtin_module_names)
sys.path[:0] = [p for p in (d, os.path.join(d, "gates"), os.path.join(d, "auto")) if os.path.isdir(p)]
for dirpath, _, files in os.walk(d):
    for f in sorted(files):
        if not f.endswith(".py") or f.startswith(("test_", "._")): continue      # tests are not legs
        p = os.path.join(dirpath, f)
        try: tree = ast.parse(open(p, encoding="utf-8", errors="replace").read(), p)
        except SyntaxError as e: bad.append("%s: syntax error %s" % (os.path.relpath(p, d), e)); continue
        for n in tree.body:
            names = [a.name for a in n.names] if isinstance(n, ast.Import) else ([n.module] if isinstance(n, ast.ImportFrom) and n.level == 0 and n.module else [])
            for m in names:
                top = m.split(".")[0]
                if top in std or top in local or top == "unreal" or top.startswith("_"): continue
                try: ok = importlib.util.find_spec(top) is not None
                except Exception: ok = False
                if not ok: bad.append("%s imports %s: not in the set, not in the standard library, not installed" % (os.path.relpath(p, d), top))
for b in sorted(set(bad)): print("MISSING-MODULE " + b)
sys.exit(1 if bad else 0)
