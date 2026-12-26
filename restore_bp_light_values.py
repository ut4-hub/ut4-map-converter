"""restore_bp_light_values.py -- the author's per-instance light values of stock-Blueprint actors (BP_WallTorch ...), check and repair.

The gameplay leg spawns a stock Blueprint with its actor-level properties only, so a torch the designer set to Intensity 9000 /
AttenuationRadius 3000 kept the class default 5500 / 375 (FR-Serenity_UT4: all 22 torches, none reached the room).  This leg
compares every light component of every source Blueprint actor with the live one (bp_light_values.py), writes the source values
where they differ, saves only then, reloads and compares again.  It touches nothing the source does not set.  A light that
repair_bp_lights.py placed as a stand-alone BPLIGHT_<actor>_<component> actor (map-local Blueprints) is skipped here: it is
already that lamp.
env: MAPPORT_OUTPKG, MAPPORT_JSON, MAPPORT_STATUS, MAPPORT_BP_LIGHT_MODE = auto (default) | check
Prints:  BP-LIGHT-VALUES-CHECK OK|FAIL actors=N lights=N differ=N [first: ...]   (before and after lines in auto mode)
"""
import unreal, os, json
import sys as _sys
_f = globals().get('__file__') or ''
for _p in (os.environ.get('MAPPORT_SCRIPTS') or os.environ.get('MAPPORT_WORK', ''), os.path.dirname(os.path.abspath(_f)) if _f else ''):
    if _p and _p not in _sys.path: _sys.path.insert(0, _p)
import ue_compat as ue
import bp_light_values as blv

PKG = os.environ["MAPPORT_OUTPKG"]; SF = os.environ["MAPPORT_STATUS"]; MODE = os.environ.get("MAPPORT_BP_LIGHT_MODE", "auto").lower()
def m(s):
    with open(SF, "a") as f: f.write(str(s) + "\n")

def live_map(eas):
    d = {}
    for a in eas.get_all_level_actors():
        d[a.get_actor_label()] = a; d.setdefault(a.get_name(), a)
    return d

def run(exports, eas, tag, repair):
    idx = blv.index(exports); live = live_map(eas)
    actors = lights = bad_n = fixed = 0; first = []; missing = []; changed_actors = []
    for name, ces in sorted(idx.items()):
        a = live.get("RESTORED_" + name) or live.get(name)
        if a is None:
            missing.append(name); continue
        ces2 = [c for c in ces if blv.component(a, c.get("Name")) is not None or ("BPLIGHT_%s_%s" % (name, c.get("Name"))) not in live]
        if not ces2: continue
        actors += 1; lights += len(ces2)
        bad = blv.diffs(a, ces2, eas)
        if bad:
            bad_n += len(bad); first += ["%s.%s %s want=%s got=%s" % ((name,) + b) for b in bad[:2]]
            if repair:
                n = blv.apply(a, ces2, m, eas); fixed += sum(n.values()); changed_actors.append(name)
    st = "OK" if not bad_n and not missing else "FAIL"
    m("BP-LIGHT-VALUES-CHECK %s %s actors=%d lights=%d differ=%d fixed=%d not_in_level=%d%s" % (st, tag, actors, lights, bad_n, fixed, len(missing), (" first: " + " | ".join(first[:4])) if first else (" missing: " + ",".join(missing[:5]) if missing else "")))
    return bad_n, changed_actors

open(SF, "w").close()
exports = json.load(open(os.environ["MAPPORT_JSON"], encoding="utf-8"))
world = ue.load_map(PKG); eas = ue.actors()
bad, chg = run(exports, eas, "before", MODE != "check")
if MODE != "check" and chg:
    ok = ue.save_map(world, PKG); m("save_map ok=%s" % ok)
    world = ue.load_map(PKG); eas = ue.actors()
    run(exports, eas, "after_reload", False)
m("done")
