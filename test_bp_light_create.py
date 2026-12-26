#!/usr/bin/env python3
"""test_bp_light_create.py - lights of map-local Blueprint actors that are already in the map without them (bp_light_create.py).
Fixture = the real FR-Poundhouse01 dump cut (testdata/poundhouse_bp_cut.json.gz + testdata/bpclasses): a rally pad (stock twin, no
light), two Windy lamps (plain Actor, spot light).  The engine API is a stub; the editor proof is a scratch build of the map."""
import glob, gzip, json, os, shutil, sys, tempfile, types
ROOT = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, ROOT)
import bp_templates as bt, bp_light_create as blc
n = [0, 0]
def ok(c, msg):
    n[0] += 1
    if not c: n[1] += 1; print("FAIL", msg)
tmp = tempfile.mkdtemp()
for f in glob.glob(os.path.join(ROOT, "testdata", "bpclasses", "*")):
    b = os.path.basename(f)
    if f.endswith(".gz"): open(os.path.join(tmp, b[:-3]), "wb").write(gzip.open(f).read())
    else: shutil.copy(f, tmp)
cd = bt.ClassDumps([tmp])
ex = json.load(gzip.open(os.path.join(ROOT, "testdata", "poundhouse_bp_cut.json.gz"), "rt"))
plan = dict((a["name"], a) for a in bt.plan_actors(ex, cd, lambda c: cd.get(c) is not None))
# a lamp in the map with no light: its spot light is to create, at the source world position, with the template values
pres, todo = blc.missing(plan["WindyLightBP5"], [], set(), bt.leaf)
ok(not pres and [c["name"] for c in todo] == ["SpotLight"], "plain-actor lamp without light: the spot is to create: %s" % [c["name"] for c in todo])
ok(max(abs(a - b) for a, b in zip(todo[0]["world"]["loc"], (-1415.0, -6416.0, 2604.0))) < 2.0, "at the source world position, not the relative one")
ok(todo[0]["props"].get("Intensity") == 60.0, "with the class template intensity")
# the rally pad: the light the stock twin lacks is the DynamicLight (the pad mesh is stock_inherited and is no light)
pres, todo = blc.missing(plan["BP_RallyPointPH2"], [], set(), bt.leaf)
ok([c["name"] for c in todo] == ["DynamicLight"], "rally pad: DynamicLight to create: %s" % [c["name"] for c in todo])
ok(todo[0]["props"].get("Intensity") == 0.0, "its template intensity is 0 (the graph drives the glow): created as the source has it")
# present by position (within 5 uu), whatever its name; present by stand-alone label; the construction script's lights never counted
wl = todo[0]["world"]["loc"]
pres, todo2 = blc.missing(plan["BP_RallyPointPH2"], [(wl[0] + 2, wl[1] - 2, wl[2])], set(), bt.leaf)
ok(len(pres) == 1 and not todo2, "a live light within 5 uu counts as present")
pres, todo2 = blc.missing(plan["BP_RallyPointPH2"], [(wl[0] + 40, wl[1], wl[2])], set(), bt.leaf)
ok(not pres and len(todo2) == 1, "a live light 40 uu away does not")
pres, todo2 = blc.missing(plan["BP_RallyPointPH2"], [], {"BPLIGHT_BP_RallyPointPH2_DynamicLight"}, bt.leaf)
ok(len(pres) == 1 and not todo2, "the stand-alone BPLIGHT_ light of repair_bp_lights.py counts: no second light is made")
pres, todo2 = blc.missing(plan["BP_RallyPointPH2"], [], {"BPLIGHT_BP_RallyPointPH_DynamicLight"}, bt.leaf)
ok(len(todo2) == 1, "the label of another actor does not")
# one live light cannot satisfy two source lights
two = {"name": "X", "comps": [dict(todo[0], name="L1"), dict(todo[0], name="L2")]}
pres, todo2 = blc.missing(two, [tuple(wl)], set(), bt.leaf)
ok(len(pres) == 1 and len(todo2) == 1, "one live light matches one source light only")
# create(): the stub records what is spawned and written
class V:
    def __init__(s, *a): s.a = a
class Rot:
    def __init__(s, **k): s.k = k
class Col:
    def __init__(s, **k): s.k = k
class Comp:
    def __init__(s): s.p = {}
    def set_editor_property(s, k, v): s.p[k] = v
    def get_name(s): return "lc"
class Act:
    def __init__(s, cls): s.cls, s.label, s.c = cls, None, Comp()
    def set_actor_label(s, l): s.label = l
    def get_component_by_class(s, c): return s.c
class PointLightComponent: pass
class SpotLightComponent: pass
class PointLight: pass
class SpotLight: pass
u = types.SimpleNamespace(PointLight=PointLight, SpotLight=SpotLight, PointLightComponent=PointLightComponent, SpotLightComponent=SpotLightComponent,
                          Vector=V, Rotator=Rot, Color=Col, ComponentMobility=types.SimpleNamespace(MOVABLE="MOVABLE"), LightUnits=types.SimpleNamespace(UNITLESS="UNITLESS"))
class Eas:
    def __init__(s): s.spawned = []
    def spawn_actor_from_class(s, cls, loc, rot): a = Act(cls); s.spawned.append((a, loc)); return a
e = Eas()
sp = blc.missing(plan["WindyLightBP5"], [], set(), bt.leaf)[1][0]
a, lc = blc.create(u, e, plan["WindyLightBP5"], sp, bt.leaf)
ok(a.label == "BPLIGHT_WindyLightBP5_SpotLight" and a.cls is SpotLight, "spot light actor, label BPLIGHT_<actor>_<component>")
ok(lc.p.get("mobility") == "MOVABLE" and lc.p.get("cast_shadows") is False and lc.p.get("intensity") == 60.0, "movable, no shadows, template intensity")
ok(lc.p.get("outer_cone_angle") and lc.p.get("light_color").k["r"] == 255, "cone angle and colour written")
rp = blc.missing(plan["BP_RallyPointPH2"], [], set(), bt.leaf)[1][0]
a2, lc2 = blc.create(u, e, plan["BP_RallyPointPH2"], rp, bt.leaf)
ok(a2.cls is PointLight and "outer_cone_angle" not in lc2.p and lc2.p.get("use_temperature") is True, "point light: no cone, temperature from the template")
# wiring: the leg creates, counts the stand-alone lights, names the gaps and does not fail on them
src = open(os.path.join(ROOT, "restore_bp_actors.py")).read(); rp_ = open(os.path.join(ROOT, "repair_bp_lights.py")).read()
ok("blc.missing(" in src and "blc.create(" in src and "LIGHT-CREATED" in src, "restore_bp_actors.py creates the missing lights")
ok("blc.label_of(a[\"name\"]" in src, "restore_bp_actors.py counts a stand-alone BPLIGHT_ light as the actor's light")
ok("BP-ACTOR-GAP" in src and 'GAP_KEYS = ("SkeletalMesh", "AnimClass", "Template")' in src and 'k_ == "StaticMesh"' in src, "skeletal mesh / anim class / particle are a named gap, a missing static mesh still fails")
ok("blc.create(" in rp_, "repair_bp_lights.py uses the same creation")
print("test_bp_light_create: %d checks, %d failed" % tuple(n))
sys.exit(1 if n[1] else 0)
