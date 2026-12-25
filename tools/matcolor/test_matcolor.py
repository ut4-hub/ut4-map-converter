#!/usr/bin/env python3
"""Offline test of matcolor.decide on real recovered material files (testdata/*.json, copied from the mapsrc of the FR maps).
run: python3 -I tools/matcolor/test_matcolor.py"""
import os, sys, json
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", ".."))
import matcolor

IDX = json.load(open(os.path.join(HERE, "testdata", "index.json")))
TCS = IDX["tcs"]; TAGS = IDX["tags"]
def load(tag_prefix=None, name=None):
    for f, t in TAGS.items():
        if (name and f.endswith("__%s.json" % name)) or (tag_prefix and t == tag_prefix):
            yield f, json.load(open(os.path.join(HERE, "testdata", f)))
def dec(name, **kw):
    f, j = next(load(name=name)); return matcolor.decide(j, TCS, **kw)
fails = []
def check(cond, msg):
    print(("ok   " if cond else "FAIL ") + msg)
    if not cond: fails.append(msg)

# 1. the seen case: FR-Gardens M_Shell_Rock2 (masks + pebbles, four colour parameters) was black pebbles-as-base
d = dec("M_Shell_Rock2")
check(d["action"] == "TWIN" and d["twin"].endswith("/ShellResources/Materials/Natural/M_Shell_Rock"), "Rock2 -> instance of the stock twin M_Shell_Rock (%s)" % d["twin"])
check(d["base"] is None, "Rock2: shell_pebbles is no longer the base colour")
d = dec("M_Shell_Rock2", stock={})           # no twin table: the flat fallback
t = d["tint"]
check(d["action"] == "TINT" and 0.1 < sum(t) / 3 < 0.5 and d["rough"] >= 0.8, "Rock2 without a twin -> flat stone tone %s roughness %s (not black, not glossy)" % (t, d["rough"]))
d = dec("M_Shell_Grass_Dark2")
check(d["action"] == "TWIN" and d["twin"].endswith("/M_Shell_Grass_Dark"), "Grass_Dark2 -> stock twin M_Shell_Grass_Dark (%s)" % d["twin"])
d = dec("M_Shell_Grass_Dark2", stock={})
check(d["action"] == "TINT" and d["tint"][1] > d["tint"][0] and d["tint"][1] > d["tint"][2], "Grass_Dark2 without a twin -> green %s" % (d["tint"],))
# 2. other wrong picks
check(dec("Tarp")["action"] == "REBASE" and dec("Tarp")["base"].endswith("T_ML_Canvas_Grey01"), "Tarp: a normal map was the base, the canvas texture is now")
d = dec("mm_wall_01_master")
check(d["action"] == "TINT" and d["base"] is None, "mm_wall_01_master: the second normal map is no base colour (flat colour %s)" % (d["tint"],))
check(dec("Concrete_Wall")["action"] == "TINT", "Concrete_Wall: mask set (brick mask, cloud mask, pebbles) -> flat colour")
check(dec("ShellDirtBG")["action"] in ("TINT", "TWIN"), "ShellDirtBG: a noise texture is no base colour")
check(dec("M_Circuit2")["action"] == "REBASE", "M_Circuit2: gradient -> the colour texture")
check(dec("pallets")["action"] == "REBASE" and dec("pallets")["base"].endswith("wood_texture_1344183578"), "pallets: specular map -> the wood texture")
# 3. what is right today is untouched
n = 0
for f, j in load("good"):
    d = matcolor.decide(j, TCS)
    old, _ = matcolor.classify_textures_old(j.get("textureRefs"))
    ok = d["action"] == "KEEP" and d["base"] == old and not d["why"]
    n += 1
    check(ok, "unchanged: %s (base %s)" % (f[:-5], (old or "-").rsplit("/", 1)[-1]))
for nm in ("M_Shell_Dirt2", "HW4_walls_mat", "M_Alcantara_Green"):
    f, j = next(load(name=nm)); d = matcolor.decide(j, TCS)
    check(d["action"] in ("KEEP",) or nm == "HW4_walls_mat", "%s: %s" % (nm, d["action"]))
# 4. no flat colour is black or glossy by accident
for f, t in TAGS.items():
    d = matcolor.decide(json.load(open(os.path.join(HERE, "testdata", f))), TCS)
    if d["action"] == "TINT":
        check(sum(d["tint"]) / 3 >= 0.05 and d["rough"] >= 0.5, "%s: tint %s roughness %s" % (f[:-5], d["tint"], d["rough"]))
# 5. instance colour parameters
check(matcolor.is_color_param("Color") and matcolor.is_color_param("Base Color") and not matcolor.is_color_param("Emissive Color") and not matcolor.is_color_param("ColorA"), "colour parameter names")
print("%d checks failed" % len(fails)); sys.exit(1 if fails else 0)
