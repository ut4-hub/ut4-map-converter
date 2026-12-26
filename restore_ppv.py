"""restore_ppv.py - every PostProcessVolume of the source map is in the level, and the level says so (PPV-CHECK).

Editor leg.  Reads the level's PostProcessVolumes back (count, bounds, priority, blend radius/weight, enabled, every overridden
setting that has a 5.9 name) and compares them with the dump (ppv_fidelity.py).  When the level differs from the source, the legs
before this one lost something (the T3D import of a volume without body, the old lights_fix step that kept one unbound volume):
every source volume is then spawned again with its brush box, priority, blend and settings, and the level is checked a second time.
The converter's own base volume "PPV_Restored" (restore_sky's exposure pin for unbaked stand-in lighting) is kept but pushed to the lowest
priority, so an authored exposure always wins over it; restore_sky.py no longer touches an authored volume.

env: MAPPORT_OUTPKG, MAPPORT_JSON (the dump), MAPPORT_STATUS
     MAPPORT_PPV_MODE = auto (default: check, repair when FAIL, check again) | check (read-only) | force (always respawn)
Status lines: `PPV-CHECK OK|FAIL volumes=.. built=.. settings=.. problems=.. no_5.9_counterpart=.. unresolved_defaults=..`
              `PPV-SETTINGS-NO-COUNTERPART <names>`  (4.15 settings that 5.9 does not have: printed, never silently dropped)
"""
import unreal, os, json, math
import sys as _sys
_f = globals().get('__file__') or ''
for _p in (os.path.dirname(os.path.abspath(_f)) if _f else '', os.environ.get('MAPPORT_SCRIPTS') or os.environ.get('MAPPORT_WORK', ''),
           os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(_f)))) if _f else ''):
    if _p and _p not in _sys.path: _sys.path.append(_p)
import ue_compat as ue
import loss_ok
import ppv_fidelity as pf

PKG = os.environ["MAPPORT_OUTPKG"]
SF = os.environ["MAPPORT_STATUS"]
MODE = os.environ.get("MAPPORT_PPV_MODE", "auto").lower()
open(SF, "w").close()
def m(s):
    with open(SF, "a") as f: f.write(str(s) + "\n")
    unreal.log("PPV: " + str(s))

BASE = "PPV_Restored"
exports = json.load(open(os.environ["MAPPORT_JSON"], encoding="utf-8"))
if os.environ.get("MAPPORT_PPV_SRC") == "mapsrc":         # the sweep over delivered levels: the source is mapsrc/map.json, bounds are not compared
    src = pf.from_mapsrc(exports.get("actors", []) + exports.get("level_objects", []))
else:
    src = pf.source_volumes(exports)
m("source volumes=%d (unbound %d)" % (len(src), sum(1 for s in src if s["unbound"])))
none_all = sorted({n for s in src for n in s["over"] if pf.target_name(n) is None})
if none_all:
    m("PPV-SETTINGS-NO-COUNTERPART " + ",".join(none_all))

world = ue.load_map(PKG)
eas = ue.actors()

def ppvs():
    return [a for a in eas.get_all_level_actors() if isinstance(a, unreal.PostProcessVolume)]

CAMEL = {}                       # 5.9 python name -> 5.9 C++ spelling, for the settings the source overrides
for s in src:
    for n in s["over"]:
        t = pf.target_name(n)
        if t: CAMEL[pf.snake(t)] = t

def _read(st, py):
    try: v = st.get_editor_property(py)
    except Exception: return None
    if isinstance(v, unreal.LinearColor): return (v.r, v.g, v.b, v.a)
    if isinstance(v, unreal.Vector4): return (v.x, v.y, v.z, v.w)
    if isinstance(v, (bool, int, float)): return v
    if v is None: return ("ref", "", None)
    if hasattr(v, "get_path_name"): return ("ref", v.get_path_name().split(".")[0], v.get_name())
    nm = getattr(v, "name", None)                      # an enum value: unreal.AutoExposureMethod.AEM_HISTOGRAM
    return nm if isinstance(nm, str) else str(v).split(".")[-1].split(":")[-1]

def built_volumes():
    out = []
    for a in ppvs():
        if a.get_actor_label() == BASE: continue
        st = a.get_editor_property("settings")
        over = {}
        for py, cam in CAMEL.items():
            try:
                if st.get_editor_property("override_" + py): over[cam] = _read(st, py)
            except Exception: pass
        try:
            o, e = a.get_actor_bounds(False)
            box = {"center": (o.x, o.y, o.z), "half": (e.x, e.y, e.z), "rot": (0.0, 0.0, 0.0), "aabb": True}
        except Exception:
            box = None
        g = lambda n, d: a.get_editor_property(n)
        out.append({"name": a.get_actor_label(), "unbound": bool(g("unbound", False)), "priority": float(g("priority", 0.0)),
                    "blend_radius": float(g("blend_radius", 100.0)), "blend_weight": float(g("blend_weight", 1.0)),
                    "enabled": bool(g("enabled", True)), "box": box, "over": over})
    return out

def expo(over):
    """exposure scale of a volume's settings in 4.15 terms: 2^bias / average(min, max); what is not overridden is the base (min = max = 1, bias 1)"""
    mn = over.get("AutoExposureMinBrightness", 1.0); mx = over.get("AutoExposureMaxBrightness", 1.0); bi = over.get("AutoExposureBias", 1.0)
    try: return (2.0 ** float(bi)) / max(1e-6, (float(mn) + float(mx)) / 2.0)
    except Exception: return None

