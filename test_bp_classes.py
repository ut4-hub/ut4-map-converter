#!/usr/bin/env python3
"""Level A: Blueprint-class restore on fixtures cut from the real dumps (FR-Poundhouse01, FR-Oudegracht).
Pure python: bp_templates / bp_ignore (no engine).  The engine part of restore_bp_actors.py is not run here."""
import glob, gzip, json, os, shutil, sys, tempfile
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
import bp_templates as bt, bp_ignore
fails = []
def ok(c, w):
    print(("ok   " if c else "FAIL ") + w)
    if not c: fails.append(w)
tmp = tempfile.mkdtemp()
for f in glob.glob(os.path.join(HERE, "testdata", "bpclasses", "*")):
    b = os.path.basename(f)
    if f.endswith(".gz"): open(os.path.join(tmp, b[:-3]), "wb").write(gzip.open(f).read())
    else: shutil.copy(f, tmp)
cd = bt.ClassDumps([tmp])
ex = json.load(gzip.open(os.path.join(HERE, "testdata", "poundhouse_bp_cut.json.gz"), "rt"))
plan = dict((a["name"], a) for a in bt.plan_actors(ex, cd, lambda c: cd.get(c) is not None))
ok(set(plan) == {"BP_RallyPointPH2", "MontageTrigger", "WindyLightBP", "WindyLightBP5"}, "plan: the four cut actors, got %s" % sorted(plan))
comp = lambda a, n: next(c for c in plan[a]["comps"] if c["name"] == n)
W5 = plan["WindyLightBP5"]

# --- class-wide: a Blueprint's spot light is added with its world transform, from the class template + attach chain
sp = comp("WindyLightBP5", "SpotLight")
ok(max(abs(a - b) for a, b in zip(sp["world"]["loc"], (-1415.0, -6416.0, 2604.0))) < 2.0, "WindyLightBP5 spot light world location %s (source: lamp root + arm offset, not the relative 633,0,-121)" % [round(x) for x in sp["world"]["loc"]])
assets = {"missing": ("skeletalmesh/bouncingstreetlight_skel", "P_PH_rallyfire")}
def asset_ok(p): return not any(m in p for m in assets["missing"])
st = {}
txt, exp = bt.actor_t3d(W5, "/Script/Engine.Actor", set(), None, asset_ok, stats=st)
blk = txt.split('Begin Object Name="SpotLight"')[1].split("End Object")[0]
ok("Class=/Script/Engine.SpotLightComponent" in txt and "AttachParent=DefaultSceneRoot" in blk, "T3D adds the SpotLightComponent attached to the lamp root")
ok("Intensity=60.000000" in blk and "OuterConeAngle=35.785923" in blk and "LightColor=(B=191,G=242,R=255,A=255)" in blk, "spot light carries the template intensity, cone and colour")
ok("Mobility=EComponentMobility::Movable" in blk and "CastShadows=False" in blk, "spot light is movable, no shadows (as lights_fix makes its lights)")
ok(st.get("light_added") == 1, "stats light_added=1")
# --- skeletal mesh whose asset is not in the tree: named, not silent
ok("SkeletalMesh=" not in txt and st.get("mesh_missing") and "bouncingstreetlight_skel" in st["mesh_missing"][0], "missing skeletal asset is reported in mesh_missing")
ok(any(d[2] == "SkeletalMesh" and d[1] == "SkeletalMeshComponent" for d in W5.get("dropped", [])), "the actor carries the dropped (component, class, property, asset)")
txt2, exp2 = bt.actor_t3d(W5, "/Script/Engine.Actor", set(), None, lambda p: True, stats={})
ok("SkeletalMesh=SkeletalMesh'" in txt2 and "SkeletalMeshAsset=" in txt2 and exp2 == ["bouncingstreetlight_skel"], "with the asset present the skeletal component is written (SkeletalMesh + SkeletalMeshAsset) and expected")

