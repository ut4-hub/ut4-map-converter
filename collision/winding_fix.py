"""Editor leg: WINDING-FIX - a floor wound as a ceiling gets a reversed copy of its triangles (FR-CWLv9d SM_Tuba_Tower_TopBit, 2026-12-26).

A placed complex-as-simple mesh is a one-sided trimesh for a pawn: a face wound as a ceiling lets it through from above (winding_check.py).  For every converter-owned
complex-only mesh with an author point (reach point) standing on such a face this adds, to the mesh description, a reversed copy of exactly the connected DOWN-facing walkable
region under the points (winding_check.region_to_mirror); the original triangles stay (the visible side is unchanged), nothing else of the mesh is touched, a mesh without a
bad point is not opened.  Stock meshes of the shared tree are never written (reported).  Proof by experiment: pak with the reversed ring, 8 of 8 ring points hold in the client.
Writes WINDING-FIX lines to MAPPORT_STATUS.   env: MAPPORT_OUTPKG  MAPPORT_STATUS  MAPPORT_WINDING_POINTS (json [[x,y,z,kind],...])  MAPPORT_WINDING_FIX (1 default, 0 = report only)"""
import os, json, sys, unreal
_d = os.path.dirname(os.path.abspath(__file__))
if _d not in sys.path: sys.path.insert(0, _d)
import ue_compat as ue
import winding_check as WC
SF = os.environ["MAPPORT_STATUS"]
APPLY = os.environ.get("MAPPORT_WINDING_FIX", "1") == "1"
def w(s):
    with open(SF, "a") as f: f.write(str(s) + "\n")
try: pts = json.load(open(os.environ["MAPPORT_WINDING_POINTS"]))
except Exception as ex:
    w("WINDING-FIX NA no author points (%r)" % (ex,)); w("done"); raise SystemExit
ue.load_map(os.environ["MAPPORT_OUTPKG"])
V = unreal.Vector; NONE = unreal.DrawDebugTrace.NONE
world = ue.editor_world()
try: ue.world_ready_for_traces(world, w)
except Exception as ex: w("  WINDING-FIX world_ready %r" % (ex,))
def hit(x, y, z0, z1):
    h = unreal.SystemLibrary.line_trace_single_by_profile(world, V(x, y, z0), V(x, y, z1), "Pawn", True, [], NONE, True)
    t = h.to_tuple() if h else None
    if not t or not t[0]: return None
    try: lab = t[9].get_actor_label()
    except Exception: lab = "?"
    return (t[4].z, lab)
CAS = unreal.CollisionTraceFlag.CTF_USE_COMPLEX_AS_SIMPLE

def local_tris(d):
    out = []
    for i in range(d.get_triangle_count()):
        t = unreal.TriangleID(i)
        vis = d.get_triangle_vertex_instances(t)
        vis = list(vis) if not isinstance(vis, tuple) else list(vis[0]) if hasattr(vis[0], "__iter__") else list(vis)
        P = [d.get_vertex_position(d.get_vertex_instance_vertex(v)) for v in vis]
        out.append(((P[0].x, P[0].y, P[0].z), (P[1].x, P[1].y, P[1].z), (P[2].x, P[2].y, P[2].z), vis, d.get_triangle_polygon_group(t)))
    return out

done_meshes, fixed_tris, reported = set(), 0, 0
repointed = 0
MAPKEY = os.environ["MAPPORT_OUTPKG"].rsplit("/", 1)[-1]
work = {}                                             # mesh package -> {"sm": mesh, "inst": [(world transform, bad points of this instance, label)]}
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
            pkg = sm.get_path_name().split(".")[0]
            o, e, _r = unreal.SystemLibrary.get_component_bounds(comp)
            near = [p for p in pts if o.x - e.x <= p[0] <= o.x + e.x and o.y - e.y <= p[1] <= o.y + e.y and o.z - e.z - 60 <= p[2] <= o.z + e.z + 60]
            if not near: continue
            # only the points the TRACE PAIR calls bad (winding_qa.py): nothing holds a pawn from above in [z-45, z+15] and the trace UP hits THIS instance.  A point that stands on
            # another mesh (or on an UP face of its own) never seeds a repair (first live run: a pillar and a grass tuft got 2 triangles each from points that stand elsewhere).
            lab = a.get_actor_label()
            if not sm.get_editor_property("allow_cpu_access"): sm.set_editor_property("allow_cpu_access", True)    # in memory; saved only with the repair below
            bad_pts = []
            for p in near:
                if hit(p[0], p[1], p[2] + 15, p[2] - 45) is not None: continue
                u = hit(p[0], p[1], p[2] - 45, p[2] + 15)
                if u is not None and u[1] == lab: bad_pts.append(p)
            if not bad_pts: continue
            tf = comp.get_world_transform(); sc = tf.scale3d
            if sc.x * sc.y * sc.z <= 0:
                w("WINDING-FIX SKIP %s mirrored instance %s" % (pkg, lab)); continue
            work.setdefault(pkg, {"sm": sm, "inst": []})["inst"].append((tf, bad_pts, lab))
        except Exception as ex:
            w("WINDING-FIX ERROR %s: %r" % (a.get_actor_label(), ex))
