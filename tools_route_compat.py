#!/usr/bin/env python3
"""One-shot refactor: route the version-sensitive editor calls of every leg
through ue_compat.  Idempotent."""
import re, sys, glob
HDR = ("import sys as _sys, os as _os\n"
       "_f = globals().get('__file__') or ''
for _p in (_os.environ.get('MAPPORT_WORK', ''), _os.path.dirname(_os.path.abspath(_f)) if _f else '', _os.path.dirname(_os.path.dirname(_os.path.abspath(_f))) if _f else ''):\n"
       "    if _p and _p not in _sys.path: _sys.path.insert(0, _p)\n"
       "import ue_compat as ue\n")
subs = [
    (r"unreal\.get_editor_subsystem\(\s*unreal\.EditorActorSubsystem\s*\)", "ue.actors()"),
    (r"unreal\.get_editor_subsystem\(\s*unreal\.StaticMeshEditorSubsystem\s*\)", "ue.static_mesh_lib()"),
    (r"unreal\.EditorLoadingAndSavingUtils\.load_map\(", "ue.load_map("),
    (r"unreal\.EditorLoadingAndSavingUtils\.save_map\(", "ue.save_map("),
    (r"unreal\.EditorLoadingAndSavingUtils\.new_blank_map\(", "ue.new_blank_map("),
    (r"unreal\.EditorAssetLibrary\b", "ue.assets"),
    (r"unreal\.EditorLevelLibrary\.get_editor_world\(\)", "ue.editor_world()"),
]
n = 0
for f in sys.argv[1:]:
    s = open(f).read()
    if "import unreal" not in s or f.endswith("ue_compat.py"):
        continue
    o = s
    for a, b in subs:
        s = re.sub(a, b, s)
    if s != o or "ue_compat" not in s:
        if "import ue_compat as ue" not in s:
            m = re.search(r"^(import unreal[^\n]*|from unreal[^\n]*)\n", s, re.M)
            if not m:
                continue
            s = s[:m.end()] + HDR + s[m.end():]
        open(f, "w").write(s); n += 1
print("routed", n, "files")
