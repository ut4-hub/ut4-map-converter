"""nav_probe.py: does the SAVED map carry usable navigation data?  Read-only (the map is never saved).

Loads the map and projects every PlayerStart and Flag Run objective onto the nav mesh.  A map whose Recast tile data was
lost by a later save still has UT's path nodes (bots then stand "Lost, wander randomly..." for the whole match), so the
node count says nothing; a projection needs the tiles.  Status (MAPPORT_STATUS), last line:
  NAV-CHECK OK on_nav=a/b ...      |  NAV-CHECK FAIL on_nav=a/b (navigation tiles missing from the saved map) ...
  (nav_verdict.py: FAIL also when NO player start is on the mesh; a line NAV-WARN "n of m player starts off the navigation mesh" precedes an OK when some are)
FAIL when fewer than MAPPORT_NAVPROBE_MIN (default 0.5) of the probe points have a nav poly within the query extent
(150 x 150 x 250 uu).  `done` is written in both cases.

Diagnostics (no effect on the verdict): MAPPORT_NAVPROBE_POINTS="x,y,z;..." (e.g. the gate's `lost_at=` bot positions)
and MAPPORT_NAVPROBE_PICKUPS=1 (every pickup actor) are projected too, one line each:
  POINT|PICKUP <label> (x,y,z) on_nav=yes dz=<projected z - z> | on_nav=no near=<distance to the mesh within 2000 uu | none> in_bounds=yes|no
plus one BOUNDS line per NavMeshBoundsVolume (centre, half extent), so "off the mesh" can be told from "outside the bounds".
"""
import unreal, os
import sys as _sys, os as _os
_f = globals().get('__file__') or ''
for _p in (_os.environ.get('MAPPORT_SCRIPTS') or _os.environ.get('MAPPORT_WORK', ''), _os.path.dirname(_os.path.abspath(_f)) if _f else '', _os.path.dirname(_os.path.dirname(_os.path.abspath(_f))) if _f else ''):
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
try:      # the collision scene exists only after the asset-compile flush (floor_check does the same): the sweep down from a start needs it
    if hasattr(ue, "world_ready_for_traces"): ue.world_ready_for_traces(world, m)
except Exception as _ex:
    m("collision flush: %r" % (_ex,))
on = 0; err = None; miss = []; st_on = []; ot_on = []; off_all = []
ext = unreal.Vector(150.0, 150.0, 250.0)
for n, lbl, loc in pts:
    try:
        r = unreal.NavigationSystemV1.project_point_to_navigation(world, loc, None, None, ext)
        hit = (bool(r[0]) if isinstance(r, tuple) else (r is not None and r is not False))
    except Exception as ex:
        err = repr(ex); hit = False
    if not hit and "PlayerStart" in n:      # a start above its floor: the pawn falls there, the nav mesh lies under it (nav_verdict.start_on_nav)
        try:
            h = unreal.SystemLibrary.capsule_trace_single_by_profile(world, loc, unreal.Vector(loc.x, loc.y, loc.z - 2000.0), 40.0, 108.0, "Pawn", False, [], unreal.DrawDebugTrace.NONE, True)
            fs = (h.to_tuple()[4].z - 108.0) if h else None      # [4] = the capsule centre where it stops: the floor surface is half a capsule lower
        except Exception as ex:
            fs = None; m("start sweep %r" % (ex,))
        m("START-DROP %s (%.0f,%.0f,%.0f) floor=%s" % (lbl, loc.x, loc.y, loc.z, fs))
        def _pr(z, loc=loc):
            try:
                r = unreal.NavigationSystemV1.project_point_to_navigation(world, unreal.Vector(loc.x, loc.y, z), None, None, ext)
                return (bool(r[0]) if isinstance(r, tuple) else (r is not None and r is not False))
            except Exception:
                return False
        try:
            import nav_verdict as _nv
            hit = _nv.start_on_nav(loc.z, _pr, fs)
        except ImportError:
            pass
    (st_on if "PlayerStart" in n else ot_on).append(bool(hit))
    if hit: on += 1
    else:
        off_all.append("%s|%.0f|%.0f|%.0f" % (lbl, loc.x, loc.y, loc.z))
        if len(miss) < 6: miss.append("%s(%.0f,%.0f,%.0f)" % (lbl, loc.x, loc.y, loc.z))
