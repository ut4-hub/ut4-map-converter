# bsp_collision_probe.py -- read-only BSP collision probe (run through run_editor.sh; env MAPPORT_OUTPKG, MAPPORT_STATUS)
# Writes detail lines and ONE verdict line to MAPPORT_STATUS:
#   BSP-PROBE OK|FAIL|NA starts=x/n grid=y/m bsp_components=k dead=d dup=u
# starts: player starts with blocking geometry within 256 uu below them (any component)
# flagbases: flag bases / flag spawners / delivery points with blocking geometry within 256 uu below them
# grid:   24x24 vertical traces over the bounds of all BSP model components that hit a ModelComponent
# dead:   BSP model components that no ray hits (36 rays per axis, 3 axes, traced against that component only)
# dup:    BSP model components whose collision is IDENTICAL to that of another component (same hit distances on a
#         common set of 432 rays over the whole BSP bounds, at least 3 hits): distinct components sharing one physics mesh
# NA   = the level has no BSP model components.
# FAIL = any of: dup > 25% of the components (and at least 2), dead > 25% (and at least 1), more than 25% of the starts without ground, any flag base without ground (CTF-Castle: floors cut away), grid under 25%.
import unreal, os, sys
sys.path.insert(0, os.environ.get("MAPPORT_SCRIPTS") or os.environ.get("MAPPORT_WORK", "")); import ue_compat as ue
SF = os.environ["MAPPORT_STATUS"]; PKG = os.environ["MAPPORT_OUTPKG"]; out = []; verdict = "BSP-PROBE FAIL probe-error"
def world_trace(w, a, b):
    h = unreal.SystemLibrary.line_trace_single(w, a, b, unreal.TraceTypeQuery.TRACE_TYPE_QUERY1, True, [], unreal.DrawDebugTrace.NONE, False)
    if not h: return None
    c = [x for x in h.to_tuple() if isinstance(x, unreal.PrimitiveComponent)]
    return c[0] if c else None
def comp_hit(c, a, b):
    r = c.line_trace_component(a, b, True, False, False)
    if not r: return None
    v = [x for x in (r if isinstance(r, tuple) else (r,)) if isinstance(x, unreal.Vector)]
    return v[0] if v else (True if not isinstance(r, tuple) else None)
def comp_trace(c, a, b):
    return comp_hit(c, a, b) is not None
