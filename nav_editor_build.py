"""Ticking-editor navmesh build: run in FULL editor main loop (not commandlet).
Rebuilds navigation, waits for async generation to finish, saves the map, quits.
Writes progress to MAPPORT_STATUS."""
import unreal, os, time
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
T0 = time.time()

# One build only.  With the editor's automatic navigation update on, a second rebuild starts a few seconds after ours; that one is not "user requested",
# so UT adds its jump links one node per tick (thousands of ticks) and the save caught it half done: on a slow start the map had half of its jump links and
# no team door / jump pad / lift link at all (FR-Basilica-v2: 5254 of 10603 jump links; 2026-12-25).  MAPPORT_NAV_AUTO=1 = the old way.
if os.environ.get("MAPPORT_NAV_AUTO", "0") != "1":
    try: unreal.get_default_object(unreal.LevelEditorMiscSettings).set_editor_property("navigation_auto_update", False); m("automatic navigation update off")
    except Exception as ex: m("NAV-AUTO not switchable: %r" % ex)
world = ue.load_map(PKG)
m("map loaded %s" % PKG)
# AUTRecastNavMesh::BuildNodeNetwork creates the team door / jump pad / lift links first and keeps only WEAK pointers to them until the long
# jump pass is over (AllReachSpecs is filled afterwards).  A garbage collection during that pass deletes them all: about half of all paks had
# none (2026-12-25), so bots never took a door, pad or lift there.  No timed collection while the graph is built.  MAPPORT_NAV_GC=1: old way.
if os.environ.get("MAPPORT_NAV_GC", "0") != "1":
    for c in ("gc.TimeBetweenPurgingPendingKillObjects 360000", "gc.LowMemory.TimeBetweenPurgingPendingKillObjects 360000"):
        unreal.SystemLibrary.execute_console_command(world, c)


def specs():
    """Live link objects of this level by class: what the save writes."""
    n = {}
    for o in unreal.ObjectIterator():
        try: c = o.get_class().get_name()
        except Exception: continue
        if not (c.startswith("UTReachSpec") or c == "UTPathNode"): continue
        try: live = unreal.SystemLibrary.is_valid(o.get_outer() if c != "UTPathNode" else o) and unreal.SystemLibrary.is_valid(o)      # a node of an older graph is only marked as garbage
        except Exception: live = False
        if live and "/Game/" in o.get_path_name(): n[c] = n.get(c, 0) + 1
    return n


if os.environ.get("MAPPORT_NAV_GC") == "stress":
    for c in ("gc.TimeBetweenPurgingPendingKillObjects 1", "gc.LowMemory.TimeBetweenPurgingPendingKillObjects 1"): unreal.SystemLibrary.execute_console_command(world, c)
unreal.SystemLibrary.execute_console_command(world, "RebuildNavigation")
m("RebuildNavigation issued t=%.0fs" % (time.time() - T0))

def on_tick(dt):
    state["ticks"] += 1
    if state["ticks"] <= 3:
        # UT builds its path nodes inside the first tick after the Recast build: a late first tick = that pass
        m("tick=%d t=%.0fs" % (state["ticks"], time.time() - T0))
        if os.environ.get("MAPPORT_NAV_NOSAVE") == "1": m("  " + " ".join("%s=%d" % kv for kv in sorted(specs().items())))
    try:
        w = ue.editor_world()
        ns = unreal.NavigationSystemV1.get_navigation_system(w)
        building = ns.is_navigation_being_built(w) if ns else None
        if state["ticks"] % 30 == 0:
            m("tick=%d building=%s idle=%d t=%.0fs" % (state["ticks"], building, state["idle"], time.time() - T0))
        if state["ticks"] < 60:
            return  # let the build spin up
        if building:
            state["idle"] = 0
            return
        if state.get("gc") and state["ticks"] > state["gc"] + 5:
            state["gc"] = 0
            m("NAV-SPECS after a collection " + " ".join("%s=%d" % kv for kv in sorted(specs().items())))
            m("done - quitting")
            unreal.unregister_slate_post_tick_callback(state["cb"])
            unreal.SystemLibrary.quit_editor()
            return
        state["idle"] += 1
        if state["idle"] > 90 and not state["saved"]:
            # the graph must be finished, whatever the machine's speed: the same live counts twice, 30 ticks apart (no fixed time)
            if state["ticks"] % 30: return
            n = specs()
            if n != state.get("n"):
                state["n"] = n; state["grow"] = state.get("grow", 0) + 1
                m("  graph " + " ".join("%s=%d" % kv for kv in sorted(n.items())))
                if state["grow"] < 400: return
                m("NAV-SPECS still growing after 400 looks")
            state["saved"] = True
            try: m("NAV-SPECS before save " + " ".join("%s=%d" % kv for kv in sorted(specs().items())))
            except Exception as ex: m("NAV-SPECS not readable %r" % ex)
            if os.environ.get("MAPPORT_NAV_NOSAVE") == "1":            # diagnosis: count, collect garbage, count again; nothing is saved
                unreal.SystemLibrary.collect_garbage(); state["gc"] = state["ticks"]
                return
            ok = ue.save_map(w, PKG)
            m("save_map ok=%s at tick=%d t=%.0fs" % (ok, state["ticks"], time.time() - T0))
            # report nav actors
            for a in ue.actors().get_all_level_actors():
                if "RecastNavMesh" in a.get_class().get_name():
                    m("navdata actor: %s" % a.get_actor_label())
                    for prop in ("path_nodes", "all_reach_specs"):      # UT's own graph (bots path on it)
                        try:
                            m("  %s=%d" % (prop, len(a.get_editor_property(prop))))
                        except Exception as ex:
                            m("  %s not readable (%s)" % (prop, type(ex).__name__))
            m("done - quitting")
            unreal.unregister_slate_post_tick_callback(state["cb"])
            unreal.SystemLibrary.quit_editor()
    except Exception as ex:
        m("tick err %r" % ex)

state["cb"] = unreal.register_slate_post_tick_callback(on_tick)
m("tick callback registered")
