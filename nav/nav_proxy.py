"""nav_proxy.py: nav-build-only floor proxies for meshes the navigation build ignores.

THE CLASS (FR-SteakIsland, 2026-12-26): a static mesh whose collision is the complex triangle mesh alone (trace flag
CTF_USE_COMPLEX_AS_SIMPLE, no simple prim at all) is walkable for pawns, but the Recast nav build produced no polygon on
some of them (Burger_Bottombun_low_001: none on its whole top; with one simple box added the same top gets a mesh).  Players
and bots start on such a floor, so every start was off the nav mesh and bots stood still.

THE FIX (this module): after nav_probe.py reports starts or flag bases off the mesh, ONE more nav build runs with thin proxy slabs
covering the connected floor of that mesh around each of those points, and the slabs are removed before the map is saved (the saved
nav tiles keep the polygons), so play collision stays the author's.  Slabs exist only where
  - a trace straight down from the point hits a static mesh within REACH,
  - that mesh is complex-as-simple with NO simple prims (anything else is not this class), and
  - the cell (CELL wide, flood-filled from the point) lies entirely on that same mesh: centre and corners hit it within TOL, and
    neighbouring cells differ by at most STEP.  The slab is THICK thin with its top at the traced surface, so it never covers a
    hole, an arch opening or a gap (a point in a hole has no floor below and gets no slab).
`plan` is pure (the trace is passed in) and is what tools/batch59/regress tests; `spawn` / `remove` are the editor side.
"""
CELL = 200.0
STEP = 25.0
MAX_CELLS = 600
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
    """points [(label, x, y, z)]; probe(x, y, z0) -> None | (surface_z, mesh_key, eligible) for a trace down from z0.
    From the cell under each point the floor of the same mesh is covered with CELL-wide slabs by flood fill: a cell is taken when its
    centre and its four corners hit that mesh within TOL of the centre height and the centre is within STEP of the neighbour it was
    reached from (so a slab chain follows a gentle slope and stops at a rim, a hole or a drop).  A start alone on a 400 uu patch would be an
    island the bots cannot leave, hence the whole connected floor.  Returns (proxies, skipped);
    proxy = dict(label, x, y, top, half, mesh); skipped = [(label, reason)]."""
    proxies, skipped, seen = [], [], set()
    def cell_of(x, y): return (int(round(x / CELL)), int(round(y / CELL)))
    for label, x, y, z in points:
        c = probe(x, y, z)
        if c is None:
            skipped.append((label, "no floor below the point")); continue
        top, mesh, ok = c
        if not ok:
            skipped.append((label, "the floor mesh %s has simple collision or is not complex-as-simple" % mesh)); continue
        if z - top > REACH:
            skipped.append((label, "floor %.0f uu below the point (reach %.0f)" % (z - top, REACH))); continue
        if cell_of(x, y) in seen: continue
        queue = [(cell_of(x, y), top)]; n0 = len(proxies); first = True
        while queue and len(proxies) - n0 < MAX_CELLS:
            (cx, cy), ztop = queue.pop()
            if (cx, cy) in seen: continue
            px, py = cx * CELL, cy * CELL
            q = probe(px, py, ztop + 50.0)
            if q is None or q[1] != mesh or abs(q[0] - ztop) > STEP + (0 if not first else REACH):
                continue
            zc = q[0]; good = True
            for dx, dy in ((-1, -1), (-1, 1), (1, -1), (1, 1)):
                r = probe(px + dx * CELL / 2.0, py + dy * CELL / 2.0, zc + 50.0)
                if r is None or r[1] != mesh or abs(r[0] - zc) > TOL: good = False; break
            if not good: continue
            seen.add((cx, cy)); first = False
            proxies.append(dict(label=label, x=px, y=py, top=zc, half=CELL / 2.0, mesh=mesh))
            for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)): queue.append(((cx + dx, cy + dy), zc))
        if len(proxies) == n0: skipped.append((label, "no cell of the floor under the point fits (narrower than %.0f uu or too steep)" % CELL))
    return proxies, skipped

# ---- editor side -------------------------------------------------------------------------------------------------
def _probe_factory(world):
    import unreal
    NONE = unreal.DrawDebugTrace.NONE
    def probe(x, y, z0):
        # a small pawn-profile capsule, as floor_check.py sweeps: the editor's line trace does not see a complex-only mesh (no CPU copy of its triangles)
        h = unreal.SystemLibrary.capsule_trace_single_by_profile(world, unreal.Vector(x, y, z0), unreal.Vector(x, y, z0 - 3000.0), 8.0, 8.0, "Pawn", False, [], NONE, True)
        if not h: return None
        t = h.to_tuple(); c = t[10]
        try: sm = c.get_editor_property("static_mesh")
        except Exception: sm = None
        if sm is None: return (t[5].z, "non-mesh", False)
        bs = sm.get_editor_property("body_setup"); prims = 0; cas = False
        if bs is not None:
            ag = bs.get_editor_property("agg_geom")
            for p in ("convex_elems", "box_elems", "sphere_elems", "sphyl_elems"):
                try: prims += len(ag.get_editor_property(p))
                except Exception: pass
            cas = "COMPLEX_AS_SIMPLE" in str(bs.get_editor_property("collision_trace_flag"))
        return (t[5].z, sm.get_path_name().split(".")[0], bool(cas and prims == 0))
    return probe

def spawn(world, points_text, say):
    """Spawn the slabs for the points; returns the actor list (pass it to remove() before the map is saved)."""
    import unreal
    pts = parse(points_text)
    try:
        import ue_compat
        h, n = ue_compat.world_ready_for_traces(world, say)      # the level's meshes have no physics body until the asset-compile queue is flushed
        say("NAV-PROXY collision scene: %s of %s actors answer a trace" % (h, n))
    except Exception as ex:
        say("NAV-PROXY world_ready_for_traces: %r" % (ex,))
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
            if unreal.EditorLevelLibrary.destroy_actor(a) is not False: n += 1
        except Exception as ex:
            say("NAV-PROXY remove failed %r" % (ex,))
    say("NAV-PROXY removed %d of %d slabs before the save" % (n, len(actors)))
    return n
