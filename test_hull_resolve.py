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
check("same asset listed twice (with and without .Name) is one candidate", len(idx["tidu_lifted_ramp_array_01"]) == 1)
check("underscores in folder and leaf", hr.resolve("tidu_Hornwood04_Meshes_SM_Pillar_02", idx)[0] == "/Game/tidu/Hornwood04/Meshes/SM_Pillar_02")
p, why = hr.resolve("A_b_c", idx)
check("two assets with the same key = unresolved, never a guess", p is None and why.startswith("ambiguous:") and "/Game/A/b_c" in why and "/Game/A_b/c" in why)
check("no asset = unresolved 'none'", hr.resolve("tidu_Lifted_missing", idx) == (None, "none"))
check("old guess (every underscore a slash) would have missed the ramp", "/Game/" + "tidu_Lifted_ramp_array_01".replace("_", "/") not in ["/Game/tidu/Lifted/ramp_array_01"])
# --- the converter's "_N" rename ----------------------------------------------------------------------------
stairs = [[(-2, -2, -2), (-2, -2, 252), (502, -2, -2), (502, 502, 25), (502, -2, 252), (-2, 502, -2)]]   # Stairs_05 hull envelope (500 x 500 x 254)
idx2 = hr.build_index(["/Game/tidu/FR-Poundhouse/SM_Temple_Stairs_05_N", "/Game/tidu/FR-Poundhouse/SM_Temple_Stairs_04_N", "/Game/tidu/X/Twin_N", "/Game/tidu/X/Twin2_N", "/Game/tidu/Y/Twin_N", "/Game/tidu/Z/Big_N"])
dims = {"/Game/tidu/FR-Poundhouse/SM_Temple_Stairs_05_N": (500.0, 500.0, 250.0), "/Game/tidu/X/Twin_N": (500, 500, 250), "/Game/tidu/Z/Big_N": (900, 900, 900)}
f = lambda p: dims.get(p)
check("Poundhouse Stairs_05: hull file name = author's package, asset has _N -> resolved by the _N rule", hr.resolve_n("tidu_FR-Poundhouse_SM_Temple_Stairs_05", idx2, stairs, f) == ("/Game/tidu/FR-Poundhouse/SM_Temple_Stairs_05_N", "ok_N"))
check("plain exact resolve alone does not find it (old behaviour)", hr.resolve("tidu_FR-Poundhouse_SM_Temple_Stairs_05", idx2)[0] is None)
idx3 = hr.build_index(["/Game/A/b_c_N", "/Game/A_b/c_N"])
p2, w2 = hr.resolve_n("A_b_c", idx3, stairs, lambda q: (500.0, 500.0, 254.0))
check("two _N candidates with the same key: unresolved, none chosen", p2 is None and w2.startswith("ambiguous_N:") and "/Game/A/b_c_N" in w2 and "/Game/A_b/c_N" in w2)
p3, w3 = hr.resolve_n("tidu_Z_Big", idx2, stairs, f)
check("one _N candidate but bounds do not fit the hull file: unresolved with both sizes named", p3 is None and w3.startswith("bounds_N:") and "900" in w3)
check("exact key still wins over _N", hr.resolve_n("tidu_Lifted_ramp_array_01", hr.build_index(["/Game/tidu/Lifted/ramp_array_01", "/Game/tidu/Lifted/ramp_array_01_N"]), stairs, f) == ("/Game/tidu/Lifted/ramp_array_01", "ok"))
check("fits(): within tolerance and outside it", hr.fits((500, 500, 254), (500, 500, 250)) and not hr.fits((500, 500, 270), (500, 500, 250)))
# --- resolve_targets: the plain asset AND its _N twin ----------------------------------------------------------
idx4 = hr.build_index(["/Game/tidu/FR-Poundhouse/SM_Temple_Stairs_05", "/Game/tidu/FR-Poundhouse/SM_Temple_Stairs_05_N"])
d4 = lambda q: (500.0, 500.0, 250.0)
t4, pr4 = hr.resolve_targets("tidu_FR-Poundhouse_SM_Temple_Stairs_05", idx4, stairs, d4)
check("Poundhouse Stairs_05: BOTH the plain asset and the _N twin get the hulls, no problem", [x[0] for x in t4] == ["/Game/tidu/FR-Poundhouse/SM_Temple_Stairs_05", "/Game/tidu/FR-Poundhouse/SM_Temple_Stairs_05_N"] and not pr4)
t5, pr5 = hr.resolve_targets("tidu_Z_Big", hr.build_index(["/Game/tidu/Z/Big", "/Game/tidu/Z/Big_N"]), stairs, lambda q: (900.0, 900.0, 900.0) if q.endswith("_N") else (500.0, 500.0, 250.0))
check("twin with unfitting bounds: the plain asset still gets them, the twin is a named problem", [x[0] for x in t5] == ["/Game/tidu/Z/Big"] and len(pr5) == 1 and pr5[0].startswith("bounds_N:"))
t6, pr6 = hr.resolve_targets("A_b_c", hr.build_index(["/Game/A/b_c_N", "/Game/A_b/c_N"]), stairs, d4)
check("two twin candidates: no target, one problem naming both", not t6 and len(pr6) == 1 and pr6[0].startswith("ambiguous_N:"))
t7, pr7 = hr.resolve_targets("nothing_here", idx4, stairs, d4)
check("nothing named like it: no target and no problem (the caller counts it as not found)", not t7 and not pr7)
# --- case (SteakIsland: dump says maps_, asset is in Maps/) and the author's trace flag ----------------------------
ids = hr.build_index(["/Game/Maps/FR-SteakIsland/burger/Burger_Bottombun_low_001"])
check("SteakIsland: dump 'maps_...' finds the asset under 'Maps/' (case-insensitive)", hr.resolve("maps_FR-SteakIsland_burger_Burger_Bottombun_low_001", ids)[0] == "/Game/Maps/FR-SteakIsland/burger/Burger_Bottombun_low_001")
check("author flag kept: None -> default, UseSimpleAsComplex, UseComplexAsSimple (a complex-as-simple mesh stays complex)",
      hr.trace_flag_name(None) == "CTF_USE_DEFAULT" and hr.trace_flag_name("CTF_UseSimpleAsComplex") == "CTF_USE_SIMPLE_AS_COMPLEX"
      and hr.trace_flag_name("ECollisionTraceFlag::CTF_UseComplexAsSimple") == "CTF_USE_COMPLEX_AS_SIMPLE" and hr.trace_flag_name("CTF_UseSimpleAndComplex") == "CTF_USE_SIMPLE_AND_COMPLEX")
check("unknown flag text -> None (the leg then leaves the flag alone and says so)", hr.trace_flag_name("weird") is None)
# exact key needs fitting bounds too (Poundhouse PH_RallyPoint: hull 1158x1158x66 against mesh 1000x1000x170)
tr, pr = hr.resolve_targets("tidu_FR-Poundhouse_PH_RallyPoint", hr.build_index(["/Game/tidu/FR-Poundhouse/PH_RallyPoint"]),
                            [[(-579, -579, -26), (579, -579, -26), (579, 579, -26), (-579, 579, 40), (0, 0, 40)]], lambda q: (1000.0, 1000.0, 170.0))
check("exact key with unfitting bounds: no target, a named bounds problem", not tr and len(pr) == 1 and pr[0].startswith("bounds:"))
print("%d passed, %d failed" % (ok, bad)); sys.exit(1 if bad else 0)
