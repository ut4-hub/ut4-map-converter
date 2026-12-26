"""test_hull_resolve.py -- the dump file name -> StaticMesh asset: exact match, ambiguity = unresolved."""
import sys, os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import hull_resolve as hr
ok = bad = 0
def check(name, cond):
    global ok, bad
    print(("PASS " if cond else "FAIL ") + name)
    if cond: ok += 1
    else: bad += 1
idx = hr.build_index(["/Game/tidu/Lifted/ramp_array_01", "/Game/tidu/Lifted/ramp_array_01.ramp_array_01", "/Game/tidu/Hornwood04/Meshes/SM_Pillar_02",
                      "/Game/A/b_c", "/Game/A_b/c", "/Game/Meshes/Skull_AntlersLOW2"])
check("underscored name resolves (the HornWood04 ramp)", hr.resolve("tidu_Lifted_ramp_array_01", idx) == ("/Game/tidu/Lifted/ramp_array_01", "ok"))
check("same asset listed twice (with and without .Name) is one candidate", len(idx["tidu_Lifted_ramp_array_01"]) == 1)
check("underscores in folder and leaf", hr.resolve("tidu_Hornwood04_Meshes_SM_Pillar_02", idx)[0] == "/Game/tidu/Hornwood04/Meshes/SM_Pillar_02")
p, why = hr.resolve("A_b_c", idx)
check("two assets with the same key = unresolved, never a guess", p is None and why.startswith("ambiguous:") and "/Game/A/b_c" in why and "/Game/A_b/c" in why)
check("no asset = unresolved 'none'", hr.resolve("tidu_Lifted_missing", idx) == (None, "none"))
check("old guess (every underscore a slash) would have missed the ramp", "/Game/" + "tidu_Lifted_ramp_array_01".replace("_", "/") not in ["/Game/tidu/Lifted/ramp_array_01"])
print("%d passed, %d failed" % (ok, bad)); sys.exit(1 if bad else 0)
