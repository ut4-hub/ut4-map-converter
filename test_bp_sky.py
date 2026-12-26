#!/usr/bin/env python3
"""Level A: sky actors (CTF-Face2-UT99_metal-4 Rotating_Skybox, fixture cut from the real dump + export list).
Pure python (bp_templates); the engine part of restore_bp_actors.py (the live count that feeds sky_count) is not run here."""
import glob, gzip, json, os, shutil, sys, tempfile
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
import bp_templates as bt
fails = []
def ok(c, w):
    print(("ok   " if c else "FAIL ") + w)
    if not c: fails.append(w)
D = os.path.join(HERE, "testdata", "skyactor")
tmp = tempfile.mkdtemp()
open(os.path.join(tmp, "Rotating_Skybox_Face2.json"), "wb").write(gzip.open(os.path.join(D, "Rotating_Skybox_Face2.json.gz")).read())
cd = bt.ClassDumps([tmp])
ex = json.load(gzip.open(os.path.join(D, "face2_sky_cut.json.gz"), "rt"))
plan = bt.plan_actors(ex, cd, lambda c: cd.get(c) is not None)
ok(len(plan) == 1 and plan[0]["name"] == "Rotating_Skybox_86", "plan: the one sky actor")
A = plan[0]
ok(bt.is_sky_plan(A), "Rotating_Skybox_86 is a sky actor (class name, Starsphere, 650000 scale)")
src = bt.sky_sources(ex, cd)
ok(len(src) == 1 and src[0]["actor"] == "Rotating_Skybox_86" and src[0]["bp"], "sky_sources names the actor")
sk = src[0]
ok(len(sk["meshes"]) == 23 and sk["movers"] == 1, "23 mesh components and 1 RotatingMovementComponent in the source (got %d / %d)" % (len(sk["meshes"]), sk["movers"]))
ok(sk["meshes"].count("PlaneMesh") == 12 and sk["meshes"].count("boulder2M") == 9 and "SM_StarSphere" in sk["meshes"] and "Planet_Haze_Mesh" in sk["meshes"], "mesh names: 12 PlaneMesh, 9 boulder2M, the star sphere, the haze")
# --- T3D: every component Movable, the rotation on a real RotatingMovementComponent
st = {}
t, exp = bt.actor_t3d(A, "/Script/Engine.Actor", set(), None, lambda p: True, stats=st)
ok(len(exp) == 23, "T3D writes all 23 mesh components with their mesh")
blk = lambda n: t.split('Begin Object Name="%s"' % n)[1].split("End Object")[0]
ok("Mobility=EComponentMobility::Movable" in blk("Starsphere") and "Mobility=EComponentMobility::Movable" in blk("Scene"), "star sphere and root are Movable")
ok(st.get("sky_comp_movable") == 24 and "bAffectDistanceFieldLighting=False" in blk("Earth"), "24 scene components forced Movable, no distance-field / indirect lighting on the meshes (got %s)" % st.get("sky_comp_movable"))
ok("Class=/Script/Engine.RotatingMovementComponent Name=\"RotatingMovement\"" in t and "RotationRate=(Pitch=0.000000,Yaw=0.000000,Roll=-5.000000)" in blk("RotatingMovement"), "RotatingMovementComponent added with the author's RotationRate (roll -5 deg/s)")
ok("InstanceComponents(24)=" in t and "RotatingMovement" in t.split("InstanceComponents")[1:][0] or "=RotatingMovement" in t, "the movement component is an instance component of the actor")
ok(sum(1 for l in t.splitlines() if l.strip().startswith("StaticMesh=")) == 23 and "RelativeScale3D=(X=652794.400000" in blk("Starsphere"), "the star sphere keeps its scale")
# --- the guard: good and bad input
good = [(n, True) for n in sk["meshes"]]
n, m_, k = bt.sky_count(sk, good, True)
ok((n, m_, k) == (24, 24, True), "good: all meshes Movable + mover -> 24 of 24 OK")
n, m_, k = bt.sky_count(sk, good[:-1], True)
ok((n, m_, k) == (23, 24, False), "bad: one mesh missing -> 23 of 24 FAIL")
n, m_, k = bt.sky_count(sk, [(a, False) if a == "SM_StarSphere" else (a, True) for a, _ in good], True)
ok((n, m_, k) == (23, 24, False), "bad: the star sphere is Static -> not counted, FAIL")
n, m_, k = bt.sky_count(sk, good, False)
ok((n, m_, k) == (23, 24, False), "bad: no RotatingMovementComponent -> FAIL")
n, m_, k = bt.sky_count(sk, None, False)
ok((n, m_, k) == (0, 24, False), "bad: the actor is not in the level -> 0 of 24 FAIL")
# --- not a sky: no change to what a Blueprint actor gets
pound = json.load(gzip.open(os.path.join(HERE, "testdata", "poundhouse_bp_cut.json.gz"), "rt"))
cd2 = bt.ClassDumps([tmp] + [])
for f in glob.glob(os.path.join(HERE, "testdata", "bpclasses", "*")):
    if f.endswith(".gz"): open(os.path.join(tmp, os.path.basename(f)[:-3]), "wb").write(gzip.open(f).read())
    else: shutil.copy(f, tmp)
