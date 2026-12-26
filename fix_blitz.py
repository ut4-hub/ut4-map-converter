"""Blitz-readiness: apply TeamNum to UTTeamPlayerStarts (matched by position
against the dump) and restore WorldSettings DefaultGameMode (UTFlagRunGame)."""
import unreal, os, json, re
import sys as _sys, os as _os
_f = globals().get('__file__') or ''
for _p in (_os.environ.get('MAPPORT_SCRIPTS') or _os.environ.get('MAPPORT_WORK', ''), _os.path.dirname(_os.path.abspath(_f)) if _f else '', _os.path.dirname(_os.path.dirname(_os.path.abspath(_f))) if _f else ''):
    if _p and _p not in _sys.path: _sys.path.insert(0, _p)
import ue_compat as ue
PKG = os.environ.get("MAPPORT_OUTPKG", "/Game/RecoveredMaps/FR-Morbias")
JSON_IN = os.environ["MAPPORT_JSON"]
SF = os.environ.get("MAPPORT_STATUS", (__import__("os").environ.get("MAPPORT_WORK") or "/path/to/work-mapport") + "/fix_blitz_status.txt")
open(SF, "w").close()
def m(s):
    with open(SF, "a") as f: f.write(str(s)+"\n"); f.flush()
    unreal.log("BLITZ: " + str(s))
exports = json.load(open(JSON_IN, encoding="utf-8"))
def exp(op):
    mm = re.search(r"\.(\d+)$", op or "")
    return exports[int(mm.group(1))] if mm else None
dump_starts = []
for c in exports:
    if c.get("Type") == "UTTeamPlayerStart":
        p = c.get("Properties") or {}
        root = exp((p.get("RootComponent") or {}).get("ObjectPath"))
        rp = (root or {}).get("Properties") or {}
        L = rp.get("RelativeLocation") or {}
        dump_starts.append(((L.get("X", 0), L.get("Y", 0), L.get("Z", 0)), int(p.get("TeamNum", 0))))
m("dump starts=%d (blue=%d)" % (len(dump_starts), sum(1 for _, t in dump_starts if t == 1)))
world = ue.load_map(PKG)
eas = ue.actors()
fixed = 0
for a in eas.get_all_level_actors():
    if a.get_class().get_name() != "UTTeamPlayerStart":
        continue
    loc = a.get_actor_location()
    best = None
    for (x, y, z), t in dump_starts:
        dd = (loc.x - x) ** 2 + (loc.y - y) ** 2 + (loc.z - z) ** 2
        if best is None or dd < best[0]:
            best = (dd, t)
    if best and best[0] < 100 ** 2:
        try:
            a.set_editor_property("team_num", best[1])
            fixed += 1
        except Exception as ex:
            m("team_num failed on %s: %r" % (a.get_actor_label(), ex))
    else:
        m("NO dump match for %s at %s" % (a.get_actor_label(), loc))
m("starts fixed=%d" % fixed)
try:
    ws = ue.editor_world().get_world_settings()
    ws.set_editor_property("default_game_mode", unreal.UTFlagRunGame)
    m("DefaultGameMode=UTFlagRunGame restored")
except Exception as ex:
    m("default_game_mode failed %r" % ex)
m("save_map ok=%s" % ue.save_map(world, PKG))
m("done")