try:
    w = ue.load_map(PKG); acts = ue.actors().get_all_level_actors()
    wpath = w.get_path_name().split(".")[0]
    mcs = [c for c in unreal.ObjectIterator(unreal.PrimitiveComponent)
           if c.get_class().get_name() == "ModelComponent" and c.get_path_name().split(".")[0] == wpath]
    mcs.sort(key=lambda c: c.get_name())
    lo = [1e30] * 3; hi = [-1e30] * 3; dead = 0; N = 6
    for c in mcs:
        o, e, _r = unreal.SystemLibrary.get_component_bounds(c)
        mn = [o.x - e.x, o.y - e.y, o.z - e.z]; mx = [o.x + e.x, o.y + e.y, o.z + e.z]
        for k in range(3): lo[k] = min(lo[k], mn[k]); hi[k] = max(hi[k], mx[k])
        hits = 0; rays = 0
        for ax in range(3):
            u, v = [k for k in range(3) if k != ax]
            for i in range(N):
                for j in range(N):
                    p = [0.0, 0.0, 0.0]; q = [0.0, 0.0, 0.0]
                    p[u] = q[u] = mn[u] + (mx[u] - mn[u]) * (i + 0.5) / N
                    p[v] = q[v] = mn[v] + (mx[v] - mn[v]) * (j + 0.5) / N
                    p[ax] = mx[ax] + 10.0; q[ax] = mn[ax] - 10.0
                    rays += 1; hits += comp_trace(c, unreal.Vector(*p), unreal.Vector(*q)) or comp_trace(c, unreal.Vector(*q), unreal.Vector(*p))
        dead += (hits == 0)
        out.append("MC %s extent=(%.0f,%.0f,%.0f) hits=%d/%d" % (c.get_name(), e.x, e.y, e.z, hits, rays))
    dup = 0
    if mcs:
        M = 12; rays = []
        for ax in range(3):
            u, v = [k for k in range(3) if k != ax]
            for i in range(M):
                for j in range(M):
                    p = [0.0, 0.0, 0.0]; q = [0.0, 0.0, 0.0]
                    p[u] = q[u] = lo[u] + (hi[u] - lo[u]) * (i + 0.5) / M
                    p[v] = q[v] = lo[v] + (hi[v] - lo[v]) * (j + 0.5) / M
                    p[ax] = hi[ax] + 10.0; q[ax] = lo[ax] - 10.0
                    rays.append((unreal.Vector(*p), unreal.Vector(*q), ax))
        sigs = {}
        for c in mcs:
            sig = []
            for a, b, ax in rays:
                h = comp_hit(c, a, b)
                sig.append(None if h is None else (round((h.x, h.y, h.z)[ax]) if isinstance(h, unreal.Vector) else 1))
            if sum(1 for x in sig if x is not None) >= 3: sigs.setdefault(tuple(sig), []).append(c.get_name())
        for names in sigs.values():
            if len(names) > 1: dup += len(names); out.append("DUP %d components share one collision mesh: %s" % (len(names), " ".join(names[:12])))
    sx = sn = fx = fn = 0; GROUND = 256.0
    for a in acts:
        if "PlayerStart" in a.get_class().get_name():
            l = a.get_actor_location(); c = world_trace(w, l, unreal.Vector(l.x, l.y, l.z - GROUND)); sn += 1; sx += c is not None
            out.append("PS %s (%.0f,%.0f,%.0f) -> %s" % (a.get_name(), l.x, l.y, l.z, (c.get_class().get_name() + "/" + c.get_name()) if c else None))
        elif any(t in a.get_class().get_name() for t in ("FlagBase", "FlagSpawner", "DeliveryPoint")):
            # a flag base stands on the floor: trace from a little above its origin
            l = a.get_actor_location(); c = world_trace(w, unreal.Vector(l.x, l.y, l.z + 60.0), unreal.Vector(l.x, l.y, l.z - GROUND)); fn += 1; fx += c is not None
            out.append("FB %s (%.0f,%.0f,%.0f) -> %s" % (a.get_name(), l.x, l.y, l.z, (c.get_class().get_name() + "/" + c.get_name()) if c else None))
    k = len(mcs)
    if k == 0:
        verdict = "BSP-PROBE NA starts=%d/%d grid=0/0 bsp_components=0 dead=0 dup=0" % (sx, sn)
    else:
        G = 24; gy = 0
        for i in range(G):
            for j in range(G):
                x = lo[0] + (hi[0] - lo[0]) * (i + 0.5) / G; y = lo[1] + (hi[1] - lo[1]) * (j + 0.5) / G
                c = world_trace(w, unreal.Vector(x, y, hi[2] + 10.0), unreal.Vector(x, y, lo[2] - 10.0))
                gy += bool(c) and c.get_class().get_name() == "ModelComponent"
        bad = (dup >= 2 and dup * 4 > k) or (dead >= 1 and dead * 4 > k) or (sn > 0 and (sn - sx) * 4 > sn) or (fx < fn) or (gy * 4 < G * G)
        verdict = "BSP-PROBE %s starts=%d/%d flagbases=%d/%d grid=%d/%d bsp_components=%d dead=%d dup=%d" % ("FAIL" if bad else "OK", sx, sn, fx, fn, gy, G * G, k, dead, dup)
except Exception as ex:
    out.append("FAILED %r" % ex)
out.append(verdict)
open(SF, "w").write("\n".join(out) + "\ndone\n")      # the done marker: without it notrun.py calls the step not run
