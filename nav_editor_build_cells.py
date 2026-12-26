"""Ticking-editor navmesh build with tunable tile resolution (finer cells =
tiles on small platforms/pedestals so pickups link). Rebuild, wait, save, quit.
env: MAPPORT_NAV_CELL_SIZE (default 10; UE default 19 misses narrow ledges),
     MAPPORT_NAV_CELL_HEIGHT (default 8), MAPPORT_NAV_AGENT_RADIUS (default keep)"""
import unreal, os
import sys as _sys, os as _os
_f = globals().get('__file__') or ''
for _p in (_os.environ.get('MAPPORT_SCRIPTS') or _os.environ.get('MAPPORT_WORK', ''), _os.path.dirname(_os.path.abspath(_f)) if _f else '', _os.path.dirname(_os.path.dirname(_os.path.abspath(_f))) if _f else ''):
    if _p and _p not in _sys.path: _sys.path.insert(0, _p)
import ue_compat as ue
PKG = os.environ.get("MAPPORT_OUTPKG", "/Game/RecoveredMaps/FR-Morbias")
SF = os.environ.get("MAPPORT_STATUS", (__import__("os").environ.get("MAPPORT_WORK") or "/path/to/work-mapport") + "/naved_cells_status.txt")
open(SF, "w").close()
def m(s):
    with open(SF, "a") as f: f.write(str(s)+"\n"); f.flush()
    unreal.log("NAVED: " + str(s))
state = {"ticks": 0, "idle": 0, "saved": False}
world = ue.load_map(PKG)
import collision_ready as _cr
if not _cr.gate(unreal, ue, m):
    unreal.SystemLibrary.quit_editor(); raise SystemExit("NAV-FAIL collision not ready")
eas = ue.actors()
for a in eas.get_all_level_actors():
    if "RecastNavMesh" in a.get_class().get_name():
        for prop, env, dflt in (("cell_size", "MAPPORT_NAV_CELL_SIZE", "10"),
                                ("cell_height", "MAPPORT_NAV_CELL_HEIGHT", "8")):
            try:
                a.set_editor_property(prop, float(os.environ.get(env, dflt)))
                m("set %s=%s on %s" % (prop, os.environ.get(env, dflt), a.get_actor_label()))
            except Exception as ex:
                m("set %s failed: %r" % (prop, ex))
        r = os.environ.get("MAPPORT_NAV_AGENT_RADIUS")
        if r:
            try:
                a.set_editor_property("agent_radius", float(r)); m("agent_radius=%s" % r)
            except Exception as ex:
                m("agent_radius failed %r" % ex)
if os.environ.get("MAPPORT_NAV_RESET_ACTOR") == "1":
    for a in list(eas.get_all_level_actors()):
        if "RecastNavMesh" in a.get_class().get_name():
            m("destroying %s so it re-instantiates with config cell sizes" % a.get_actor_label())
            eas.destroy_actor(a)
unreal.SystemLibrary.execute_console_command(world, "RebuildNavigation")
m("rebuild issued")
def on_tick(dt):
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
        if state["idle"] > 120 and not state["saved"]:
            state["saved"] = True
            ok = ue.save_map(w, PKG)
            m("save_map ok=%s at tick=%d" % (ok, state["ticks"]))
            m("done - quitting")
            unreal.unregister_slate_post_tick_callback(state["cb"])
            unreal.SystemLibrary.quit_editor()
    except Exception as ex:
        m("tick err %r" % ex)
state["cb"] = unreal.register_slate_post_tick_callback(on_tick)
m("tick callback registered")
