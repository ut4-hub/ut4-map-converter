"""Nav-link DIAGNOSTIC (report-only) for the UT4 map-reconstruction batch (TICKING editor, nullrhi).

Runtime warns "Navigation relevant Actor couldn't be linked to the navmesh" for
gameplay actors that sit too far off the built tiles (reconstructed pivots vs
UT's link tolerance). This pass, run via run_editor_mainloop.sh:
  1. rebuilds navigation (ticking editor -> real tiles + UT node graph)
  2. projects every pickup/jumppad/weapon/health/powerup base onto the navmesh
     and logs the offset; snaps the actor's Z to the navmesh height (+small lift)
     when the vertical gap exceeds SNAP_MIN (never moves laterally, never touches
     lifts/doors/flags)
  3. rebuilds once more so links bind at the corrected spots, saves, quits.
"""
import unreal, os
import sys as _sys, os as _os
_f = globals().get('__file__') or ''
for _p in (_os.environ.get('MAPPORT_SCRIPTS') or _os.environ.get('MAPPORT_WORK', ''), _os.path.dirname(_os.path.abspath(_f)) if _f else '', _os.path.dirname(_os.path.dirname(_os.path.abspath(_f))) if _f else ''):
    if _p and _p not in _sys.path: _sys.path.insert(0, _p)
import ue_compat as ue
PKG = os.environ.get("MAPPORT_OUTPKG", "/Game/RecoveredMaps/FR-Morbias")
SF = os.environ.get("MAPPORT_STATUS", (__import__("os").environ.get("MAPPORT_WORK") or "/path/to/work-mapport") + "/nav_link_status.txt")
SNAP_MIN = float(os.environ.get("MAPPORT_NAV_SNAP_MIN", "60"))     # uu gap before snapping
SNAP_LIFT = float(os.environ.get("MAPPORT_NAV_SNAP_LIFT", "40"))   # keep pickups above floor
QUERY_EXT = unreal.Vector(200, 200, 500)
CLASSES = ("Pickup", "JumpPad", "WeaponBase", "Health_", "PowerupBase", "Ammo")
open(SF, "w").close()
def m(s):
    with open(SF, "a") as f:
        f.write(str(s) + "\n"); f.flush()
    unreal.log("NAVLINK: " + str(s))

state = {"phase": "build1", "ticks": 0, "idle": 0, "done": False}
world = ue.load_map(PKG)
unreal.SystemLibrary.execute_console_command(world, "RebuildNavigation")
m("build1 issued")

def snap_actors(w):
    eas = ue.actors()
    checked = snapped = far = 0
    for a in eas.get_all_level_actors():
        cn = a.get_class().get_name()
        if not cn.endswith("_C") or not any(k in cn for k in CLASSES):
            continue
        loc = a.get_actor_location()
        try:
            proj = unreal.NavigationSystemV1.project_point_to_navigation(
                w, loc, None, None, QUERY_EXT)
        except Exception as ex:
            m("  project err %s: %r" % (a.get_actor_label(), ex))
            continue
        checked += 1
        pv = proj if isinstance(proj, unreal.Vector) else None
        if pv is None:
            m("  NO-NAV under %s (%s) at %s" % (a.get_actor_label(), cn, loc))
            far += 1
            continue
        dz = loc.z - pv.z
        if abs(dz) > SNAP_MIN:
            m("  OFF-MESH %s dz=%.0f (nav z=%.0f) - reported only, not moved" % (a.get_actor_label(), dz, pv.z))
            snapped += 1
    m("checked=%d snapped=%d no-nav=%d" % (checked, snapped, far))
    return snapped

def on_tick(dt):
    if state["done"]:
        return
    state["ticks"] += 1
    try:
        w = ue.editor_world()
        ns = unreal.NavigationSystemV1.get_navigation_system(w)
        building = ns.is_navigation_being_built(w) if ns else None
        if state["ticks"] < 60:
            return
        if building:
            state["idle"] = 0
            return
        state["idle"] += 1
        if state["idle"] <= 90:
            return
        if state["phase"] == "build1":
            n = snap_actors(w)
            state["phase"] = "build2"
            state["idle"] = 0
            unreal.SystemLibrary.execute_console_command(w, "RebuildNavigation")
            m("build2 issued (after %d snaps)" % n)
        elif state["phase"] == "build2":
            state["done"] = True
            ok = ue.save_map(w, PKG)
            m("save_map ok=%s at tick=%d" % (ok, state["ticks"]))
            m("done - quitting")
            unreal.unregister_slate_post_tick_callback(state["cb"])
            unreal.SystemLibrary.quit_editor()
    except Exception as ex:
        m("tick err %r" % ex)

state["cb"] = unreal.register_slate_post_tick_callback(on_tick)
m("tick callback registered")
