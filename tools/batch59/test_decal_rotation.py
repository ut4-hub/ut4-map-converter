#!/usr/bin/env python3
"""test_decal_rotation.py: decal_rotation_check.py against a stubbed editor: check finds the 0/0/0 decals, fix mode corrects ONLY decals without a rotation in the dump."""
import os, sys, json, tempfile, types, runpy
ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..")
sys.path.insert(0, ROOT)
fail = 0
def ok(c, msg):
    global fail
    print(("ok   " if c else "FAIL ") + msg); fail += (not c)

class Rot:
    def __init__(s, roll=0.0, pitch=0.0, yaw=0.0): s.roll, s.pitch, s.yaw = roll, pitch, yaw
class Vec:
    def __init__(s, x, y, z): s.x, s.y, s.z = x, y, z
class DecalActor:
    def __init__(s, name, loc, rot): s.n, s.loc, s.rot, s.saved = name, loc, rot, None
    def get_actor_label(s): return s.n
    def get_name(s): return s.n
    def get_actor_location(s): return Vec(*s.loc)
    def get_actor_rotation(s): return s.rot
    def set_actor_rotation(s, r, tele=False): s.rot = r

def run(mode, dump, actors):
    un = types.ModuleType("unreal"); un.DecalActor = DecalActor; un.Rotator = Rot; un.Vector = Vec
    uc = types.ModuleType("ue_compat")
    saves = []
    uc.load_map = lambda pkg: "world"; uc.save_map = lambda w, pkg: saves.append(1) or True
    uc.actors = lambda: types.SimpleNamespace(get_all_level_actors=lambda: actors)
    sys.modules["unreal"], sys.modules["ue_compat"] = un, uc
    d = tempfile.mkdtemp(); jf = os.path.join(d, "a.json"); sf = os.path.join(d, "s.txt")
    json.dump(dump, open(jf, "w"))
    os.environ.update(MAPPORT_OUTPKG="/Game/X", MAPPORT_JSON=jf, MAPPORT_STATUS=sf, MAPPORT_DECAL_MODE=mode)
    runpy.run_path(os.path.join(ROOT, "decal_rotation_check.py"), run_name="__main__")
    return open(sf).read(), len(saves)

def dec(name, loc, rot=None):
    out = [{"Name": name, "Type": "DecalActor", "Outer": "PersistentLevel"}]
    p = {"RelativeLocation": dict(zip("XYZ", loc))}
    if rot is not None: p["RelativeRotation"] = rot
    out.append({"Name": "Decal_" + name, "Type": "DecalComponent", "Outer": name, "Properties": p})
    return out
dump = dec("A", (0, 0, 0)) + dec("B", (100, 0, 0)) + dec("C", (200, 0, 0), {"Pitch": 0.0, "Yaw": 30.0, "Roll": 0.0}) + dec("D", (300, 0, 0))
def level():
    return [DecalActor("A", (0, 0, 0), Rot(-0.0, 0.0, 0.0)), DecalActor("B", (100, 0, 0), Rot(0.0, -90.0, 0.0)),
            DecalActor("C", (200, 0, 0), Rot(0.0, 0.0, 0.0)), DecalActor("D", (300, 0, 0), Rot(0.0, 0.0, 0.0))]
act = level()
t, n = run("check", dump, act)
ok("DECAL-ROTATION-CHECK FAIL" in t and "decals=4 default=3 stored=1 matched=4 wrong=3" in t, "check: A and D (0/0/0) and C (stored 30, level 0) are wrong, B is right: " + t.splitlines()[0][:110])
ok(n == 0 and act[0].rot.pitch == 0.0, "check mode never saves or changes")
act = level()
t, n = run("fix", dump, act)
ok(act[0].rot.pitch == -90.0 and act[3].rot.pitch == -90.0, "fix: decals without a dump rotation get -90")
ok(act[2].rot.yaw == 0.0 and act[2].rot.pitch == 0.0, "fix: a decal WITH a stored rotation is never touched (GUARD)")
ok(act[1].rot.pitch == -90.0, "fix: a decal already at the default is left as it is")
ok(n == 1 and "fixed=2" in t and "wrong=1" in t.splitlines()[-2], "fix: saved once, 2 fixed, the stored one stays reported (wrong=1 after): " + t.splitlines()[-2][:160])
act = [DecalActor("A", (0, 0, 0), Rot(0.0, -90.0, 0.0))]
t, n = run("fix", dec("A", (0, 0, 0)), act)
ok("DECAL-ROTATION-CHECK OK" in t and n == 0, "a correct level: OK, no save")
act = [DecalActor("Z", (0, 0, 3.0), Rot(0.0, -90.0, 0.0))]
t, n = run("check", dec("A", (0, 0, 0)), act)
ok("OK" in t and "matched=1" in t, "name differs: matched by position within 5 units")
t, n = run("check", dec("A", (0, 0, 0)), [])
ok("FAIL" in t and "missing=1" in t, "decal missing in the level: FAIL")
sys.exit(1 if fail else 0)
