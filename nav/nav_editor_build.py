"""Ticking-editor navmesh build: run in FULL editor main loop (not commandlet).
Rebuilds navigation, waits for async generation to finish, saves the map, quits.
Writes progress to MAPPORT_STATUS."""
import unreal, os, time, json
import sys as _sys, os as _os
_f = globals().get('__file__') or ''
for _p in (_os.environ.get('MAPPORT_SCRIPTS') or _os.environ.get('MAPPORT_WORK', ''), _os.path.dirname(_os.path.abspath(_f)) if _f else '', _os.path.dirname(_os.path.dirname(_os.path.abspath(_f))) if _f else ''):
    if _p and _p not in _sys.path: _sys.path.insert(0, _p)
import ue_compat as ue
PKG = os.environ.get("MAPPORT_OUTPKG", "/Game/RecoveredMaps/FR-Morbias")
SF = os.environ.get("MAPPORT_STATUS", (__import__("os").environ.get("MAPPORT_WORK") or "/path/to/work-mapport") + "/naveditor_status.txt")
open(SF, "w").close()
def m(s):
    with open(SF, "a") as f: f.write(str(s)+"\n"); f.flush()
    unreal.log("NAVED: " + str(s))

state = {"phase": "load", "ticks": 0, "idle": 0, "saved": False}
T0 = time.time()

# When is UT's path graph finished?  AUTRecastNavMesh::Tick polls the number of open tile tasks.  Is it 0 for one moment before the real build has begun
# (slow start, busy host), UT builds its node network then, clears its "user requested" flag, and the real build after it is an incremental one: jump links
# are added for ONE node per editor tick, in two passes over all nodes, while is_navigation_being_built() already says False.  An editor without focus
# ticks only 2-3 times a second, so FR-Basilica-v2 (1800 nodes) needed 20 minutes and was saved after 3, with half of its links (2026-12-25).  Hence:
#   - the caller switches the editor's background throttle and its automatic navigation update off (rebake.sh, EDITOR_ARGS below: Python has neither class);
#   - the save waits for the condition itself: 2 x nodes ticks without tile work, then unchanged link counts; never a fixed time;
#   - a graph that is still growing at the end, or empty, is NOT saved (NAV-FAIL); nav_links_check.py then judges the saved file.
# MAPPORT_NAV_AUTO=1 = the old way (for comparisons).
OLD = os.environ.get("MAPPORT_NAV_AUTO", "0") == "1"
world = ue.load_map(PKG)
m("map loaded %s" % PKG)
# private collision buckets: the first run of a job cooks its collision after the load; the build must not start before every body has its geometry (collision_ready.py)
import collision_ready as _cr
_COLL_OK = _cr.gate(unreal, ue, m)
if not _COLL_OK: unreal.SystemLibrary.quit_editor()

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


# Lift exits from the author's graph, before the build.  UT's own exit search for a lift fails at most exits on a triangle-mesh floor (the converted BSP), so the graph had
# no lift link (FR-HighRoad-UC 0 of 6, FR-LavaGiant 0 of 6, FR-CaveAssault 3 of 15).  A UTLiftExit actor at the author's exit point (<mapsrc>/<Map>/bundle/level/nav.json.gz) skips
# that test.  The actors stay in the level (the saved map is built with them); a second build finds them and places none again.  See lift_exits.py.
def place_lift_exits():
    try:
        import lift_exits as _le
        ex = _le.author_exits(_le.nav_json_path(PKG.rsplit("/", 1)[-1]))
        try: owner = _le.author_exit_lifts(json.load(open(os.environ.get("MAPPORT_JSON", ""))))
        except Exception: owner = {}
        lifts, have, orphans = [], [], {}
        for a in ue.actors().get_all_level_actors():
            if a.get_class().get_name() == "UTLiftExit":
                p = a.get_actor_location(); have.append((p.x, p.y, p.z))
                if a.get_editor_property("my_lift") is None: orphans[a.get_actor_label()] = (a, (p.x, p.y, p.z))
            elif isinstance(a, unreal.UTLift):
                o, _e = a.get_actor_bounds(False); lifts.append((a.get_actor_label(), o.x, o.y, a))
        by = {l[0]: l[3] for l in lifts}
        # an exit of the author's level comes in without its lift (the level text import drops the reference): give it back
        bind, unbound = _le.rebind([(k, v[1]) for k, v in orphans.items()], [l[:3] for l in lifts], owner, ex)
        for label, name in bind: orphans[label][0].set_editor_property("my_lift", by[name])
        tail = " rebound=%d%s" % (len(bind), "".join("; WARN exit %s has no lift" % u for u in unbound))
        if not ex: return "LIFT-EXITS NA no lift spec in the author's graph (file missing or none): UT's own exit search only" + tail
        place, skip = _le.plan(ex, [l[:3] for l in lifts], have)
        n = 0
        for name, (x, y, z) in place:
            e = ue.actors().spawn_actor_from_class(unreal.UTLiftExit, unreal.Vector(x, y, z), unreal.Rotator(0, 0, 0))
            e.set_editor_property("my_lift", by[name]); e.set_actor_label("MAPPORT_LiftExit"); n += 1
        bad = [s for s in skip if "already" not in s[1]]
        return "LIFT-EXITS OK author_exits=%d placed=%d already=%d skipped=%d lifts=%d%s%s" % (len(ex), n, len(skip) - len(bad), len(bad), len(lifts), tail, "".join("; skipped %s: %s" % (tuple(round(v) for v in s[0]), s[1]) for s in bad))
    except Exception as ex_:
        return "LIFT-EXITS NA not placed: %r" % (ex_,)
