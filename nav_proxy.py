"""nav_proxy.py: nav-build-only floor proxies for meshes the navigation build ignores.

THE CLASS (FR-SteakIsland, 2026-12-26): a static mesh whose collision is the complex triangle mesh alone (trace flag
CTF_USE_COMPLEX_AS_SIMPLE, no simple prim at all) is walkable for pawns, but the Recast nav build produced no polygon on
some of them (Burger_Bottombun_low_001: none on its whole top; with one simple box added the same top gets a mesh).  Players
and bots start on such a floor, so every start was off the nav mesh and bots stood still.

THE FIX (this module): after nav_probe.py reports starts or flag bases off the mesh, ONE more nav build runs with a thin
proxy slab under each of those points, and the slabs are removed before the map is saved (the saved nav tiles keep the
polygons), so play collision stays the author's.  A slab is made only where
  - a complex trace straight down from the point hits a static mesh within REACH,
  - that mesh is complex-as-simple with NO simple prims (anything else is not this class), and
  - the slab outline (a square of half-size HALF, shrunk by halves to MIN_HALF) lies entirely on that same mesh at the same
    height (+-TOL): eight probes around the point.  The slab top is the traced surface, the slab is THICK thin, so it
    never covers a hole, an arch opening or a gap: a point in a hole has no floor below and gets no slab.
`plan` is pure (the trace is passed in) and is what tools/batch59/regress tests; `spawn` / `remove` are the editor side.
"""
HALF = 200.0
MIN_HALF = 50.0
THICK = 8.0
REACH = 600.0
TOL = 25.0
TAG = "NAVPROXY_"

def parse(text):
    """'label|x|y|z;label|x|y|z' -> [(label, x, y, z)]"""
    out = []
    for t in (text or "").split(";"):
        p = t.split("|")
        if len(p) == 4:
            try: out.append((p[0], float(p[1]), float(p[2]), float(p[3])))
            except ValueError: pass
    return out

def plan(points, probe):
    """points [(label, x, y, z)]; probe(x, y, z0) -> None | (surface_z, mesh_key, eligible) for a complex trace down from z0.
    Returns (proxies, skipped); proxy = dict(label, x, y, top, half, mesh); skipped = [(label, reason)]."""
    proxies, skipped = [], []
    for label, x, y, z in points:
        c = probe(x, y, z)
        if c is None:
            skipped.append((label, "no floor below the point")); continue
        top, mesh, ok = c
        if not ok:
            skipped.append((label, "the floor mesh %s has simple collision or is not complex-as-simple" % mesh)); continue
        if z - top > REACH:
            skipped.append((label, "floor %.0f uu below the point (reach %.0f)" % (z - top, REACH))); continue
        half = HALF
        while half >= MIN_HALF:
            good = True
            for dx in (-half, 0.0, half):
                for dy in (-half, 0.0, half):
                    if dx == 0.0 and dy == 0.0: continue
                    q = probe(x + dx, y + dy, top + 50.0)
                    if q is None or q[1] != mesh or abs(q[0] - top) > TOL:
                        good = False; break
                if not good: break
            if good: break
            half /= 2.0
        else:
            skipped.append((label, "the floor is narrower than %.0f uu around the point" % (2 * MIN_HALF))); continue
        proxies.append(dict(label=label, x=x, y=y, top=top, half=half, mesh=mesh))
    return proxies, skipped

# ---- editor side -------------------------------------------------------------------------------------------------
def _probe_factory(world):
    import unreal
    NONE = unreal.DrawDebugTrace.NONE; TQ = unreal.TraceTypeQuery.TRACE_TYPE_QUERY1
    def probe(x, y, z0):
        h = unreal.SystemLibrary.line_trace_single(world, unreal.Vector(x, y, z0), unreal.Vector(x, y, z0 - 3000.0), TQ, True, [], NONE, True)
        if not h: return None
        t = h.to_tuple(); c = t[10]
        try: sm = c.get_editor_property("static_mesh")
        except Exception: sm = None
        if sm is None: return (t[4].z, "non-mesh", False)
        bs = sm.get_editor_property("body_setup"); prims = 0; cas = False
        if bs is not None:
            ag = bs.get_editor_property("agg_geom")
            for p in ("convex_elems", "box_elems", "sphere_elems", "sphyl_elems"):
                try: prims += len(ag.get_editor_property(p))
                except Exception: pass
            cas = "COMPLEX_AS_SIMPLE" in str(bs.get_editor_property("collision_trace_flag"))
        return (t[4].z, sm.get_path_name().split(".")[0], bool(cas and prims == 0))
    return probe

def spawn(world, points_text, say):
    """Spawn the slabs for the points; returns the actor list (pass it to remove() before the map is saved)."""
    import unreal
    pts = parse(points_text)
    proxies, skipped = plan(pts, _probe_factory(world))
    for label, why in skipped: say("NAV-PROXY skipped %s: %s" % (label, why))
    cube = unreal.load_asset("/Engine/BasicShapes/Cube")
    actors = []
    for i, p in enumerate(proxies):
        a = unreal.EditorLevelLibrary.spawn_actor_from_class(unreal.StaticMeshActor, unreal.Vector(p["x"], p["y"], p["top"] - THICK / 2.0))
        a.set_actor_label(TAG + str(i))
        a.static_mesh_component.set_editor_property("static_mesh", cube)
        a.set_actor_scale3d(unreal.Vector(2 * p["half"] / 100.0, 2 * p["half"] / 100.0, THICK / 100.0))
        actors.append(a)
        say("NAV-PROXY %s slab centre (%.0f,%.0f) top %.0f half %.0f on %s" % (p["label"], p["x"], p["y"], p["top"], p["half"], p["mesh"]))
    say("NAV-PROXY slabs=%d skipped=%d" % (len(actors), len(skipped)))
    return actors

def remove(actors, say):
    import unreal
    n = 0
    for a in actors:
        try:
            unreal.EditorLevelLibrary.destroy_actor(a); n += 1
        except Exception as ex:
            say("NAV-PROXY remove failed %r" % (ex,))
    say("NAV-PROXY removed %d of %d slabs before the save" % (n, len(actors)))
    return n