if err: m("projection error: %s" % err)

def _proj(loc, e):
    try:
        r = unreal.NavigationSystemV1.project_point_to_navigation(world, loc, None, None, e)
    except Exception:
        return None
    if isinstance(r, tuple):
        v = [x for x in r if isinstance(x, unreal.Vector)]; ok = [x for x in r if isinstance(x, bool)]
        return v[0] if v and (not ok or ok[0]) else None
    return r if isinstance(r, unreal.Vector) else None
def _extras():
    extra = []
    for t in os.environ.get("MAPPORT_NAVPROBE_POINTS", "").split(";"):
        v = [float(x) for x in t.split(",") if x.strip()]
        if len(v) == 3: extra.append(("POINT", "p%d" % len(extra), unreal.Vector(*v)))
    bounds = []
    for a in ue.actors().get_all_level_actors():
        n = a.get_class().get_name()
        if "NavMeshBoundsVolume" in n:
            o, be = a.get_actor_bounds(False); bounds.append((o, be))
            m("BOUNDS %s centre=(%.0f,%.0f,%.0f) half=(%.0f,%.0f,%.0f)" % (a.get_actor_label(), o.x, o.y, o.z, be.x, be.y, be.z))
        elif os.environ.get("MAPPORT_NAVPROBE_PICKUPS", "") == "1" and any(k in n for k in ("Pickup", "WeaponBase", "Ammo", "Health", "Armor", "Powerup", "JumpBoots", "WeaponLocker")):
            extra.append(("PICKUP", "%s[%s]" % (a.get_actor_label(), n), a.get_actor_location()))
    far = unreal.Vector(2000.0, 2000.0, 2000.0); xon = 0
    for kind, lbl, loc in extra:
        inb = any(abs(loc.x - o.x) <= be.x and abs(loc.y - o.y) <= be.y and abs(loc.z - o.z) <= be.z for o, be in bounds)
        p = _proj(loc, ext)
        if p is not None:
            xon += 1; m("%s %s (%.0f,%.0f,%.0f) on_nav=yes dz=%.0f in_bounds=%s" % (kind, lbl, loc.x, loc.y, loc.z, p.z - loc.z, "yes" if inb else "no"))
        else:
            q = _proj(loc, far)
            near = ("%.0f at (%.0f,%.0f,%.0f)" % (((q.x - loc.x) ** 2 + (q.y - loc.y) ** 2 + (q.z - loc.z) ** 2) ** 0.5, q.x, q.y, q.z)) if q is not None else "none"
            m("%s %s (%.0f,%.0f,%.0f) on_nav=no near=%s in_bounds=%s" % (kind, lbl, loc.x, loc.y, loc.z, near, "yes" if inb else "no"))
    if extra: m("EXTRA on_nav=%d/%d bounds=%d" % (xon, len(extra), len(bounds)))
try:
    _extras()
except Exception as ex:
    m("diagnostic points: %r" % (ex,))
info = "on_nav=%d/%d navsys=%s navdata=%d%s" % (on, len(pts), ns is not None, len(navdata), (" off: " + " ".join(miss)) if miss else "")
try:
    import nav_verdict
    kind, extra = nav_verdict.verdict(st_on, ot_on, MIN, bool(err))
except ImportError:      # nav_verdict.py not installed next to this script: the old rule
    kind, extra = ("NA" if (err or not pts) else ("OK" if on >= MIN * len(pts) else "FAIL")), ""
if extra and kind == "OK": m("NAV-WARN " + extra)
if off_all: m("NAV-OFF " + ";".join(off_all))        # every start / objective off the mesh, for nav_proxy.py (rebake.sh)
if kind == "NA":
    m("NAV-CHECK NA " + info)
elif kind == "OK":
    m("NAV-CHECK OK " + info)
else:
    m("NAV-CHECK FAIL (navigation tiles missing from the saved map: bots cannot path%s) " % ((": " + extra) if extra else "") + info)
m("done")
