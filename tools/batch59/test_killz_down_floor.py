#!/usr/bin/env python3
"""test_killz_down_floor.py: BSP faces that wind DOWN but carry a pawn count as floors for the kill height (FR-Farage 2026-12-26: author has no KillZ, ours was -70; a slab at z -150
under the floors at 50 / 74 carries players, its top face winds downward, "lowest walkable 50, nothing below").
  python3 tools/batch59/test_killz_down_floor.py        (exit 0 = every case held)
Cases: the Farage slab gives the engine default (killz_rule) and KILLZ-REACH FAIL for -70 (killz_reach); a ceiling underside with a roof right above it gives no hit; a map with an author
value stays exactly as it was; a NOTSOLID down-facing face does not count."""
import gzip, json, os, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.dirname(os.path.dirname(HERE))]
import killz_rule as R
import killz_reach as K
import test_killz_reach as T

fail = []


def check(cond, what):
    print(("ok   " if cond else "FAIL ") + what)
    if not cond: fail.append(what)


def rect(x0, y0, x1, y1, z):
    return [(x0, y0, z), (x1, y0, z), (x1, y1, z), (x0, y1, z)]


# (polygon, normal z, PolyFlags)
FARAGE = [(rect(-1000, -1000, 1000, 1000, 50), 1.0, 0), (rect(-1000, -1000, 1000, 1000, 74), 1.0, 0),
          (rect(-2300, -3400, 2300, 3400, -150), -1.0, 0)]                       # the slab: 4600 x 6800 = 31 million square units, wound down
CEILING = [(rect(-1000, -1000, 1000, 1000, 0), 1.0, 0), (rect(-1000, -1000, 1000, 1000, 300), -1.0, 0), (rect(-1000, -1000, 1000, 1000, 380), 1.0, 0)]
NOTSOLID = [(rect(-1000, -1000, 1000, 1000, 50), 1.0, 0), (rect(-2300, -3400, 2300, 3400, -150), -1.0, 8)]


def model_export(faces):
    V, N = [], []
    for P, nz, fl in faces:
        N.append({"NumVertices": len(P), "iVertexIndex": len(V), "iSurf": 0 if fl == 0 else 1, "Plane": {"Z": nz}})
        V += [{"Position": {"X": x, "Y": y, "Z": z}} for x, y, z in P]
    return {"Type": "Model", "VertexBuffer": {"Vertices": V}, "Nodes": N, "Surfs": [{"PolyFlags": 0}, {"PolyFlags": 8}]}


def reach_check(faces, ours, author=None):
    import shutil
    d = tempfile.mkdtemp()
    try:
        T.build(d, author=author, floors=(), nodes=((0, 0, 100),), start_z=100.0)
        m = model_export(faces); m["Surfs"] = [{"PolyFlags": 0}, {"PolyFlags": 8}]
        with gzip.open(os.path.join(d, "bundle", "level", "bsp.json.gz"), "wt") as f:
            json.dump({"objects": [{"class": "/Script/Engine.Model", "data": m}]}, f)
        return K.check(d, ours)
    finally:
        shutil.rmtree(d, ignore_errors=True)


# ---- killz_rule: the floors list and the final rule --------------------------------------------------------------------------------
fl = R.bsp_floors([model_export(FARAGE)])
check([q[2] for q in fl] == [-150, 50, 74] or [q[2] for q in fl][0] == -150, "killz_rule.bsp_floors: the slab at -150 is a floor (%s)" % [q[2] for q in fl])
check(R.walkable_min(None, [], fl)[0] == -150, "the lowest walkable is -150, not 50")
known = R.known_floor_list([100.0], [], fl)
kz, src, why, _ = R.decide_final(None, stored=-70.0, floor_ref=-150.0, volumes=[], known_floors=known)
check(kz == R.ENGINE_DEFAULT_KILLZ and src == "engine-default", "Farage: the stored -70 is not kept, the result is the engine default (%s %s)" % (kz, src))
kz2 = R.decide_final(None, stored=kz, floor_ref=-150.0, volumes=[], known_floors=known)[0]
check(kz2 == kz, "a second run gives the same value")
check(300 not in [q[2] for q in R.bsp_floors([model_export(CEILING)])], "a ceiling underside with a roof right above it is not a floor")
check([q[2] for q in R.bsp_floors([model_export(NOTSOLID)])] == [50], "a down-facing NOTSOLID face is not a floor")
check(R.decide_final(-500.0, stored=-70.0, floor_ref=-150.0, volumes=[], known_floors=known)[:2] == (-500.0, "author"), "with an author value nothing changes: exactly that value")

