#!/usr/bin/env python3
"""test_ppv_fidelity.py - every PostProcessVolume of the source arrives (ppv_fidelity.py).  Fixture testdata/ppv_serenity.json = the two volumes of
FR-Serenity_UT4's dump (PostProcessVolume_0: unbound-looking huge box with exposure 2.0/2.0, IndirectLightingIntensity 4.0, colour grade;
PostProcessVolume_4: priority 2, rotated box, bloom 8, grain 5, tint)."""
import json, os, sys, copy
ROOT = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, ROOT)
import ppv_fidelity as pf
n = [0, 0]
def ok(c, msg):
    n[0] += 1
    if not c: n[1] += 1; print("FAIL", msg)

src = pf.source_volumes(json.load(open(os.path.join(ROOT, "testdata", "ppv_serenity.json"))))
ok(len(src) == 2 and [s["name"] for s in src] == ["PostProcessVolume_0", "PostProcessVolume_4"], "both source volumes read")
v0, v4 = src
ok(not v0["unbound"] and v0["priority"] == 0.0 and v4["priority"] == 2.0, "bounded, priorities 0 and 2")
ok(v0["over"]["AutoExposureMinBrightness"] == 2.0 and v0["over"]["AutoExposureMaxBrightness"] == 2.0 and v0["over"]["IndirectLightingIntensity"] == 4.0, "PPV_0 exposure 2/2, indirect 4.0")
ok(v0["over"]["IndirectLightingColor"] == (0.925929, 0.921375, 0.945, 1.0) and v0["over"]["ColorGamma"] == (1.0, 1.0, 1.0, 1.2), "colours and vector4 as tuples")
ok(abs(v0["box"]["half"][0] - 23515.625) < 0.01 and abs(v0["box"]["half"][2] - 5000.0) < 0.01 and abs(v0["box"]["center"][2] + 4934.663) < 0.01, "PPV_0 box from the brush hull and its scale")
ok(abs(v4["box"]["rot"][1] - 10.000042) < 1e-4, "PPV_4 keeps its yaw")
# overridden without a serialized value = the 4.15 class default
ok(v4["over"]["IndirectLightingIntensity"] == 1.0 and v4["over"]["ColorContrast"] == (1, 1, 1, 1) and v4["over"]["AutoExposureMethod"] == "AEM_Histogram", "overridden, value not in the dump: 4.15 default")
ok(v4["unresolved"] == [], "no setting without a value")
a, none, un = pf.plan(v4)
ok(sorted(none) == ["FilmShadowTint", "FilmWhitePoint", "GrainJitter"], "no 5.9 counterpart is listed, not dropped silently: %s" % none)
ok(("auto_exposure_min_brightness", "override_auto_exposure_min_brightness", 2.0) in a and any(x[0] == "film_grain_intensity" for x in a), "5.9 names, GrainIntensity -> FilmGrainIntensity")
ok(pf.snake("ColorGradingLUT") == "color_grading_lut" and pf.snake("AmbientOcclusionRadiusInWS") == "ambient_occlusion_radius_in_ws" and pf.snake("Bloom1Tint") == "bloom1_tint", "snake names")

def built_from_plan(vols):
    out = []
    for s in vols:
        a, _none, _un = pf.plan(s)
        cam = {}
        for py, ov, v in a:
            for k in list(s["over"]):
                t = pf.target_name(k)
                if t and pf.snake(t) == py: cam[t] = v
        c, h = pf.aabb(s["box"]) if s["box"] else ((0, 0, 0), (0, 0, 0))
        out.append(dict(s, over=cam, box={"center": c, "half": h, "rot": (0, 0, 0), "aabb": True} if s["box"] else None))
    return out

# BEFORE (the old lights_fix.py step): one unbound volume with the dozen converted settings, bounded volumes gone
old = [{"name": "PPV_Restored", "unbound": True, "priority": 0.0, "blend_radius": 100.0, "blend_weight": 1.0, "enabled": True, "box": None,
        "over": {"AutoExposureMinBrightness": 0.35, "AutoExposureMaxBrightness": 1.0, "AutoExposureBias": -1.5, "FilmToe": 0.4, "BloomIntensity": 0.2, "VignetteIntensity": 0.4}}]
st, line, det = pf.compare(src, old)
ok(st == "FAIL" and line.startswith("PPV-CHECK FAIL volumes=2 built=1") and "no_5.9_counterpart=FilmShadowTint,FilmWhitePoint,GrainJitter" in line, "old behaviour: PPV-CHECK FAIL: " + line)
# AFTER
new = built_from_plan(src)
st, line, det = pf.compare(src, new)
ok(st == "OK" and line.startswith("PPV-CHECK OK volumes=2 built=2"), "restored volumes: PPV-CHECK OK: " + line)
# every kind of loss is a FAIL
def fails(mut, what):
    b = copy.deepcopy(new); mut(b); ok(pf.compare(src, b)[0] == "FAIL", "FAIL expected: " + what)
fails(lambda b: b.pop(), "one volume missing")
fails(lambda b: b[0]["over"].pop("IndirectLightingIntensity"), "IndirectLightingIntensity not carried")
fails(lambda b: b[0]["over"].__setitem__("AutoExposureMinBrightness", 0.35), "our exposure instead of the author's")
fails(lambda b: b[0]["box"].__setitem__("center", (b[0]["box"]["center"][0] + 50, b[0]["box"]["center"][1], b[0]["box"]["center"][2])), "bounds shifted 50 uu")
fails(lambda b: b[1].__setitem__("priority", 0.0), "priority")
fails(lambda b: b[1].__setitem__("enabled", False), "enabled")
fails(lambda b: b[1].__setitem__("unbound", True), "bounded volume became unbound")
fails(lambda b: b[1].__setitem__("blend_weight", 0.5), "blend weight")
ok(pf.compare(src, [dict(b, name="Renamed_%s" % i) for i, b in enumerate(new)])[0] == "OK", "names do not matter")
# a source without volumes is OK
ok(pf.compare([], [])[0] == "OK", "no source volume, none built")
# the editor legs use it
rs = open(os.path.join(ROOT, "restore_sky.py")).read()
ok('get_actor_label() == "PPV_Restored"' in rs, "restore_sky.py pins exposure only on the converter's own PPV_Restored")
ok("PPV-CHECK" in open(os.path.join(ROOT, "restore_ppv.py")).read() and "restore_ppv.py" in open(os.path.join(ROOT, "rebake.sh")).read(), "rebake.sh runs restore_ppv.py")
cs = pf.complete_settings({"bOverride_AutoExposureMinBrightness": True, "AutoExposureMinBrightness": 0.8, "bOverride_AutoExposureMaxBrightness": True, "bOverride_AutoExposureMethod": True, "bOverride_SceneColorTint": True, "bOverride_GrainJitter": True})
ok(cs["AutoExposureMaxBrightness"] == 1.0 and cs["AutoExposureMinBrightness"] == 0.8, "overridden without a value: the 4.15 default (Rooftops max 1.0, not 5.9's 8.0); a stored value is kept")
ok("AutoExposureMethod" not in cs and "GrainJitter" not in cs and cs["SceneColorTint"] == {"R": 1, "G": 1, "B": 1, "A": 1}, "enum left, no-counterpart never written, colour as RGBA")
ok("complete_settings" in open(os.path.join(ROOT, "faithful_restore.py")).read(), "faithful_restore.py completes the Settings of a PostProcessVolume")
print("test_ppv_fidelity: %d checks, %d failed" % tuple(n)); sys.exit(1 if n[1] else 0)
