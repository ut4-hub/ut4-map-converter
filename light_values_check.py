"""light_values_check.py -- every author PointLight / SpotLight against the finished level (check only, never saves).

For each light actor of the source dump: find the live light by label or name, else by position (a build that renamed its lights, FR-Hill:
PointLight..PointLight39), and compare Intensity, AttenuationRadius, LightColor and Mobility with the source (4.15 class defaults for what the
source does not store: Intensity 5000, radius 1000).  A light the source does not make Movable but that is Movable in the level is
"dynamic": it is not baked.  Lights owned by Blueprint actors are bp_light_values.py's.
env: MAPPORT_OUTPKG, MAPPORT_JSON (the dump), MAPPORT_STATUS
Prints:  LIGHT-VALUES-CHECK OK|FAIL lights=N matched=N differ=N dynamic=N missing=N power_src=.. power_built=.. first: ...
         (power = sum of Intensity x Radius^2, source against level)
"""
import unreal, os, json, math
import sys as _sys
_f = globals().get('__file__') or ''
for _p in (os.environ.get('MAPPORT_SCRIPTS') or os.environ.get('MAPPORT_WORK', ''), os.path.dirname(os.path.abspath(_f)) if _f else ''):
    if _p and _p not in _sys.path: _sys.path.insert(0, _p)
import ue_compat as ue

PKG = os.environ["MAPPORT_OUTPKG"]; SF = os.environ["MAPPORT_STATUS"]; DEF_I, DEF_R = 5000.0, 1000.0
def m(s):
    with open(SF, "a") as f: f.write(str(s) + "\n")
open(SF, "w").close()
ex = json.load(open(os.environ["MAPPORT_JSON"], encoding="utf-8"))
src = []
by_outer = {}
for e in ex:
    if str(e.get("Type", "")) in ("PointLightComponent", "SpotLightComponent"): by_outer.setdefault(e.get("Outer"), []).append(e)
for e in ex:
    if e.get("Type") in ("PointLight", "SpotLight") and e.get("Outer") == "PersistentLevel":
        cs = by_outer.get(e["Name"]) or []
        if not cs: continue
        p = cs[0].get("Properties") or {}; l = p.get("RelativeLocation") or {}
        src.append(dict(name=e["Name"], I=float(p.get("Intensity", DEF_I)), R=float(p.get("AttenuationRadius", DEF_R)), col=p.get("LightColor"),
                        mob=str(p.get("Mobility", "")).split("::")[-1], loc=(l.get("X", 0.0), l.get("Y", 0.0), l.get("Z", 0.0))))
world = ue.load_map(PKG); eas = ue.actors()
live = []; byname = {}
for a in eas.get_all_level_actors():
    if isinstance(a, (unreal.PointLight, unreal.SpotLight)) and not a.get_actor_label().startswith(("BPLIGHT_", "BPVAL_")):
        c = a.get_component_by_class(unreal.LightComponent)
        if c is not None:
            live.append((a, c)); byname[a.get_actor_label()] = (a, c); byname.setdefault(a.get_name(), (a, c))
def near(loc):
    best = None; bd = 1e18
    for a, c in live:
        w = c.get_world_location(); d = math.dist((w.x, w.y, w.z), loc)
        if d < bd: best, bd = (a, c), d
    return best if bd <= 5.0 else None
matched = differ = dynamic = missing = 0; ps = pb = 0.0; first = []
for s in src:
    ac = byname.get(s["name"]) or near(s["loc"])
    ps += s["I"] * s["R"] ** 2
    if ac is None:
        missing += 1; first.append("%s missing" % s["name"]); continue
    matched += 1; c = ac[1]; bad = []
    I = c.get_editor_property("intensity"); R = c.get_editor_property("attenuation_radius"); mob = str(c.get_editor_property("mobility")).split(".")[-1].split(":")[0].strip()
    pb += I * R ** 2
    if abs(I - s["I"]) > 1e-3 * max(1.0, s["I"]): bad.append("I %g->%g" % (s["I"], I))
    if abs(R - s["R"]) > 1.0: bad.append("R %g->%g" % (s["R"], R))
    col = s["col"]
    if col:
        lc = c.get_editor_property("light_color")
        if (lc.r, lc.g, lc.b) != (int(col["R"]), int(col["G"]), int(col["B"])): bad.append("colour")
    if mob == "MOVABLE" and s["mob"] != "Movable": dynamic += 1; bad.append("dynamic (unbaked)")
    if bad: differ += 1; first.append("%s %s" % (s["name"], ",".join(bad)))
st = "OK" if not (differ or missing) else "FAIL"
m("LIGHT-VALUES-CHECK %s level_sha=%s lights=%d matched=%d differ=%d dynamic=%d missing=%d power_src=%.3g power_built=%.3g%s" % (st, os.environ.get("MAPPORT_LEVEL_SHA", "n/a"), len(src), matched, differ, dynamic, missing, ps, pb, (" first: " + " | ".join(first[:5])) if first else ""))
m("done")
