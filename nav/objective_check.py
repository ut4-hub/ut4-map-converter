"""objective_check.py: the saved map's objectives for game types other than Flag Run.  Read-only (the map is never saved).

Flag Run maps are judged by the objective leg itself (fix_blitz_bases.py with MAPPORT_OBJECTIVES_CHECK=1); rebake.sh picks
by game type (blitz_objectives.game_type: MAPPORT_GAMETYPE when set, else the map-name prefix).  Status (MAPPORT_STATUS):
  CTF    OBJECTIVE-CHECK OK red=1 blue=1 on_nav=2/2
         OBJECTIVE-CHECK FAIL red=2 blue=1 on_nav=3/3 (want red=1 blue=1)  |  ... (a flag base is off the nav mesh ...)
         exactly one UTRedFlagBase and one UTBlueFlagBase BY CLASS (or as many as the source dump has), each with a nav poly
         within nav_probe.py's query extent (150 x 150 x 250 uu)
  other  OBJECTIVE-CHECK N/A (not Flag Run)
  FR     OBJECTIVE-CHECK N/A (Flag Run: judged by fix_blitz_bases.py MAPPORT_OBJECTIVES_CHECK=1)
`done` is written in every case.
"""
import unreal, os, json
import sys as _sys, os as _os
_f = globals().get('__file__') or ''
for _p in (_os.environ.get('MAPPORT_SCRIPTS') or _os.environ.get('MAPPORT_WORK', ''), _os.path.dirname(_os.path.abspath(_f)) if _f else '', _os.path.dirname(_os.path.dirname(_os.path.abspath(_f))) if _f else ''):
    if _p and _p not in _sys.path: _sys.path.insert(0, _p)
import ue_compat as ue
import blitz_objectives as bo
PKG = os.environ.get("MAPPORT_OUTPKG", "")
SF = os.environ.get("MAPPORT_STATUS", "/tmp/objective_check_status.txt")
open(SF, "w").close()
def m(s):
    with open(SF, "a") as f: f.write(str(s) + "\n"); f.flush()
    unreal.log("OBJCHECK: " + str(s))

typ = bo.game_type(PKG.rsplit("/", 1)[-1], os.environ.get("MAPPORT_GAMETYPE") or None)
if typ == "FR":
    m("OBJECTIVE-CHECK N/A (Flag Run: judged by fix_blitz_bases.py MAPPORT_OBJECTIVES_CHECK=1)")
elif typ != "CTF":
    m("OBJECTIVE-CHECK N/A (not Flag Run)")
else:
    try:
        src = bo.flag_bases(json.load(open(os.environ.get("MAPPORT_JSON", ""), encoding="utf-8")))
        n_src = {k: len(v) for k, v in src.items()}
        for k in ("red", "blue"):
            for t in src[k]: m("source %s base %s (%s) at (%.1f,%.1f,%.1f)" % (k, t["name"], t["class"], t["loc"][0], t["loc"][1], t["loc"][2]))
    except Exception as ex:
        n_src = None; m("dump not readable (%r): judged against one red + one blue" % (ex,))
    world = ue.load_map(PKG)
    ext = unreal.Vector(150.0, 150.0, 250.0); n = {"red": 0, "blue": 0}; on = 0
    for a in ue.actors().get_all_level_actors():
        cn = a.get_class().get_name(); team = None
        if cn.startswith("BP_CTFFlagBase"):
            try: team = a.get_editor_property("team_num")
            except Exception as ex: m("TeamNum of %s not readable: %r" % (a.get_actor_label(), ex)); continue
        k = bo.base_kind_of_class(cn, team)
        if k is None: continue
        n[k] += 1; loc = a.get_actor_location()
        try:
            r = unreal.NavigationSystemV1.project_point_to_navigation(world, loc, None, None, ext)
            hit = (bool(r[0]) if isinstance(r, tuple) else (r is not None and r is not False))
        except Exception as ex:
            hit = False; m("projection error: %r" % (ex,))
        on += 1 if hit else 0
        m("%s base %s [%s] at (%.1f,%.1f,%.1f) on_nav=%s" % (k, a.get_actor_label(), a.get_class().get_name(), loc.x, loc.y, loc.z, "yes" if hit else "no"))
    ok, why = bo.ctf_verdict(n_src, n, on)
    m(("OBJECTIVE-CHECK OK " if ok else "OBJECTIVE-CHECK FAIL ") + why)
m("done")
