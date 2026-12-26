#!/usr/bin/env python3
"""test_bp_light_values.py - the author's per-instance light values of a stock Blueprint actor (bp_light_values.py).  Fixture
testdata/bp_light_serenity.json = the light-component exports of FR-Serenity_UT4's BP_WallTorch78 (Intensity 9000, AttenuationRadius 3000,
no UCSModifiedProperties), BP_TeamDeco4 (radius and colour listed in UCSModifiedProperties: the script owns them) and BP_TeamDeco_LightDetail3.
The editor API is replaced by a stub here; the editor proof is a scratch copy of the built level (HANDOFF class 29)."""
import json, os, sys, types
ROOT = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, ROOT)
u = types.ModuleType("unreal")
class _E:
    def __init__(s, n): s.n = n
    def __eq__(s, o): return isinstance(o, _E) and s.n == o.n
    def __repr__(s): return s.n
u.ComponentMobility = types.SimpleNamespace(STATIC=_E("STATIC"), STATIONARY=_E("STATIONARY"), MOVABLE=_E("MOVABLE"))
u.LightUnits = types.SimpleNamespace(UNITLESS=_E("UNITLESS"))
class Color:
    def __init__(s, r=0, g=0, b=0, a=255): s.r, s.g, s.b, s.a = r, g, b, a
u.Color = Color
class LightComponent: pass
u.LightComponent = LightComponent
sys.modules["unreal"] = u
import bp_light_values as blv
n = [0, 0]
def ok(c, msg):
    n[0] += 1
    if not c: n[1] += 1; print("FAIL", msg)
class Comp(LightComponent):
    def __init__(s, name, **kw):
        s.name = name
        s.p = dict(intensity=5500.0, attenuation_radius=375.0, light_color=Color(255, 175, 96), temperature=6500.0, use_temperature=False,
                   cast_shadows=False, mobility=u.ComponentMobility.STATIONARY, intensity_units=u.LightUnits.UNITLESS); s.p.update(kw)
    def get_name(s): return s.name
    def get_editor_property(s, k): return s.p[k]
    def set_editor_property(s, k, v): s.p[k] = v
class Actor:
    def __init__(s, label, comp): s.label, s.comp = label, comp
    def get_actor_label(s): return s.label
    def get_components_by_class(s, cls): return [s.comp]
ex = json.load(open(os.path.join(ROOT, "testdata", "bp_light_serenity.json")))
idx = blv.index(ex)
ok(sorted(idx) == ["BP_TeamDeco4", "BP_TeamDeco_LightDetail3", "BP_WallTorch78"], "every actor with author light values is indexed: %s" % sorted(idx))
tk = blv.author_keys(idx["BP_WallTorch78"][0])
ok(set(tk) >= {"Intensity", "AttenuationRadius", "LightColor", "Temperature"}, "torch: the author's intensity, radius, colour: %s" % tk)
dk = blv.author_keys(idx["BP_TeamDeco4"][0])
ok("AttenuationRadius" not in dk and "LightColor" not in dk and "Intensity" in dk, "team deco: radius and colour belong to the construction script (UCSModifiedProperties): %s" % dk)
# BEFORE: the torch as the gameplay leg left it (class defaults) differs from the source in intensity and radius
t = Actor("RESTORED_BP_WallTorch78", Comp("PointLight"))
bad = blv.diffs(t, idx["BP_WallTorch78"])
keys = {b[1] for b in bad}
ok({"Intensity", "AttenuationRadius"} <= keys, "old behaviour (class defaults 5500 / 375) is reported as different: %s" % bad)
# AFTER: with the author's values written it matches
done = blv.apply(t, idx["BP_WallTorch78"])
ok(done.get("Intensity") == 1 and done.get("AttenuationRadius") == 1, "apply writes the source values: %s" % done)
ok(t.comp.p["intensity"] == 9000.0 and t.comp.p["attenuation_radius"] == 3000.0, "values on the component")
ok(blv.diffs(t, idx["BP_WallTorch78"]) == [], "after apply there is no difference")
# a team deco whose script produced the same values: nothing to do, the script-owned colour is never written
d = Actor("RESTORED_BP_TeamDeco4", Comp("Light", intensity=60000.0))
col = d.comp.p["light_color"]
blv.apply(d, idx["BP_TeamDeco4"])
ok(d.comp.p["light_color"] is col and d.comp.p["attenuation_radius"] == 375.0, "script-owned colour and radius untouched")
# missing component is a difference
ok(blv.diffs(Actor("x", Comp("Other")), idx["BP_WallTorch78"])[0][1] == "<component>", "component missing is reported")
src = open(os.path.join(ROOT, "import_gameplay.py")).read(); rb = open(os.path.join(ROOT, "rebake.sh")).read()
ok("blv.apply(" in src, "import_gameplay.py applies the light values when it spawns a Blueprint actor")
ok("restore_bp_light_values.py" in rb and rb.count("BP-LIGHT-VALUES-CHECK") >= 1, "rebake.sh runs the leg and prints its check line")
lv=open(os.path.join(ROOT,"light_values_check.py")).read()
ok("LIGHT-VALUES-CHECK" in lv and "BPVAL_" in lv and "dynamic" in lv, "light_values_check.py checks every light, by name or position, and reports unbaked (Movable) ones")
ok("light_values_check.py" in rb, "rebake.sh runs light_values_check.py")
print("test_bp_light_values: %d checks, %d failed" % tuple(n))
sys.exit(1 if n[1] else 0)
