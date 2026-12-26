#!/usr/bin/env python3
"""Unit test of volume_props.py and of its use in rebuild_volumes.py (the editor leg is run here against a fake `unreal`).
Data: the volumes of FR-ChocolateFactory as dumped (host-a, 2026-12-25).  python3 test_volume_props.py"""
import ast, json, os, re, sys, types
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
import volume_props as vp
fails = []
def ok(c, w):
    print(("ok   " if c else "FAIL ") + w)
    if not c: fails.append(w)
E = json.load(open(os.path.join(HERE, "testdata", "volumes_chocolate.json")))
by = {e["Name"]: e for e in E}
pv = by["UTPainVolume_2"]
w = vp.wanted(pv)
ok(vp.class_path({"ObjectName": "BlueprintGeneratedClass'UTDmg_FellNoGib_C'", "ObjectPath": "UnrealTournament/Content/tidu/FR_ForestRuins/UTDmg_FellNoGib.1"})
   == "/Game/tidu/FR_ForestRuins/UTDmg_FellNoGib.UTDmg_FellNoGib_C", "FR-Gardens01: damage type path of the dump -> loadable class path")
ok(vp.class_path({"ObjectName": "Class'UTDmgType_Drown'", "ObjectPath": "/Script/UnrealTournament"}) == "/Script/UnrealTournament.UTDmgType_Drown", "native class path stays")
ok(w["DamagePerSec"] == 75.0 and w["bEntryPain"] is True and w["PainInterval"] == 0.25 and "DamageType" in w, "UTPainVolume_2: 75 damage/s, entry pain, 0.25 s interval, damage type are the author's")
ok(vp.py_names("bEntryPain") == ["entry_pain", "bEntryPain"] and vp.py_names("DamagePerSec")[0] == "damage_per_sec" and vp.py_names("bIsTeamSafeVolume")[0] == "is_team_safe_volume", "python property names")
# the brush fallback of reconstruct_volumes.py: damage only, 25 by default
diff, un = vp.compare(w, {"DamagePerSec": 25.0, "bEntryPain": False, "PainInterval": 0.5, "DamageType": {"ObjectName": "Class'UTDmgType_Generic'"}})
ok(sorted(d[0] for d in diff) == ["DamagePerSec", "DamageType", "PainInterval", "bEntryPain"], "the fallback's values differ in all four properties")
diff, un = vp.compare(w, {"DamagePerSec": 75.0, "bEntryPain": True, "PainInterval": 0.25, "DamageType": {"ObjectName": "Class'UTDmgType_Drown'"}})
ok(diff == [] and un == [], "the author's values compare equal (class name, float, bool)")
ok(vp.compare({"TeamIndex": 1}, {})[1] == ["TeamIndex"], "a property the volume does not have is 'unreadable', not different")
gv = by["BoxBrush27_1"]
ok(vp.wanted(gv) == {"TeamIndex": 1, "bIsDefenderBase": True, "bIsTeamSafeVolume": True}, "UTGameVolume: team index and the team-safe / defender flags")
ok(vp.verdict(10, 3, 9, 4, 4, [], [], []).startswith("VOLUME-PROPS-CHECK OK ") and vp.verdict(10, 3, 9, 4, 3, ["x"], []).startswith("VOLUME-PROPS-CHECK FAIL "), "OK / FAIL line")
ok(vp.verdict(5, 2, 4, 0, 0, [], ["V.DamagePerSec"]).startswith("VOLUME-PROPS-CHECK FAIL") and "critical_unreadable=1" in vp.verdict(5, 2, 4, 0, 0, [], ["V.DamagePerSec"]), "unreadable DamagePerSec: FAIL")
for k in ("bEntryPain", "TeamIndex", "bIsTeamSafeVolume"):
    ok(vp.verdict(5, 2, 4, 0, 0, [], ["V." + k]).startswith("VOLUME-PROPS-CHECK FAIL"), "unreadable %s: FAIL" % k)