m(place_lift_exits())


# Guard BEFORE the wait: the level must not carry the arena box when the map source has its own volumes (nav_bounds_guard.py).  FR-Decimatus-Beta005W:
# arena box, 6754 nodes against the author's 451, the step ran into its 3600 s limit.  rebake.sh refreshes the bounds (build_navmesh.py) and starts again once.
try:
    import nav_bounds_guard as _nbg
    _labels = [a.get_actor_label() for a in ue.actors().get_all_level_actors() if a.get_class().get_name() == "NavMeshBoundsVolume"]
    _v = _nbg.bounds_verdict(_labels, _nbg.source_volumes(os.environ.get("MAPPORT_JSON", "")))
except Exception as _ex:
    _v = "NAV-BOUNDS-CHECK NA guard not run: %r" % (_ex,)
m(_v)
if _v.startswith("NAV-BOUNDS-CHECK FAIL"):
    m("NAV-FAIL the nav bounds are the arena box, the graph was not built: map NOT saved")
    unreal.SystemLibrary.quit_editor()
_BLOCKED = _v.startswith("NAV-BOUNDS-CHECK FAIL") or not _COLL_OK

_PADS = {}
if not _BLOCKED and os.environ.get("MAPPORT_PAD_BOX", "1") != "0":
    try:
        import pad_box as _pb
        _PADS, _pl = _pb.widen(ue.actors().get_all_level_actors(), float(os.environ.get("MAPPORT_PAD_BOX_Z", _pb.HALF_Z)))
        for _l in _pl: m(_l)
    except Exception as _ex:
        m("PAD-BOX NA %r" % (_ex,))

_LIFTFLOORS = []
if not _BLOCKED and os.environ.get("MAPPORT_LIFT_STOPS", "1") != "0":
    try:
        import lift_stops
        _LIFTFLOORS = lift_stops.spawn(unreal, ue.actors().get_all_level_actors(), m)
    except Exception as _ex:
        m("LIFT-STOP-FLOOR NA %r" % (_ex,))

_PROXIES = []
if not _BLOCKED and os.environ.get("MAPPORT_NAV_PROXY_POINTS"):
    # nav_proxy.py: thin slabs under the starts that sit on a complex-only mesh the nav build ignores; removed before the save
    try:
        import nav_proxy
        _PROXIES = nav_proxy.spawn(world, os.environ["MAPPORT_NAV_PROXY_POINTS"], m)
    except Exception as _ex:
        m("NAV-PROXY not made: %r" % (_ex,))
if not _BLOCKED:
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
        if state["ticks"] % (30 if OLD else 300) == 0:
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
            if not OLD:
                if "need" not in state:
                    state["need"] = 2 * specs().get("UTPathNode", 0) + 100
                    m("graph: waiting for %d ticks without tile work (2 passes over the nodes) t=%.0fs" % (state["need"], time.time() - T0))
                if state["idle"] < state["need"]: return
            if state["ticks"] % 30: return
            n = specs()
            if not OLD and n != state.get("n"):
                state["n"] = n; state["grow"] = state.get("grow", 0) + 1
                m("  graph " + " ".join("%s=%d" % kv for kv in sorted(n.items())))
                if state["grow"] < 400: return
            if not OLD and (state.get("grow", 0) >= 400 or not n.get("UTPathNode")):
                m("NAV-FAIL " + ("the graph still grows after 400 looks" if n.get("UTPathNode") else "no path node was built") + ": map NOT saved")
                state["saved"] = True; unreal.unregister_slate_post_tick_callback(state["cb"]); unreal.SystemLibrary.quit_editor()
                return
            state["saved"] = True
            try: m("NAV-SPECS before save " + " ".join("%s=%d" % kv for kv in sorted(specs().items())))
            except Exception as ex: m("NAV-SPECS not readable %r" % ex)
            if os.environ.get("MAPPORT_NAV_NOSAVE") == "1":            # diagnosis: count, collect garbage, count again; nothing is saved
                unreal.SystemLibrary.collect_garbage(); state["gc"] = state["ticks"]
                return
            # helpers of the nav build (widened pad boxes, proxy slabs) must be gone before the save; if one is not, the level is NOT saved
            _left = []
            if _PADS:
                try:
                    import pad_box as _pb
                    for _l in _pb.restore(_PADS):
                        m(_l)
                        if "FAIL" in _l: _left.append(_l)
                except Exception as _ex: _left.append("PAD-BOX restore error %r" % (_ex,))
            if _LIFTFLOORS:
                try:
                    import lift_stops
                    _n = lift_stops.remove(unreal, _LIFTFLOORS, m)
                    if _n != len(_LIFTFLOORS): _left.append("LIFT-STOP-FLOOR removed %s of %d" % (_n, len(_LIFTFLOORS)))
                except Exception as _ex: _left.append("LIFT-STOP-FLOOR remove error %r" % (_ex,))
            if _PROXIES:
                try:
                    import nav_proxy
                    _n = nav_proxy.remove(_PROXIES, m)
                    if _n != len(_PROXIES): _left.append("NAV-PROXY removed %s of %d" % (_n, len(_PROXIES)))
                except Exception as _ex: _left.append("NAV-PROXY remove error %r" % (_ex,))
            if _left:
                m("NAV-FAIL helpers of the nav build are still in the level: map NOT saved: " + "; ".join(_left)[:400])
                unreal.unregister_slate_post_tick_callback(state["cb"]); unreal.SystemLibrary.quit_editor()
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

if not _BLOCKED:
    state["cb"] = unreal.register_slate_post_tick_callback(on_tick)
    m("tick callback registered")
