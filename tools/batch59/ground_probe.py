# read-only: what is the ground at given XY points of a built map (agent-coll).  Writes only its status file.
# env MAPPORT_OUTPKG, MAPPORT_STATUS, MAPPORT_PROBE_POINTS="x,y;x,y;..." (plus every PlayerStart when MAPPORT_PROBE_STARTS=1)
import unreal, os, sys
sys.path.insert(0, os.environ.get("MAPPORT_WORK", ""))
import ue_compat as ue
SF = os.environ["MAPPORT_STATUS"]; open(SF, "w").close()
def m(s): open(SF, "a").write(str(s) + "\n")
world = ue.load_map(os.environ["MAPPORT_OUTPKG"])
pts = []
for t in os.environ.get("MAPPORT_PROBE_POINTS", "").split(";"):
    v = [float(x) for x in t.split(",") if x.strip()]
    if len(v) >= 2: pts.append(("pt", v[0], v[1], v[2] if len(v) > 2 else None))
acts = ue.actors().get_all_level_actors()
if os.environ.get("MAPPORT_PROBE_STARTS", "0") == "1":
    for a in acts:
        if "PlayerStart" in a.get_class().get_name():
            l = a.get_actor_location(); pts.append((a.get_actor_label(), l.x, l.y, l.z))
killz = None
try: killz = world.get_world_settings().get_editor_property("kill_z")
except Exception: pass
m("map %s actors=%d killz=%s points=%d" % (os.environ["MAPPORT_OUTPKG"], len(acts), killz, len(pts)))
def prims(sm):
    bs = sm.get_editor_property("body_setup"); n = 0
    if not bs: return "nobody"
    ag = bs.get_editor_property("agg_geom")
    for p in ("convex_elems", "box_elems", "sphere_elems", "sphyl_elems"):
        try: n += len(ag.get_editor_property(p))
        except Exception: pass
    return "prims=%d flag=%s" % (n, str(bs.get_editor_property("collision_trace_flag")).split(".")[-1].split(":")[0])
def what(h):
    t = h.to_tuple(); a = t[9]; c = t[10]; s = "z=%.0f" % t[4].z
    if a is None: return s + " actor=None comp=%s" % (c.get_name() if c else None)
    s += " %s[%s]" % (a.get_actor_label(), a.get_class().get_name())
    if c is not None:
        s += " comp=%s[%s] profile=%s" % (c.get_name(), c.get_class().get_name(), c.get_collision_profile_name())
        try:
            sm = c.get_editor_property("static_mesh")
            if sm: s += " mesh=%s %s" % (sm.get_path_name().split(".")[0], prims(sm))
        except Exception: pass
    return s
TQ = unreal.TraceTypeQuery.TRACE_TYPE_QUERY1
for lab, x, y, z in pts:
    top = (z + 150) if z is not None else 30000.0
    bot = (killz - 100) if killz is not None else -30000.0
    m("POINT %s (%.0f,%.0f%s)" % (lab, x, y, ",%.0f" % z if z is not None else ""))
    for cx in (True, False):
        hs = unreal.SystemLibrary.line_trace_multi(world, unreal.Vector(x, y, top), unreal.Vector(x, y, bot), TQ, cx, [], unreal.DrawDebugTrace.NONE, True) or []
        m("  %s hits=%d" % ("complex(eye)" if cx else "simple(pawn sweep model, line)", len(hs)))
        for h in hs[:6]: m("    " + what(h))
        if not hs:
            h = unreal.SystemLibrary.line_trace_single(world, unreal.Vector(x, y, top), unreal.Vector(x, y, bot), TQ, cx, [], unreal.DrawDebugTrace.NONE, True)
            m("    single: " + (what(h) if h else "none"))
    # visible geometry at this XY, by bounds (whatever its collision)
    near = []
    for a in acts:
        try:
            o, e = a.get_actor_bounds(False)
            if abs(x - o.x) <= e.x and abs(y - o.y) <= e.y and e.z < 4000 and (z is None or abs((o.z + e.z) - z) < 600):
                for c in a.get_components_by_class(unreal.StaticMeshComponent):
                    sm = c.get_editor_property("static_mesh")
                    if sm: near.append("%s[%s] top=%.0f mesh=%s %s profile=%s enabled=%s" % (a.get_actor_label(), a.get_class().get_name(), o.z + e.z, sm.get_path_name().split(".")[0], prims(sm), c.get_collision_profile_name(), str(c.get_collision_enabled()).split(".")[-1].split(":")[0]))
        except Exception: pass
    for n in near[:12]: m("  bounds-over-point: " + n)
m("done")