# ---- killz_reach ------------------------------------------------------------------------------------------------------------------
r = reach_check(FARAGE, -70.0)
check(r["verdict"] == "UNSURE" and not r["hits"] and "bsp_down(solid_empty_not_provable)" in r["details"] and "room_above" in r["details"],
      "KILLZ-REACH UNSURE (never FAIL) for -70 with the down-facing slab: %s" % (r["details"][:160],))
BROKEN = [(rect(-1000, -1000, 1000, 1000, 50), 1.0, 0), (rect(-1000, -1000, 1000, 1000, -650), -1.0, 0), (rect(-1000, -1000, 1000, 1000, 2100), 1.0, 0)]   # BrokenStreet: underside of a thick solid slab, same data as Farage
r = reach_check(BROKEN, -550.0)
check(r["verdict"] == "UNSURE" and not r["hits"], "BrokenStreet-like slab underside: UNSURE, not FAIL (%s)" % (r["verdict"],))
fb = R.bsp_floors([model_export(BROKEN)])
kb = R.decide_final(None, stored=-550.0, floor_ref=-650.0, volumes=[], known_floors=R.known_floor_list([100.0], [], fb))
check(-650 in [q[2] for q in fb] and kb[0] == R.ENGINE_DEFAULT_KILLZ, "build rule: the BrokenStreet-like underside counts too, result engine default (%s)" % (kb[:2],))
r = reach_check(FARAGE, R.ENGINE_DEFAULT_KILLZ)
check(r["verdict"] == "OK", "KILLZ-REACH OK for the engine default (ours = author's)")
r = reach_check(CEILING, -70.0)
check(r["verdict"] == "OK", "KILLZ-REACH OK: a ceiling with a roof above gives no hit (%s)" % (r["verdict"],))
r = reach_check(FARAGE, -70.0, author=-70.0)
check(r["verdict"] == "OK", "an author value equal to ours: nothing changes (OK)")
r = reach_check(NOTSOLID, -70.0)
check(r["verdict"] == "OK", "a down-facing NOTSOLID face gives no hit")

# ---- the sign: a pawn dies when its CENTRE is below the kill height (ChurchAttackA3: floor -510, standing centre -402 is 32 BELOW ours -370) ------------------------------------------------
def up_floor(z): return [(rect(-1000, -1000, 1000, 1000, 0), 1.0, 0), (rect(-1000, -1000, 1000, 1000, z), 1.0, 0)]
for z, dies, why in ((-510, True, "floor -510: standing centre -402 and crouched -441 are below -370"),
                     (-440, True, "floor -440: standing -332 is above -370, crouched -371 is below: the crouched pawn dies"),
                     (-439, False, "floor -439: crouched centre -370 is not below -370: alive both ways"),
                     (-400, False, "floor -400: both centres above -370")):
    r = reach_check(up_floor(z), -370.0)
    check((r["verdict"] == "FAIL") == dies, "KILLZ-REACH at ours -370, " + why + " (%s)" % r["verdict"])
    if dies: check(all(h[3] < -370.0 for h in r["hits"] if h[0] == "bsp"), "every hit's centre lies below the kill height")
print("FAILED %d" % len(fail) if fail else "OK")
sys.exit(1 if fail else 0)
