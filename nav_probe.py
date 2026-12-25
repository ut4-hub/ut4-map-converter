"""nav_probe.py: does the SAVED map carry usable navigation data?  Read-only (the map is never saved).

Loads the map and projects every PlayerStart and Flag Run objective onto the nav mesh.  A map whose Recast tile data was
lost by a later save still has UT's path nodes (bots then stand "Lost, wander randomly..." for the whole match), so the
node count says nothing; a projection needs the tiles.  Status (MAPPORT_STATUS), last line:
  NAV-CHECK OK on_nav=a/b ...      |  NAV-CHECK FAIL on_nav=a/b (navigation tiles missing from the saved map) ...
FAIL when fewer than MAPPORT_NAVPROBE_MIN (default 0.5) of the probe points have a nav poly within the query extent
(150 x 150 x 250 uu).  `done` is written in both cases.
"""
import unreal, os
import sys as _sys, os as _os
_f = globals().get('__file__') or ''
for _p in (_os.environ.get('MAPPORT_WORK', ''), _os.path.dirname(_os.path.abspath(_f)) if _f else '', _os.path.dirname(_os.path.dirname(_os.path.abspath(_f))) if _f else ''):
    if _p and _p not in _sys.path: _sys.path.insert(0, _p)
import ue_compat as ue
PKG = os.environ.get("MAPPORT_OUTPKG", "")
SF = os.environ.get("MAPPORT_STATUS", "/tmp/nav_probe_status.txt")
MIN = float(os.environ.get("MAPPORT_NAVPROBE_MIN", "0.5"))
open(SF, "w").close()
def m(s):
    with open(SF, "a") as f: f.write(str(s) + "\n"); f.flush()
    unreal.log("NAVPROBE: " + str(s))

world = ue.load_map(PKG)
pts, navdata = [], []
for a in ue.actors().get_all_level_actors():
    n = a.get_class().get_name()
    if "RecastNavMesh" in n:
        navdata.append(n)
    if "PlayerStart" in n or "BlitzFlagSpawner" in n or "BlitzDeliveryPoint" in n or "FlagBase" in n:
        pts.append((n, a.get_actor_label(), a.get_actor_location()))
m("navdata actors=%s probe points=%d" % (navdata, len(pts)))
ns = None
try:
    ns = unreal.NavigationSystemV1.get_navigation_system(world)
except Exception as ex:
    m("get_navigation_system %r" % (ex,))
on = 0; err = None; miss = []
ext = unreal.Vector(150.0, 150.0, 250.0)
for n, lbl, loc in pts:
    try:
        r = unreal.NavigationSystemV1.project_point_to_navigation(world, loc, None, None, ext)
        hit = (bool(r[0]) if isinstance(r, tuple) else (r is not None and r is not False))
    except Exception as ex:
        err = repr(ex); hit = False
    if hit: on += 1
    elif len(miss) < 6: miss.append("%s(%.0f,%.0f,%.0f)" % (lbl, loc.x, loc.y, loc.z))
if err: m("projection error: %s" % err)
info = "on_nav=%d/%d navsys=%s navdata=%d%s" % (on, len(pts), ns is not None, len(navdata), (" off: " + " ".join(miss)) if miss else "")
if err or not pts:
    m("NAV-CHECK NA " + info)
elif on >= MIN * len(pts):
    m("NAV-CHECK OK " + info)
else:
    m("NAV-CHECK FAIL (navigation tiles missing from the saved map: bots cannot path) " + info)
m("done")