ok(vp.verdict(5, 2, 4, 0, 0, [], ["V.Priority"]).startswith("VOLUME-PROPS-CHECK OK"), "unreadable Priority alone: not a failure (counted)")
v = vp.verdict(5, 2, 4, 0, 0, [], [], ["UTPainVolume_2", "UTWaterVolume_1"])
ok(v.startswith("VOLUME-PROPS-CHECK FAIL") and "missing_in_level=2" in v and "UTPainVolume_2" in v, "a dump volume with author properties and no counterpart: FAIL, counted and named")
ok(vp.skipped("no dump").startswith("VOLUME-PROPS-CHECK FAIL"), "'skipped: no dump' is a FAIL line")
# the editor leg against a fake unreal: set what differs, verify, report
src = open(os.path.join(HERE, "rebuild_volumes.py")).read()
tree = ast.parse(src)
body = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name in ("_cur", "_set", "props_pass")]
ok(len(body) == 3, "rebuild_volumes.py has _cur, _set and props_pass")
class V2:
    def __init__(s, x, y): s.x, s.y = x, y
class V3(V2):
    def __init__(s, x, y, z): super().__init__(x, y); s.z = z
class Cls:
    def __init__(s, n): s.n = n
    def get_name(s): return s.n
fake = types.ModuleType("unreal"); fake.Vector2D = V2; fake.Vector = V3
fake.load_class = lambda o, p: Cls(p.split(".")[-1])
class Actor:
    def __init__(s, label, **p): s.label, s.p = label, dict(p)
    def get_actor_label(s): return s.label
    def get_editor_property(s, n):
        if n not in s.p: raise Exception("no " + n)
        return s.p[n]
    def set_editor_property(s, n, v): s.p[n] = v
log = []
ns = {"unreal": fake, "vp": vp, "re": re, "m": log.append}
exec(compile(ast.Module(body=body, type_ignores=[]), "rv", "exec"), ns)
a = Actor("Recon_Vol_UTPainVolume_2", damage_per_sec=25.0, entry_pain=False, pain_interval=0.5, damage_type=Cls("UTDmgType_Generic"))
st, still, un = ns["props_pass"]({"UTPainVolume_2": pv}, [a], True)
ok(a.p["damage_per_sec"] == 75.0 and a.p["entry_pain"] is True and a.p["pain_interval"] == 0.25 and a.p["damage_type"].get_name() == "UTDmgType_Drown", "the rebuilt volume gets the author's four properties")
ok(st["before"] == 4 and st["set"] == 4 and still == [], "4 differed, 4 set, none still different: %s" % st)
b = Actor("UTPainVolume_2", damage_per_sec=25.0, entry_pain=False, pain_interval=0.25, damage_type=Cls("UTDmgType_Drown"))
st, still, un = ns["props_pass"]({"UTPainVolume_2": pv}, [b], False)
ok(len(still) == 2 and "damage_per_sec" not in b.p.get("x", "") and b.p["damage_per_sec"] == 25.0, "report-only pass (probe mode) lists the 2 differences and changes nothing")
st, still, un = ns["props_pass"]({"UTPainVolume_2": pv, "UTPainVolume_gone": pv}, [Actor("UTPainVolume_2", damage_per_sec=75.0, entry_pain=True, pain_interval=0.25, damage_type=Cls("UTDmgType_Drown"))], False)
ok(st["missing"] == ["UTPainVolume_gone"], "props_pass names the dump volume that has no counterpart in the level")
a2 = Actor("UTPainVolume_2", pain_interval=0.25)       # no damage_per_sec / entry_pain property on this class
st, still, un = ns["props_pass"]({"UTPainVolume_2": pv}, [a2], False)
ok("UTPainVolume_2.DamagePerSec" in un and vp.verdict(1, st["with"], st["props"], st["before"], 0, still, un, st["missing"]).startswith("VOLUME-PROPS-CHECK FAIL"), "the editor leg reports the unreadable critical property and FAILs")
ok(vp.verdict(1, st["with"], st["props"], st["before"], 0, ["x"], [], []).startswith("VOLUME-PROPS-CHECK FAIL"), "an unset difference is VOLUME-PROPS-CHECK FAIL")
ok("vp.skipped(" in src, "rebuild_volumes.py prints the FAIL line when the dump cannot be read")
rb = open(os.path.join(HERE, "rebake.sh")).read()
ok("VOLUME-PROPS-CHECK" in rb, "rebake.sh prints the VOLUME-PROPS-CHECK line (the buildwarn pattern holds a FAIL)")
print("%d failed" % len(fails)); sys.exit(1 if fails else 0)