for pkg, wk in sorted(work.items()):                  # one repair per mesh: the union of the regions every instance needs (a mesh placed turned over needs another face)
    try:
        sm = wk["sm"]
        d = sm.get_static_mesh_description(0)
        lt = local_tris(d)
        region = set(); npts = 0
        for tf, bad_pts, lab in wk["inst"]:
            def tw(p, tf=tf):
                v = tf.transform_location(unreal.Vector(p[0], p[1], p[2])); return (v.x, v.y, v.z)
            wt = [(tw(t[0]), tw(t[1]), tw(t[2])) for t in lt]
            seeds = WC.seed_triangles(bad_pts, wt)
            region |= WC.region_to_mirror(wt, seeds); npts += len(bad_pts)
        if not region: continue
        if not ue.converter_built(pkg, sm):
            w("WINDING-FIX STOCK %s: %d author point(s) stand on %d ceiling-wound triangles, the mesh is not ours (not written)" % (pkg, npts, len(region))); reported += 1; continue
        if not APPLY:
            w("WINDING-FIX WOULD %s: mirror %d of %d triangles (%d points, %d instances)" % (pkg, len(region), len(lt), npts, len(wk["inst"]))); continue
        if pkg.startswith("/Game/RecoveredMaps/CollFix/") and not pkg.endswith("__" + MAPKEY):
            # a copy all maps share: the added triangles are this map's alone
            mine = "%s__%s" % (pkg, MAPKEY)
            if ue.asset_exists(mine): unreal.EditorAssetLibrary.delete_asset(mine)
            new = unreal.EditorAssetLibrary.duplicate_asset(pkg, mine)
            if new is None:
                w("WINDING-FIX ERROR %s: no map-own copy, not written" % pkg); continue
            for a in ue.actors().get_all_level_actors():
                for comp in a.get_components_by_class(unreal.StaticMeshComponent) or []:
                    cur = comp.get_editor_property("static_mesh")
                    if cur and cur.get_path_name().split(".")[0] == pkg:
                        comp.set_editor_property("static_mesh", new); repointed += 1
            pkg, sm = mine, new
            d = sm.get_static_mesh_description(0)
            lt = local_tris(d)
        n = 0
        for i in sorted(region):
            _a, _b, _c, vis, g = lt[i]
            d.create_triangle(g, [vis[2], vis[1], vis[0]]); n += 1
        sm.build_from_static_mesh_descriptions([d], False)
        ue.set_cas_readable(sm)
        ue.assets.save_asset(pkg)
        done_meshes.add(pkg); fixed_tris += n
        w("WINDING-FIX %s: mirrored %d of %d triangles for %d point(s) on %d instance(s) (reversed copy added, original kept)" % (pkg, n, len(lt), npts, len(wk["inst"])))
    except Exception as ex:
        w("WINDING-FIX ERROR %s: %r" % (pkg, ex))
if repointed:
    w("WINDING-FIX repointed %d component(s) to map-own copies, save_map ok=%s" % (repointed, ue.save_map(world, os.environ["MAPPORT_OUTPKG"])))
w("WINDING-FIX-SUMMARY %s meshes=%d triangles=%d stock_reported=%d" % ("applied" if APPLY else "report-only", len(done_meshes), fixed_tris, reported))
w("done")