def expo_lines(b):
    out = []
    bn = {x["name"]: x for x in b}
    for i, s in enumerate(src):
        if not any(k.startswith("AutoExposure") and k != "AutoExposureMethod" for k in s["over"]): continue
        x = bn.get(s["name"]) or (b[i] if i < len(b) else None)
        a = expo(s["over"]); o = expo(x["over"]) if x else None
        if a and o: out.append("PPV-EXPOSURE %s author=%.2f built=%.2f ours_over_author=%.2f" % (s["name"], a, o, o / a))
        elif a: out.append("PPV-EXPOSURE %s author=%.2f built=none" % (s["name"], a))
    return out

def check(tag):
    b = built_volumes()
    st, line, det = pf.compare(src, b)
    m("%s %s" % (tag, line))
    for e in expo_lines(b): m("%s %s" % (tag, e))
    for d in det[:20]: m("  " + d)
    return st, line

def _value(cur, v):
    """a plain value -> the 5.9 type of the property it goes to (`cur` is the property's current value)"""
    if isinstance(v, tuple) and v and v[0] == "ref":
        path = v[1]
        if path.startswith("UnrealTournament/Content/"): path = "/Game/" + path[len("UnrealTournament/Content/"):]
        a = unreal.load_asset(path) if path else None
        if a is None: m("  asset not in the project: %s" % v[1])
        return a
    if isinstance(cur, unreal.LinearColor): return unreal.LinearColor(r=v[0], g=v[1], b=v[2], a=v[3] if len(v) > 3 else 1.0)
    if isinstance(cur, unreal.Vector4): return unreal.Vector4(x=v[0], y=v[1], z=v[2], w=v[3])
    if isinstance(v, str):
        for cand in (v.upper(), v):
            if hasattr(type(cur), cand): return getattr(type(cur), cand)
        raise ValueError("enum %s" % v)
    if isinstance(cur, bool): return bool(v)
    if isinstance(cur, int) and not isinstance(cur, bool): return int(v)
    return v

def spawn(s):
    cls = unreal.PostProcessVolume
    if s["unbound"] or not s["box"]:
        a = eas.spawn_actor_from_class(cls, unreal.Vector(0, 0, 0))
    else:
        bx = s["box"]; c = unreal.Vector(*bx["center"])
        a = eas.spawn_actor_from_class(cls, c)
        a.set_actor_scale3d(unreal.Vector(1, 1, 1)); a.set_actor_rotation(unreal.Rotator(0, 0, 0), False)
        e0 = a.get_actor_bounds(False)[1]
        sc = [(2.0 * bx["half"][i]) / (2.0 * e0_i) if e0_i > 1.0 else 1.0 for i, e0_i in enumerate((e0.x, e0.y, e0.z))]
        a.set_actor_scale3d(unreal.Vector(*sc))
        p, y, r = bx["rot"]; a.set_actor_rotation(unreal.Rotator(roll=r, pitch=p, yaw=y), False)
        a.set_actor_location(c, False, False)
    a.set_actor_label(s["name"])
    for n, v in (("unbound", s["unbound"]), ("priority", s["priority"]), ("blend_radius", s["blend_radius"]), ("blend_weight", s["blend_weight"]), ("enabled", s["enabled"])):
        try: a.set_editor_property(n, v)
        except Exception as ex: m("  WARN %s.%s: %r" % (s["name"], n, ex))
    st = a.get_editor_property("settings")
    assign, none, unres = pf.plan(s)
    failed = []
    for py, ov, v in assign:
        try:
            st.set_editor_property(py, _value(st.get_editor_property(py), v))
            st.set_editor_property(ov, True)
        except Exception as ex:
            failed.append(py)
    a.set_editor_property("settings", st)
    m("spawned %s %s prio=%s settings=%d no_counterpart=%s failed=%s unresolved=%s" % (
        s["name"], "unbound" if s["unbound"] else "box", s["priority"], len(assign) - len(failed), ",".join(none) or "-", ",".join(failed) or "-", ",".join(unres) or "-"))
    return a

def repair():
    for a in list(ppvs()):
        if a.get_actor_label() != BASE:
            loss_ok.removed(a, 'restore_ppv', 'PostProcessVolume respawned from the source')
            eas.destroy_actor(a)
    for s in src: spawn(s)
    try: unreal.SystemLibrary.execute_console_command(world, "REBUILDVOLUMES")
    except Exception as ex: m("REBUILDVOLUMES failed: %r" % ex)

status = "-"
if not src:
    m("PPV-CHECK OK volumes=0 built=%d settings=0 problems=0 no_5.9_counterpart=none unresolved_defaults=none (the source has no PostProcessVolume)" % len(built_volumes()))
else:
    status, _ = check("before")
    if MODE == "force" or (MODE == "auto" and status == "FAIL"):
        m("the level differs from the source: respawning every source PostProcessVolume")
        repair()
        # base volume: lowest priority, so the converter's exposure pin never beats an authored one
        for a in ppvs():
            if a.get_actor_label() == BASE:
                try: a.set_editor_property("priority", -1000.0)
                except Exception: pass
        ok = ue.save_map(world, PKG)
        m("save_map ok=%s" % ok)
        world = ue.load_map(PKG); eas = ue.actors()
        status, _ = check("after")
    elif MODE == "check":
        pass
# the final line the guard reads: the last PPV-CHECK of the file
m("done")
