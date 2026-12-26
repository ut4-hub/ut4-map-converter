#!/usr/bin/env python3
"""test_class_rot_default.py: a rotation missing in the dump is the class default, never 0 (class_rot_default.py); the check's comparison."""
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
import class_rot_default as C
fail = 0
def ok(c, msg):
    global fail
    print(("ok   " if c else "FAIL ") + msg); fail += (not c)
ok(C.expected("DirectionalLight", None) == (-46.0, 0.0, 0.0), "directional without rotation: pitch -46 (FR-NecrisLohBetaoptimized, FR-Pits)")
ok(C.expected("SpotLight", {}) == (-90.0, 0.0, 0.0), "spot without rotation: pitch -90 (207 spots on 34 maps)")
ok(C.expected("/Script/Engine.SpotLight", None) == (-90.0, 0.0, 0.0), "class path form")
ok(C.expected("DirectionalLight", {"Pitch": -29.0, "Yaw": 90.0, "Roll": 180.0}) == (-29.0, 90.0, 180.0), "the dump's own rotation is kept")
ok(C.expected("DirectionalLight", {"Yaw": 10.0}) == (0.0, 10.0, 0.0), "a partly written rotation is the author's (missing members 0)")
ok(C.expected("PointLight", None) == (0.0, 0.0, 0.0), "a class without a rotation default stays 0 (lights only so far)")
ok(C.deviation((-46, 0, 0), (-46, 0, 0)) < 1e-3, "same rotation: 0 degrees")
ok(abs(C.deviation((-46, 0, 0), (0, 0, 0)) - 46.0) < 1e-6, "the horizontal sun against -46: 46 degrees (the Necris fault, a FAIL over 1 degree)")
ok(abs(C.deviation((-90, 0, 0), (0, 0, 0)) - 90.0) < 1e-6, "a spot lying sideways against -90: 90 degrees")
ok(C.deviation((-90, 0, 0), (-90, 33, 120)) < 1e-3, "pitch -90: yaw and roll do not change the beam")
ok(C.deviation((-29.0, 89.99995, -179.9999), (-29.0, 90.0, 180.0)) < 0.01, "float noise and roll wrap do not count")
src = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "faithful_restore.py")).read()
ok("class_rot_default.DEFAULT_ROT" in src and "import class_rot_default" in src, "faithful_restore.py uses the class default for a missing root rotation")
lf = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "lights_fix.py")).read()
ok('class_rot_default.expected("SpotLight"' in lf, "lights_fix.py spawns the dump's spots with the class default")
rb = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "rebake.sh")).read()
ok("light_rotation_check.py" in rb and "notrun_add light_rotation_check" in rb, "rebake.sh runs the rotation check and a FAIL or no line is TROUBLE")
ok(C.expected("DecalActor", None) == (-90.0, 0.0, 0.0), "decal without rotation: pitch -90 (73 floor arrows of FR-CelticCavesV14)")
ok(C.expected("DecalActor", {"Pitch": -90.0, "Yaw": 45.0}) == (-90.0, 45.0, 0.0), "a decal with a stored rotation keeps it")
ok(C.expected("/Script/Engine.DecalActor", {}) == (-90.0, 0.0, 0.0), "decal class path form")
ok(abs(C.rot_angle((-90, 0, 0), (0, 0, 0)) - 90.0) < 1e-6, "the 0/0/0 decal of the hand-off levels against -90: 90 degrees")
ok(C.rot_angle((-90, 0, 0), (-90, 0, -0.0)) < 1e-6, "-0.0 is the same")
ok(abs(C.rot_angle((-90, 0, 0), (-90, 0, 90)) - 90.0) < 1e-6, "a decal's roll counts (an arrow turned a quarter), unlike a light's")
ok(C.rot_angle((0, 10, 0), (0, 370, 0)) < 1e-6, "yaw wraps")
ok(C.DEFAULT_SCALE["BoxReflectionCapture"] == (1000.0, 1000.0, 400.0) and C.DEFAULT_LOC["AtmosphericFog"][2] == -100000.0, "the other non-neutral roots are in the table (5.9, unconfirmed)")
ok("decal_rotation_check.py" in rb and "notrun_add decal_rotation_check" in rb, "rebake.sh runs the decal check and a FAIL or no line is TROUBLE")
rc = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "reconvert_map.sh")).read()
KEY = '"${REPAIR_ONLY:-}" = decals'
ok(KEY in rc and "MAPPORT_DECAL_MODE=fix" in rc and "builtdata_same.py" in rc.split(KEY)[1].split("return 0")[0], "REPAIR_ONLY=decals: fix mode, no bake, built lighting proven equal")
ok(C.root_scale("BP_StripLight_01_C", None) == (0.75, 0.75, 0.75) and C.root_scale("BP_StripLight_01", {}) == (0.75, 0.75, 0.75), "BP_StripLight_01 without a scale in the dump: the template's 0.75 (FR-Mall)")
ok(C.root_scale("BP_StripLight_01_C", {"X": 2.0, "Y": 2.0, "Z": 1.0}) == (2.0, 2.0, 1.0), "a scale in the dump is the author's")
ok(C.root_scale("BP_TeamDoor_C", None) == (1.0, 1.0, 1.0), "other classes: 1")
ig = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "import_gameplay.py")).read()
ok("class_rot_default.BP_ROOT_SCALE" in ig and "class_rot_default.root_scale(cn, S0)" in src, "import_gameplay.py and faithful_restore.py use the template scale")
sys.exit(1 if fail else 0)
