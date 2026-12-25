#!/usr/bin/env python3
"""Offline test of landscape_color.plan on FR-Canyon_MMT's real Terrain_Mat2 files and component layer allocations."""
import os, sys, json
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", ".."))
import landscape_color as lc, matcolor_landscape
D = os.path.join(HERE, "testdata", "landscape")
mats = {}
for f in ("Terrain_Mat2", "Terrain_Mat2_Inst"):
    j = json.load(open(os.path.join(D, f + ".json"))); mats[j["target"]] = j
rec = lambda p: mats.get(p)
comp = json.load(open(os.path.join(D, "canyon_mmt_comp_layers.json")))
fails = []
def check(c, msg):
    print(("ok   " if c else "FAIL ") + msg)
    if not c: fails.append(msg)
p = lc.plan("UnrealTournament/Content/madandy/Materials/Terrain_Mat2_Inst.0", comp, rec, lambda x: False, matcolor_landscape.LAYERED)
check(p["kind"] == "LAYERS", "Canyon_MMT Terrain_Mat2_Inst is layered -> LAYERS (%s)" % p["why"])
check(len(p["layer_tex"]) == 4 and all(t[0].rsplit("/", 1)[-1].startswith("MA_Ground_") and "nrm" not in t[0] and "RGH" not in t[0] for t in p["layer_tex"].values()), "four layers matched to their colour textures: %s" % {k: v[0].rsplit("/", 1)[-1] for k, v in p["layer_tex"].items()})
check(set(p["comp_layer"]) == set(comp) and all(v in p["layer_tex"] for v in p["comp_layer"].values()), "every component got a layer with a texture")
check(all(p["comp_layer"][c] == ls[0] for c, ls in comp.items() if len(ls) == 1), "single-layer components keep their layer")
q = lc.plan("/Game/RestrictedAssets/Environments/Materials/Blank_concrete", {}, lambda x: None, lambda x: True, matcolor_landscape.LAYERED)
check(q["kind"] == "PLAIN-TREE" and q["material"].endswith("Blank_concrete"), "plain stock material is used as it is")
q = lc.plan("/Game/RestrictedAssets/Environments/ShellResources/Materials/Loh/Loh_SAND01", {"c": ["Dirt_LayerInfo", "Grass_LayerInfo"]}, lambda x: None, lambda x: True, matcolor_landscape.LAYERED)
check(q["kind"] in ("LAYERS", "SAND") and q["kind"] != "PLAIN-TREE", "stock layered material is never applied to the mesh (%s)" % q["kind"])
q = lc.plan("/Game/x/Missing", {}, lambda x: None, lambda x: False, {})
check(q["kind"] == "SAND", "unknown material -> sand fallback (reported)")
print("%d checks failed" % len(fails)); sys.exit(1 if fails else 0)
