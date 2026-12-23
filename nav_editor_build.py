"""Ticking-editor navmesh build: run in FULL editor main loop (not commandlet).
Rebuilds navigation, waits for async generation to finish, saves the map, quits.
Writes progress to MAPPORT_STATUS."""
import unreal, os
import sys as _sys, os as _os
_f = globals().get('__file__') or ''
for _p in (_os.environ.get('MAPPORT_WORK', ''), _os.path.dirname(_os.path.abspath(_f)) if _f else '', _os.path.dirname(_os.path.dirname(_os.path.abspath(_f))) if _f else ''):
    if _p and _p not in _sys.path: _sys.path.insert(0, _p)
import ue_compat as ue
PKG = os.environ.get("MAPPORT_OUTPKG", "/Game/RecoveredMaps/FR-Morbias")
SF = os.environ.get("MAPPORT_STATUS", "/mnt/vms/work-mapport/naveditor_status.txt")
open(SF, "w").close()
def m(s):
    with open(SF, "a") as f: f.write(str(s)+"\n"); f.flush()
    unreal.log("NAVED: " + str(s))

state = {"phase": "load", "ticks": 0, "idle": 0, "saved": False}

world = ue.load_map(PKG)
m("map loaded %s" % PKG)
unreal.SystemLibrary.execute_console_command(world, "RebuildNavigation")
m("RebuildNavigation issued")

def on_tick(dt):
    state["ticks"] += 1
    try:
        w = ue.editor_world()
        ns = unreal.NavigationSystemV1.get_navigation_system(w)
        building = ns.is_navigation_being_built(w) if ns else None
        if state["ticks"] % 30 == 0:
            m("tick=%d building=%s idle=%d" % (state["ticks"], building, state["idle"]))
        if state["ticks"] < 60:
            return  # let the build spin up
        if building:
            state["idle"] = 0
            return
        state["idle"] += 1
        if state["idle"] > 90 and not state["saved"]:
            state["saved"] = True
            ok = ue.save_map(w, PKG)
            m("save_map ok=%s at tick=%d" % (ok, state["ticks"]))
            # report nav actors
            for a in ue.actors().get_all_level_actors():
                if "RecastNavMesh" in a.get_class().get_name():
                    m("navdata actor: %s" % a.get_actor_label())
            m("done - quitting")
            unreal.unregister_slate_post_tick_callback(state["cb"])
            unreal.SystemLibrary.quit_editor()
    except Exception as ex:
        m("tick err %r" % ex)

state["cb"] = unreal.register_slate_post_tick_callback(on_tick)
m("tick callback registered")
