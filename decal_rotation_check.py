"""decal_rotation_check.py -- the rotation of every author DecalActor against the finished level (check; fix mode corrects, saves only then).

The source dump omits a rotation that equals the class default (class_rot_default.py): a DecalActor without a RelativeRotation lies at pitch -90 (it projects
onto the floor); the hand-off levels stored 0/0/0 (CelticCavesV14 73 floor arrows).  The roll is compared too (it turns the pattern).
GUARD: only decals WITHOUT a rotation in the dump are ever changed; a decal with a stored rotation is compared (reported as kept) and never touched.
Decals are not part of the light bake (no static lighting primitive), so a fix leaves the built lighting as it is: the repair path proves that with builtdata_same.py.
env: MAPPORT_OUTPKG, MAPPORT_JSON (the dump), MAPPORT_STATUS; MAPPORT_DECAL_MODE=check (default) | fix
Prints:  DECAL-ROTATION-CHECK OK|FAIL decals=N default=N stored=N matched=N wrong=N missing=N [fixed=N] first: <name expected(p,y,r) level(p,y,r) dev>
Callable on a finished level:  MAPPORT_OUTPKG=/Game/RecoveredMaps/<Map> MAPPORT_JSON=<dump> MAPPORT_STATUS=<file> run_editor.sh decal_rotation_check.py <log>"""
import unreal, os, json, math
import sys as _sys
_f = globals().get('__file__') or ''
for _p in (os.environ.get('MAPPORT_SCRIPTS') or os.environ.get('MAPPORT_WORK', ''), os.path.dirname(os.path.abspath(_f)) if _f else ''):
    if _p and _p not in _sys.path: _sys.path.insert(0, _p)
import ue_compat as ue
import class_rot_default as CR

PKG = os.environ["MAPPORT_OUTPKG"]; SF = os.environ["MAPPORT_STATUS"]; TOL = 1.0
FIX = os.environ.get("MAPPORT_DECAL_MODE", "check") == "fix"
def m(s):
    with open(SF, "a") as f: f.write(str(s) + "\n")
open(SF, "w").close()
ex = json.load(open(os.environ["MAPPORT_JSON"], encoding="utf-8"))
comp_of = {}
for e in ex:
    if str(e.get("Type", "")) == "DecalComponent": comp_of.setdefault(e.get("Outer"), []).append(e)
src = []
for e in ex:
    if e.get("Type") == "DecalActor" and e.get("Outer") == "PersistentLevel":
        cs = comp_of.get(e["Name"]) or []
        if not cs: continue
        p = cs[0].get("Properties") or {}; l = p.get("RelativeLocation") or {}
        src.append(dict(name=e["Name"], stored=bool(p.get("RelativeRotation")), rot=CR.expected("DecalActor", p.get("RelativeRotation")),
                        loc=(l.get("X", 0.0), l.get("Y", 0.0), l.get("Z", 0.0))))
world = ue.load_map(PKG); eas = ue.actors()
live = []; byname = {}
for a in eas.get_all_level_actors():
    if isinstance(a, unreal.DecalActor):
        live.append(a); byname[a.get_actor_label()] = a; byname.setdefault(a.get_name(), a)
used = set()
def near(loc):
    best = None; bd = 1e18
    for a in live:
        if id(a) in used: continue
        w = a.get_actor_location(); d = math.dist((w.x, w.y, w.z), loc)
        if d < bd: best, bd = a, d
    return best if bd <= 5.0 else None
matched = wrong = missing = fixed = 0; first = []
for s in src:
    a = byname.get(s["name"])
    if a is None or id(a) in used: a = near(s["loc"])
    if a is None: missing += 1; first.append("%s missing" % s["name"]); continue
    used.add(id(a)); matched += 1; r = a.get_actor_rotation(); dev = CR.rot_angle(s["rot"], (r.pitch, r.yaw, r.roll))
    if dev > TOL:
        wrong += 1; first.append("%s expected(p%.1f,y%.1f,r%.1f) level(p%.1f,y%.1f,r%.1f) dev %.1f%s" % (s["name"], s["rot"][0], s["rot"][1], s["rot"][2], r.pitch, r.yaw, r.roll, dev, "" if not s["stored"] else " STORED-NOT-TOUCHED"))
        if FIX and not s["stored"]:              # the guard: a rotation the dump carries is the author's, never replaced
            try:
                a.set_actor_rotation(unreal.Rotator(roll=s["rot"][2], pitch=s["rot"][0], yaw=s["rot"][1]), False); fixed += 1
            except Exception as e2:
                first.append("%s set failed: %s" % (s["name"], str(e2)[:80]))
if FIX and fixed:
    m("save_map ok=%s" % ue.save_map(world, PKG))
    world = ue.load_map(PKG); eas = ue.actors()
    live = [a for a in eas.get_all_level_actors() if isinstance(a, unreal.DecalActor)]
    byname = {}; used = set()
    for a in live: byname[a.get_actor_label()] = a; byname.setdefault(a.get_name(), a)
    wrong = 0; first = []
    for s in src:
        a = byname.get(s["name"])
        if a is None or id(a) in used: a = near(s["loc"])
        if a is None: continue
        used.add(id(a)); r = a.get_actor_rotation(); dev = CR.rot_angle(s["rot"], (r.pitch, r.yaw, r.roll))
        if dev > TOL: wrong += 1; first.append("%s expected(p%.1f,y%.1f,r%.1f) level(p%.1f,y%.1f,r%.1f) dev %.1f" % (s["name"], s["rot"][0], s["rot"][1], s["rot"][2], r.pitch, r.yaw, r.roll, dev))
st = "OK" if not (wrong or missing) else "FAIL"
m("DECAL-ROTATION-CHECK %s decals=%d default=%d stored=%d matched=%d wrong=%d missing=%d%s%s" % (st, len(src), sum(1 for s in src if not s["stored"]), sum(1 for s in src if s["stored"]), matched, wrong, missing,
  (" fixed=%d" % fixed) if FIX else "", (" first: " + "; ".join(first[:6])) if first else ""))
m("done")
