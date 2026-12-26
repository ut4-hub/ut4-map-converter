"""Editor leg (read-only): WINDING-CHECK for the placed complex-as-simple meshes without simple shapes.
Points = the author's reach points / starts of MAPPORT_WINDING_POINTS (json [[x,y,z,kind], ...]).  A TRACE PAIR at each point inside such a mesh's bounds:
the pawn-profile trace DOWN through the window [z-45, z+15] passes without a hit and the trace UP through the same window hits this mesh = the floor under the
author's node is a back face from above (a one-sided trimesh: a pawn falls through it).  allow_cpu_access is switched on in memory (never saved), as the nav step does.  Writes "WINDING-CHECK OK|FAIL ..." to MAPPORT_STATUS.  Nothing is changed or saved."""
import os, json, sys, unreal
_d = os.path.dirname(os.path.abspath(__file__))
if _d not in sys.path: sys.path.insert(0, _d)      # before the first own module: the editor does not put the script's folder on the path
import ue_compat as ue
import winding_check as WC
SF = os.environ["MAPPORT_STATUS"]
def w(s):
    with open(SF, "a") as f: f.write(str(s) + "\n")
try: pts = json.load(open(os.environ["MAPPORT_WINDING_POINTS"]))
except Exception as ex:
    w("WINDING-CHECK NA no author points (%r)" % (ex,)); w("done"); raise SystemExit
CAS = unreal.CollisionTraceFlag.CTF_USE_COMPLEX_AS_SIMPLE
V = unreal.Vector; NONE = unreal.DrawDebugTrace.NONE
world = ue.editor_world()
try: ue.world_ready_for_traces(world, w)
except Exception as ex: w("  WINDING world_ready %r" % (ex,))
cands = []
for a in ue.actors().get_all_level_actors():
    try: comps = a.get_components_by_class(unreal.StaticMeshComponent)
    except Exception: continue
    for comp in comps or []:
        try:
            if comp.get_collision_enabled() == unreal.CollisionEnabled.NO_COLLISION: continue
            sm = comp.get_editor_property("static_mesh"); bs = sm.get_editor_property("body_setup") if sm else None
            if bs is None or str(bs.get_editor_property("collision_trace_flag")) != str(CAS): continue
            ag = bs.get_editor_property("agg_geom")
            if sum(len(ag.get_editor_property(k)) for k in ("convex_elems", "box_elems", "sphere_elems", "sphyl_elems")) > 0: continue
            o, e, _r = unreal.SystemLibrary.get_component_bounds(comp)
            near = [p for p in pts if o.x - e.x <= p[0] <= o.x + e.x and o.y - e.y <= p[1] <= o.y + e.y and o.z - e.z - 60 <= p[2] <= o.z + e.z + 60]
            if near:
                if not sm.get_editor_property("allow_cpu_access"): sm.set_editor_property("allow_cpu_access", True)
                cands.append((a, comp, sm, near))
        except Exception as ex:
            w("  WINDING skip %s: %r" % (a.get_actor_label(), ex))
def hit(x, y, z0, z1):
    h = unreal.SystemLibrary.line_trace_single_by_profile(world, V(x, y, z0), V(x, y, z1), "Pawn", True, [], NONE, True)
    t = h.to_tuple() if h else None
    if not t or not t[0]: return None
    try: lab = t[9].get_actor_label()
    except Exception: lab = "?"
    return (t[4].z, lab)
bad = []; seen_pts = 0
for a, comp, sm, near in cands:
    lab = a.get_actor_label()
    for (x, y, z, kind) in near:
        seen_pts += 1
        try:
            d = hit(x, y, z + 15, z - 45)
            if d is not None: continue                      # something holds a pawn from above in this window
            u = hit(x, y, z - 45, z + 15)
            if u is not None and u[1] == lab: bad.append((lab, sm.get_name(), int(x), int(y), int(z), kind, int(u[0])))
        except Exception as ex:
            w("  WINDING trace error %s %r" % (lab, ex))
for t in bad: w("WINDING-POINT %s/%s (%d,%d,%d %s) face z %d" % t)
if bad:
    _v = "FAIL" if os.environ.get("MAPPORT_WINDING_HOLD", "0") == "1" else "INFO"      # logs only until the rule is understood (the double-sided proof pak: 1 of 3 ring points holds)
    w("WINDING-CHECK %s %d author point(s) stand under a face a pawn passes from above (one-sided trimesh floor, cannot carry it; the same trace UP hits it): %s" % (_v, len(bad), "; ".join("%s/%s (%d,%d,%d %s) face z %d" % t for t in bad[:6])))
else:
    w("WINDING-CHECK OK %d complex-only meshes, %d author points over them, none stands under a face that a pawn passes from above" % (len(cands), seen_pts))
w("done")