# --- stock-parented Blueprint: the pad is an override of the stock BP_RallyPoint's component
R = plan["BP_RallyPointPH2"]
ok(comp("BP_RallyPointPH2", "SM_RallyPad")["stock_inherited"] and not comp("BP_RallyPointPH2", "CollisionCylinder")["stock_inherited"]
   and not comp("BP_RallyPointPH2", "DynamicLight")["stock_inherited"], "SM_RallyPad is flagged stock_inherited (its stock relative transform is in no dump); the capsule and the light are not")
live = {"CollisionCylinder", "Decal", "SM_RallyPad", "DynamicLight"}
st = {}
txt, exp = bt.actor_t3d(R, "/Game/x/BP_RallyPoint.BP_RallyPoint_C", live, "CollisionCylinder", asset_ok, stats=st)
pad = txt.split('Begin Object Name="SM_RallyPad"')[1].split("End Object")[0]
ok("StaticMesh=StaticMesh'" in pad and "PH_RallyPoint" in pad and "RelativeLocation" not in pad and "RelativeScale3D=(X=0.800000" in pad and exp == ["SM_RallyPad"],
   "the pad gets the map's mesh and scale on the stock component, and no location (the stock one stays)")
dl = txt.split('Begin Object Name="DynamicLight"')
ok(len(dl) == 2 and "RelativeLocation" in dl[1].split("End Object")[0] and "Intensity" not in dl[1].split("End Object")[0], "the stock twin's DynamicLight is moved to the source place, its brightness left to the graph")
ok(any(d[2] == "Template" and "P_PH_rallyfire" in d[3] for d in R.get("dropped", [])), "the fire effect (particle system not in the tree) is named as a dropped asset")
# --- worldwide light rule of lights_fix.py
ac = bt.level_actor_classes(ex)
ok(bt.blueprint_owned(ac, "WindyLightBP5") and bt.blueprint_owned(ac, "BP_RallyPointPH2"), "lights_fix: a Windy lamp / rally point is Blueprint-owned (its spot is not spawned as a stand-alone light)")
ok(not bt.blueprint_owned({"SpotLight14": "/Script/Engine.SpotLight"}, "SpotLight14"), "lights_fix: a real SpotLight actor still is")

# --- ignore list: evidence-based, and NOT the shark
for c in ("Screenshots_C", "ScreenshotController_C", "ScreenshotController_BO_C", "MapScaler_C"):
    ok(bp_ignore.ignored("/Game/x/%s.%s" % (c[:-2], c))[0] == "authoring", "%s is an authoring helper on the ignore list" % c)
ok(bp_ignore.ignored("/Game/tidu/fr_rocketeer/MontageTrigger.MontageTrigger_C")[0] == "cosmetic", "MontageTrigger_C is cosmetic")
mt = plan["MontageTrigger"]
ok([c["class"].rsplit(".", 1)[-1] for c in mt["comps"] if c["name"] == "Box"] == ["BoxComponent"] and not any("Damage" in v or "Kill" in v for v in json.dumps(cd.by_name["MontageTrigger_C"].ex).split('"')),
   "MontageTrigger's dump has a box and no damage / kill name")
ok(bp_ignore.ignored("BP_SharkArea_C") is None and bp_ignore.ignored("BP_Shark_C") is None, "the shark classes are NOT ignored (gameplay)")
sa, sh, dm = cd.by_name["BP_SharkArea_C"], cd.by_name["BP_Shark_C"], cd.by_name["SharkDMG_C"]
ok("UTDmgType_Crushed" in json.dumps(dm.cls["SuperStruct"]) and any("AsUTCharacter" in e["Name"] for e in sh.ex) and any("Hit" in e["Name"] and e.get("Type") == "Function" for e in sh.ex),
   "evidence: SharkDMG_C is a UTDmgType_Crushed, BP_Shark_C casts a hit to UTCharacter")
ok(any(e["Name"] == "Sphere_GEN_VARIABLE" and e["Properties"]["SphereRadius"] == 3000.0 for e in sa.ex) and any("IsSwimming" in e["Name"] for e in sa.ex),
   "evidence: BP_SharkArea_C is a radius-3000 pawn-overlap sphere that asks IsSwimming")
print("%d failed" % len(fails)); sys.exit(1 if fails else 0)
