"""light_rotation_check.py -- the rotation of every author DirectionalLight / SpotLight against the finished level (check only, never saves).

The source dump omits a rotation that equals the class default (class_rot_default.py): the expected rotation is the dump's, else the class default
(directional -46, spot -90).  The level's light must point the same way within 1 degree (the beam direction; roll does not turn it).
env: MAPPORT_OUTPKG, MAPPORT_JSON (the dump), MAPPORT_STATUS
Prints:  LIGHT-ROTATION-CHECK OK|FAIL lights=N matched=N wrong=N missing=N first: <name expected(p,y) level(p,y) dev>
Callable on a finished level:  MAPPORT_OUTPKG=/Game/RecoveredMaps/<Map> MAPPORT_JSON=<dump> MAPPORT_STATUS=<file> run_editor.sh light_rotation_check.py <log>"""
import unreal, os, json, math
import sys as _sys
_f = globals().get('__file__') or ''
for _p in (os.environ.get('MAPPORT_SCRIPTS') or os.environ.get('MAPPORT_WORK', ''), os.path.dirname(os.path.abspath(_f)) if _f else ''):
    if _p and _p not in _sys.path: _sys.path.insert(0, _p)
import ue_compat as ue
import class_rot_default as CR

PKG = os.environ["MAPPORT_OUTPKG"]; SF = os.environ["MAPPORT_STATUS"]; TOL = 1.0
def m(s):
    with open(SF, "a") as f: f.write(str(s) + "\n")
open(SF, "w").close()
ex = json.load(open(os.environ["MAPPORT_JSON"], encoding="utf-8"))
comp_of = {}
for e in ex:
    if str(e.get("Type", "")) in ("DirectionalLightComponent", "SpotLightComponent"): comp_of.setdefault(e.get("Outer"), []).append(e)
src = []
for e in ex:
    if e.get("Type") in ("DirectionalLight", "SpotLight") and e.get("Outer") == "PersistentLevel":
        cs = comp_of.get(e["Name"]) or []
        if not cs: continue
        p = cs[0].get("Properties") or {}; l = p.get("RelativeLocation") or {}
        src.append(dict(name=e["Name"], cls=e["Type"], rot=CR.expected(e["Type"], p.get("RelativeRotation")), loc=(l.get("X", 0.0), l.get("Y", 0.0), l.get("Z", 0.0))))
world = ue.load_map(PKG); eas = ue.actors()
live = []; byname = {}
for a in eas.get_all_level_actors():
    if isinstance(a, (unreal.DirectionalLight, unreal.SpotLight)):
        live.append(a); byname[a.get_actor_label()] = a; byname.setdefault(a.get_name(), a)
def near(loc, cls):
    best = None; bd = 1e18
    for a in live:
        if a.get_class().get_name() != cls: continue
        w = a.get_actor_location(); d = math.dist((w.x, w.y, w.z), loc)
        if d < bd: best, bd = a, d
    return best if bd <= 5.0 else None
matched = wrong = missing = 0; first = []
for s in src:
    a = byname.get(s["name"])
    if a is None or a.get_class().get_name() != s["cls"]: a = near(s["loc"], s["cls"])
    if a is None: missing += 1; first.append("%s missing" % s["name"]); continue
    matched += 1; r = a.get_actor_rotation(); dev = CR.deviation(s["rot"], (r.pitch, r.yaw, r.roll))
    if dev > TOL: wrong += 1; first.append("%s expected(p%.1f,y%.1f) level(p%.1f,y%.1f) dev %.1f" % (s["name"], s["rot"][0], s["rot"][1], r.pitch, r.yaw, dev))
st = "OK" if not (wrong or missing) else "FAIL"
m("LIGHT-ROTATION-CHECK %s lights=%d matched=%d wrong=%d missing=%d%s" % (st, len(src), matched, wrong, missing, (" first: " + "; ".join(first[:6])) if first else ""))
m("done")