cd2 = bt.ClassDumps([tmp])
pl2 = bt.plan_actors(pound, cd2, lambda c: cd2.get(c) is not None and "Skybox" not in c)
ok(pl2 and not any(bt.is_sky_plan(a) for a in pl2), "Poundhouse Blueprint actors (rally pad, lamp, montage trigger) are not sky")
t2, _ = bt.actor_t3d(next(a for a in pl2 if a["name"] == "WindyLightBP5"), "/Script/Engine.Actor", set(), None, lambda p: True, stats=(s2 := {}))
ok("sky_comp_movable" not in s2 and "RotatingMovement" not in t2, "a lamp gets no sky treatment")
# --- non-Blueprint sky actors of the source level, and words that must not match
def level(actors):
    L = [{"Type": "Level", "Name": "PersistentLevel", "OuterIdx": -1}]
    for name, cls, mesh, scale in actors:
        L.append({"Type": cls.rsplit(".", 1)[-1], "Name": name, "ClassPath": cls, "OuterIdx": 0, "Properties": {"RootComponent": {}}})
        ai = len(L) - 1
        L.append({"Type": "StaticMeshComponent", "Name": "StaticMeshComponent0", "ClassPath": "/Script/Engine.StaticMeshComponent", "OuterIdx": ai,
                  "Properties": {"StaticMesh": {"ObjectName": "StaticMesh'%s'" % mesh.rsplit("/", 1)[-1], "ObjectPath": mesh + "." + mesh.rsplit("/", 1)[-1]},
                                 "RelativeScale3D": {"X": scale, "Y": scale, "Z": scale}}})
    return L
cd3 = bt.ClassDumps([])
srcs = bt.sky_sources(level([
    ("StaticMeshActor_1", "/Script/Engine.StaticMeshActor", "/Game/Maps/Foo/SkyDome01", 50.0),
    ("StaticMeshActor_2", "/Script/Engine.StaticMeshActor", "/Game/Maps/Foo/SM_Dome", 400000.0),
    ("StaticMeshActor_5", "/Script/Engine.StaticMeshActor", "/Game/Maps/Foo/FogSheet", 400000.0),
    ("StaticMeshActor_6", "/Script/Engine.StaticMeshActor", "/Game/Maps/Foo/SM_shock_nebula_impact", 1.0),
    ("BP_SpaceShip_1", "/Game/Maps/Foo/BP_SpaceShip.BP_SpaceShip_C", "/Game/Maps/Foo/ShipHull", 1.0),
    ("StaticMeshActor_3", "/Script/Engine.StaticMeshActor", "/Game/Environments/Space/Meshes/SM_Crate", 1.0),
    ("StartPoint_1", "/Script/Engine.StaticMeshActor", "/Game/Maps/Foo/StartPad", 1.0),
    ("StaticMeshActor_4", "/Script/Engine.StaticMeshActor", "/Game/Maps/Foo/Husky_Wall", 2.0),
    ("PainVolume_1", "/Script/Engine.PainCausingVolume", "/Game/Maps/Foo/SkyBlocker", 1.0)]), cd3)
nm = sorted(x["actor"] for x in srcs)
ok(nm == ["StaticMeshActor_1", "StaticMeshActor_2"], "non-Blueprint: a sky mesh name and a huge mesh count; a huge fog sheet, an impact effect, a space ship, a space folder, StartPad, Husky do not (got %s)" % nm)
ok(bt.sky_count(srcs[0], [("SkyDome01", True)], False)[2] and not bt.sky_count(srcs[0], [("Other", True)], False)[2], "non-Blueprint guard: the mesh must be there")
# the material the source sets on the sky mesh is part of the record (FR-8-Ball: the override was lost and the mesh showed its own checker material)
ov = level([("StaticMeshActor_9", "/Script/Engine.StaticMeshActor", "/Game/Maps/Foo/SkyDome01", 50.0)])
ov[-1]["Properties"]["OverrideMaterials"] = [{"ObjectName": "MaterialInstanceConstant'Sky_Mat'", "ObjectPath": "/Game/maps/Foo/Sky_Mat.Sky_Mat"}]
ok(bt.sky_sources(ov, cd3)[0]["mats"] == ["/Game/maps/Foo/Sky_Mat"], "non-Blueprint: the override material of the sky mesh is in the record (got %s)" % bt.sky_sources(ov, cd3)[0].get("mats"))
shutil.rmtree(tmp, ignore_errors=True)
print("%d failed" % len(fails)); sys.exit(1 if fails else 0)
