"""collision_ready.py -- a step that READS collision (nav build, nav cells, runtime nav) waits until every physics body of the level has its geometry.

With the private collision buckets (UT4_DDC_COLLISION=private) the first run of a job has no cached collision records: the editor cooks them asynchronously after the load, and a nav build
that starts before that sees a floor without geometry and builds a graph of a few dozen nodes WITHOUT an error (Garden: 49 nodes in 13 s instead of about 1290).  So:
  - flush the engine's async compilation (the same call ue_compat.collision_scene uses), then count the bodies without geometry, repeat until the count is 0 and unchanged, or the timeout;
  - one status line: "COLLISION-READY bodies=<n> without_geometry=<k> waited=<s>s";
  - still above 0 at the timeout: "NAV-FAIL collision not ready: <k> bodies without geometry" and the caller does not build (TROUBLE, nothing saved).
A body counts as "without geometry" when a blocking StaticMeshComponent's mesh has no body setup, or its body setup has no simple shape at all and does not use the complex mesh as simple
(a complex-as-simple mesh is covered by the flush only).  MAPPORT_COLL_WAIT_S = timeout (default 900), MAPPORT_COLL_WAIT=0 switches it off (tests of the old way)."""
import os, time


def count(unreal, actors):
    """(bodies checked, bodies without geometry, up to 5 names)"""
    n = miss = 0; names = []
    for a in actors:
        try: comps = a.get_components_by_class(unreal.StaticMeshComponent)
        except Exception: continue
        for c in comps:
            try:
                sm = c.get_editor_property("static_mesh")
                if not sm: continue
                ce = c.get_editor_property("body_instance").get_editor_property("collision_enabled")
                if ce not in (unreal.CollisionEnabled.QUERY_AND_PHYSICS, unreal.CollisionEnabled.QUERY_ONLY, unreal.CollisionEnabled.PHYSICS_ONLY): continue
            except Exception:
                continue
            n += 1
            try:
                bs = sm.get_editor_property("body_setup")
                if bs is None: raise ValueError("no body setup")
                if "COMPLEX_COLLISION_AS_SIMPLE" in str(bs.get_editor_property("collision_trace_flag")).upper() or "USE_COMPLEX_AS_SIMPLE" in str(bs.get_editor_property("collision_trace_flag")).upper(): continue
                g = bs.get_editor_property("agg_geom")
                have = sum(len(g.get_editor_property(k) or []) for k in ("convex_elems", "box_elems", "sphere_elems", "sphyl_elems", "tapered_capsule_elems"))
                if have == 0: raise ValueError("no shape")
            except Exception:
                miss += 1
                if len(names) < 5:
                    try: names.append(sm.get_name())
                    except Exception: pass
    return n, miss, names


def gate(unreal, ue, log, sleep=time.sleep, clock=time.time):
    """True = go on.  False = collision never became ready (NAV-FAIL logged)."""
    if os.environ.get("MAPPORT_COLL_WAIT", "1") == "0":
        log("COLLISION-READY off (MAPPORT_COLL_WAIT=0)"); return True
    limit = float(os.environ.get("MAPPORT_COLL_WAIT_S", "900")); t0 = clock(); last = None; stable = 0
    while True:
        try: unreal.AutomationLibrary.finish_loading_before_screenshot()
        except Exception as ex: log("COLLISION-READY flush failed: %r" % (ex,))
        try: n, k, names = count(unreal, ue.actors().get_all_level_actors())
        except Exception as ex:
            log("NAV-FAIL collision readiness not countable: %r" % (ex,)); return False
        stable = stable + 1 if (n, k) == last else 0; last = (n, k)
        if k == 0 and stable >= 1:
            log("COLLISION-READY bodies=%d without_geometry=0 waited=%.0fs" % (n, clock() - t0)); return True
        if clock() - t0 >= limit:
            log("COLLISION-READY bodies=%d without_geometry=%d waited=%.0fs %s" % (n, k, clock() - t0, ",".join(names)))
            log("NAV-FAIL collision not ready: %d bodies without geometry after %.0f s: nothing built, nothing saved" % (k, limit)); return False
        sleep(2)
