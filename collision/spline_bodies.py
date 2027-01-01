"""spline_bodies.py - the author's collision of spline mesh components, as a separate blocking body.

A SplineMeshComponent deforms its mesh along a spline; the engine builds the collision of the deformed shape from the
mesh's own body.  In our rebuilt levels that deformed collision has holes (HornWood04 ramp: a trace along the middle
of a segment misses, only thin end slices are hit; the cause inside the engine is NOT found).  The author's pak carries
the result of that deformation: every segment component has its own BodySetup with convex hulls in component space.
This leg puts exactly those hulls on one hidden static mesh actor at the actor's place (simple blocking body), turns
the collision of the spline components off (visible mesh without collision) and then checks that a trace down the
middle of every body hits it.

OPEN QUESTION (not solved): why the engine's own collision of the spline mesh components is full of holes in our
rebuilt levels is NOT known.  Measured on HornWood04's ramp: the components exist with the author's parameters, but a
trace along the middle of a segment misses, only thin slices at the segment ends are hit, with or without author hulls
on the mesh, with an empty collision cache, after update_mesh() and with explicit spline boundaries.  This leg does not
fix that; it replaces the engine's collision with the author's own result of the deformation (his BodySetup of each
segment component).  A level whose author data has no such BodySetup is NOT-JUDGED here, not passed.

  env: MAPPORT_OUTPKG, MAPPORT_JSON (the author's actor dump), MAPPORT_STATUS
       MAPPORT_SPLINE_CHECK_ONLY=1   only the build guard (no change)
  lines: SPLINE-BODY ... / SPLINE-BODY-CHECK OK|FAIL ... / SPLINE-BODIES n actors m hulls / done"""
import unreal, os, json, math
import sys as _sys, os as _os
_f = globals().get('__file__') or ''
for _p in (_os.environ.get('MAPPORT_SCRIPTS') or _os.environ.get('MAPPORT_WORK', ''), _os.path.dirname(_os.path.abspath(_f)) if _f else ''):
    if _p and _p not in _sys.path: _sys.path.insert(0, _p)
import ue_compat as ue
import hull_geom, hull_env, author_hulls

PKG = os.environ.get("MAPPORT_OUTPKG", "")
JSON_IN = os.environ.get("MAPPORT_JSON", "")
SF = os.environ.get("MAPPORT_STATUS", "/tmp/spline_bodies.txt")
CHECK_ONLY = os.environ.get("MAPPORT_SPLINE_CHECK_ONLY") == "1"
open(SF, "w").close()
def m(s):
    with open(SF, "a") as fh: fh.write(str(s) + "\n")
    unreal.log("SPB: " + str(s))

def _v(d, k, dflt):
    d = d or {}
    return tuple(float(d.get(c, dflt)) for c in k)

def comp_transform(p):
    loc = _v(p.get("RelativeLocation"), "XYZ", 0.0)
    rot = _v(p.get("RelativeRotation"), ("Pitch", "Yaw", "Roll"), 0.0)
    sc = _v(p.get("RelativeScale3D"), "XYZ", 1.0)
    return unreal.Transform(location=unreal.Vector(*loc), rotation=unreal.Rotator(roll=rot[2], pitch=rot[0], yaw=rot[1]), scale=unreal.Vector(*sc))

def hull_txt(verts):
    return "(VertexData=(%s))" % ",".join("(X=%.6f,Y=%.6f,Z=%.6f)" % v for v in verts)

def make_convex(verts):
    k = unreal.KConvexElem()
    return k if k.import_text(hull_txt(verts)) else None

def collect(dump):
    """{actor name: [(component name, [hull as list of actor-space (x,y,z)])]} for every SplineMeshComponent that has
    a BodySetup with convex elements in the author's dump."""
    comps, bodies = {}, {}
    for i, a in enumerate(dump):
        t = str(a.get("Type", ""))
        if t == "SplineMeshComponent":
            comps[(a.get("Outer"), a.get("Name"), i)] = a.get("Properties") or {}
        elif t == "BodySetup":
            # the BodySetup names its component by name AND by index in the dump (OuterIdx): component names repeat between actors
            oi = a.get("OuterIdx")
            bodies.setdefault(oi if isinstance(oi, int) and 0 <= oi < len(dump) and dump[oi].get("Name") == a.get("Outer") else a.get("Outer"), []).append(a)
    allc = {}
    for a in dump:
        if a.get("Outer") and "Component" in str(a.get("Type", "")):
            allc[(a.get("Outer"), a.get("Name"))] = a.get("Properties") or {}

    def chain(actor, cname):
        """Relative transforms from the component up to (not including) the root component, whose own transform is the actor's."""
        out, seen = [], set()
        cur = cname
        while cur and cur not in seen:
            seen.add(cur)
            pr = allc.get((actor, cur))
            if pr is None:
                break
            par = pr.get("AttachParent")
            if not par:
                break                                  # the root component: its transform is the actor's transform
            out.append(comp_transform(pr))
            nm = str((par or {}).get("ObjectName", "")).rsplit(".", 1)[-1].rstrip("'")
            cur = nm
        return out

    out = {}
    for (actor, cname, ci), p in comps.items():
        trs = chain(actor, cname) or [comp_transform(p)]
        hulls = []
        for b in (bodies.get(ci, []) + bodies.get(cname, [])):
            for ce in (((b.get("Properties") or {}).get("AggGeom") or {}).get("ConvexElems") or []):
                et = comp_transform({"RelativeLocation": (ce.get("Transform") or {}).get("Translation"),
                                     "RelativeScale3D": (ce.get("Transform") or {}).get("Scale3D")})
                pts = []
                for q in ce.get("VertexData") or []:
                    w = et.transform_location(unreal.Vector(q.get("X", 0), q.get("Y", 0), q.get("Z", 0)))
                    for tr in trs:
                        w = tr.transform_location(w)
                    pts.append((w.x, w.y, w.z))
                if len(pts) >= 4:
                    hulls.append(pts)
        if hulls:
            out.setdefault(actor, []).append((cname, hulls))
    return out

world = ue.load_map(PKG)
if hasattr(ue, "world_ready_for_traces"):
    ue.world_ready_for_traces(world, m)
eas = ue.actors()
dump = json.load(open(JSON_IN, encoding="utf-8"))
found = collect(dump)
m("author spline components with convex bodies: %d actors, %d components" % (len(found), sum(len(v) for v in found.values())))
if not found:
    m("SPLINE-BODIES NOT-JUDGED: no spline mesh component with an author body in %s (nothing to do)" % os.path.basename(JSON_IN))
by_label = {}
for a in eas.get_all_level_actors():
    by_label.setdefault(a.get_actor_label(), a)
    by_label.setdefault(a.get_name(), a)
MAP_BASE = PKG.rsplit("/", 1)[1].replace("-", "_")
DIR = PKG.rsplit("/", 1)[0]
at = unreal.AssetToolsHelpers.get_asset_tools()
TQ = unreal.TraceTypeQuery.TRACE_TYPE_QUERY1
n_act = n_hull = 0
fails = 0

def _others(ba):
    """every other actor of the level, read NOW: a list kept from before holds the bodies of an earlier run that this run
    destroys, and the trace call refuses a destroyed actor (FR-Mars: TypeError on actors_to_ignore, map not saved)"""
    return [a for a in eas.get_all_level_actors() if a != ba]

def body_actor(label):
    return by_label.get("COLLISION_SplineBody_" + label)

for aname, comps in sorted(found.items()):
    act = by_label.get(aname)
    if act is None:
        m("SPLINE-BODY %s: no such actor in the level (the author's actor is not rebuilt): nothing to attach" % aname)
        fails += 1
        continue
    hulls = [h for _, hs in comps for h in hs]
    tf = act.get_actor_transform()
    if not CHECK_ONLY:
        name = "SM_%s_SplineBody_%s" % (MAP_BASE, "".join(ch if ch.isalnum() else "_" for ch in aname))
        full = DIR + "/" + name
        if ue.asset_exists(full):
            ue.assets.delete_asset(full)
        sm = at.create_asset(name, DIR, unreal.StaticMesh, None)
        desc = sm.create_static_mesh_description()
        grp = desc.create_polygon_group()
        for pts in hulls:
            tris = hull_geom.hull_tris(pts)
            if not tris:
                continue
            for (i, j, k), _pl, _ar in tris:
                vids = [desc.create_vertex() for _ in range(3)]
                for vid, ix in zip(vids, (i, j, k)):
                    desc.set_vertex_position(vid, unreal.Vector(*pts[ix]))
                desc.create_triangle(grp, [desc.create_vertex_instance(v) for v in vids])
        sm.build_from_static_mesh_descriptions([desc])
        bs = sm.get_editor_property("body_setup")
        if bs is None:
            sm.set_editor_property("body_setup", unreal.BodySetup()); bs = sm.get_editor_property("body_setup")
        agg = unreal.KAggregateGeom()
        agg.set_editor_property("convex_elems", [e for e in (make_convex(h) for h in hulls) if e])
        bs.set_editor_property("agg_geom", agg)
        bs.set_editor_property("collision_trace_flag", unreal.CollisionTraceFlag.CTF_USE_SIMPLE_AS_COMPLEX)
        ue.assets.save_asset(full)
        old = body_actor(aname)
        if old is not None:
            eas.destroy_actor(old)
        ba = eas.spawn_actor_from_class(unreal.StaticMeshActor, tf.translation, tf.rotation.rotator())
        ba.set_actor_label("COLLISION_SplineBody_" + aname)
        ba.set_actor_scale3d(tf.scale3d)
        c = ba.static_mesh_component
        c.set_editor_property("static_mesh", unreal.load_asset(full))
        c.set_editor_property("mobility", unreal.ComponentMobility.STATIC)
        c.set_collision_profile_name("BlockAll")
        c.set_editor_property("visible", False)
        c.set_editor_property("hidden_in_game", True)
        by_label["COLLISION_SplineBody_" + aname] = ba
        for sc in act.get_components_by_class(unreal.SplineMeshComponent):
            sc.set_collision_enabled(unreal.CollisionEnabled.NO_COLLISION)
        m("SPLINE-BODY %s: %d hulls from %d segment components -> %s (hidden, BlockAll, simple); spline components collision off" % (aname, len(hulls), len(comps), name))
    n_act += 1; n_hull += len(hulls)
    # build guard: a trace down the middle of every body must hit the body (not just the end slices)
    ba = body_actor(aname)
    if os.environ.get("MAPPORT_SPLINE_TEST_NOBODY") == "1" and ba is not None:
        ba.static_mesh_component.set_collision_enabled(unreal.CollisionEnabled.NO_COLLISION)   # in memory only, never saved: proves the guard fails without a body
    ign = _others(ba)       # only the body is looked at: a rock or grass patch lying on the ramp is another actor's business
    for cname, hs in comps:
        for idx, pts in enumerate(hs):
            cx = sum(p[0] for p in pts) / len(pts); cy = sum(p[1] for p in pts) / len(pts)
            top = hull_env.top_z(hs, cx, cy)
            if top is None:
                m("SPLINE-BODY-CHECK FAIL %s %s hull %d: the middle point (%.0f,%.0f) is not inside the hull's own footprint" % (aname, cname, idx, cx, cy)); fails += 1; continue
            w0 = tf.transform_location(unreal.Vector(cx, cy, top + 300.0)); w1 = tf.transform_location(unreal.Vector(cx, cy, top - 300.0))
            h = unreal.SystemLibrary.line_trace_single(world, w0, w1, TQ, False, ign, unreal.DrawDebugTrace.NONE, True)
            ok = False; hz = None; who = "?"
            if h:
                try:
                    tup = h.to_tuple()
                    if tup and tup[0]:                      # blocking_hit
                        for v in tup:
                            if isinstance(v, unreal.Vector):
                                hz = v.z; break
                        for v in tup:
                            if isinstance(v, unreal.Actor):
                                who = v.get_actor_label(); break
                except Exception:
                    hz = None
                ok = hz is not None and abs(hz - tf.transform_location(unreal.Vector(cx, cy, top)).z) <= 10.0 and who.startswith("COLLISION_SplineBody_")
            m("SPLINE-BODY-CHECK %s %s %s hull %d middle (%.0f,%.0f) body top z=%.1f hit z=%s by %s" % ("OK" if ok else "FAIL", aname, cname, idx, cx, cy, tf.transform_location(unreal.Vector(cx, cy, top)).z, ("%.1f" % hz) if hz is not None else "MISS", who))
            if not ok: fails += 1
# ---- the author's simple collision of recovered meshes where it stands over their triangles (author_hulls.py) --------------
def hull_mesh(name, hulls):
    """a static mesh whose triangles are the hulls' and whose convex elements block"""
    full = DIR + "/" + name
    if ue.asset_exists(full):
        ue.assets.delete_asset(full)
    sm = at.create_asset(name, DIR, unreal.StaticMesh, None)
    desc = sm.create_static_mesh_description()
    grp = desc.create_polygon_group()
    for pts in hulls:
        for (i, j, k), _pl, _ar in hull_geom.hull_tris(pts) or []:
            vids = [desc.create_vertex() for _ in range(3)]
            for vid, ix in zip(vids, (i, j, k)):
                desc.set_vertex_position(vid, unreal.Vector(*pts[ix]))
            desc.create_triangle(grp, [desc.create_vertex_instance(v) for v in vids])
    sm.build_from_static_mesh_descriptions([desc])
    bs = sm.get_editor_property("body_setup")
    if bs is None:
        sm.set_editor_property("body_setup", unreal.BodySetup()); bs = sm.get_editor_property("body_setup")
    agg = unreal.KAggregateGeom()          # convex elements, as the spline bodies: the triangles alone gave no collision to hit (FR-Nova_CUP 17 of 17)
    agg.set_editor_property("convex_elems", [e for e in (make_convex(h) for h in hulls) if e])
    bs.set_editor_property("agg_geom", agg)
    bs.set_editor_property("collision_trace_flag", unreal.CollisionTraceFlag.CTF_USE_SIMPLE_AS_COMPLEX)
    ue.assets.save_asset(full)
    return unreal.load_asset(full)

def author_hull_bodies():
    mesh_dir = os.path.join(os.path.dirname(JSON_IN), "recovered-assets", os.path.basename(JSON_IN).rsplit("-actors.json", 1)[0], "meshes")
    if not os.path.isdir(mesh_dir):
        m("AUTHOR-HULLS NOT-JUDGED: no recovered meshes at %s" % mesh_dir); return 0
    want = {}
    for f in sorted(os.listdir(mesh_dir)):
        if f.endswith(".json"):
            j = json.load(open(os.path.join(mesh_dir, f)))
            h = author_hulls.hulls_of(j.get("collision"))
            if h:
                want[str(j.get("name") or f[:-5])] = (h, j.get("positions") or [], j.get("indices") or [])
    made, rises, bad, n = {}, {}, 0, 0
    if not CHECK_ONLY:       # the bodies of an earlier run go first: a destroyed actor must not be met again (second run raised)
        for a in list(eas.get_all_level_actors()):
            if a.get_actor_label().startswith("COLLISION_AuthorHull_"):
                by_label.pop(a.get_actor_label(), None)
                eas.destroy_actor(a)
    for a in [x for x in eas.get_all_level_actors() if not x.get_actor_label().startswith("COLLISION_")]:
        for ci, c in enumerate(a.get_components_by_class(unreal.StaticMeshComponent)):
            sm = c.get_editor_property("static_mesh")
            if not sm:
                continue
            leaf = sm.get_path_name().split(".")[0].rsplit("/", 1)[-1]
            key = leaf if leaf in want else (leaf[:-2] if leaf.endswith("_N") and leaf[:-2] in want else None)
            if key is None or not sm.get_path_name().startswith("/Game/") or c.get_collision_enabled() == unreal.CollisionEnabled.NO_COLLISION \
                    or c.get_collision_response_to_channel(unreal.CollisionChannel.ECC_PAWN) != unreal.CollisionResponseType.ECR_BLOCK:       # a pawn passes it: nothing to stand on
                continue
            if c.get_editor_property("mobility") == unreal.ComponentMobility.MOVABLE:      # a door or lift: a body left standing would block the way for good
                continue
            tf = c.get_world_transform()
            sz = round(abs(tf.scale3d.z), 3)
            if (key, sz) not in rises:
                rises[(key, sz)] = author_hulls.worst_rise(want[key][0], want[key][1], want[key][2], sz)
            rise, at_ = rises[(key, sz)]
            if rise < author_hulls.RISE_MIN:
                continue
            label = "COLLISION_AuthorHull_%s_%d" % (a.get_actor_label(), ci)
            if not CHECK_ONLY:
                if key not in made:
                    made[key] = hull_mesh("SM_%s_AuthorHull_%s" % (MAP_BASE, "".join(ch if ch.isalnum() else "_" for ch in key)), want[key][0])
                ba = eas.spawn_actor_from_class(unreal.StaticMeshActor, tf.translation, tf.rotation.rotator())
                ba.set_actor_label(label)
                ba.set_actor_scale3d(tf.scale3d)
                bc = ba.static_mesh_component
                bc.set_editor_property("static_mesh", made[key])
                bc.set_editor_property("mobility", unreal.ComponentMobility.STATIC)
                bc.set_collision_profile_name("BlockAll")
                bc.set_editor_property("visible", False)
                bc.set_editor_property("hidden_in_game", True)
                by_label[label] = ba
            ba = by_label.get(label)
            n += 1
            # guard: along the mesh's own up axis through the worst sample, the first thing of this body hit is the hull top
            p_ = tf.transform_location(unreal.Vector(at_[0], at_[1], at_[2]))
            w0 = tf.transform_location(unreal.Vector(at_[0], at_[1], at_[2] + 300.0 / max(sz, 0.01)))
            w1 = tf.transform_location(unreal.Vector(at_[0], at_[1], at_[2] - 300.0 / max(sz, 0.01)))
            h = unreal.SystemLibrary.line_trace_single(world, w0, w1, TQ, False, _others(ba), unreal.DrawDebugTrace.NONE, True) if ba else None
            hp = next((v for v in (h.to_tuple() if h else []) if isinstance(v, unreal.Vector)), None)
            ok = hp is not None and (abs(hp.x - p_.x) + abs(hp.y - p_.y) + abs(hp.z - p_.z)) <= 30.0
            m("AUTHOR-HULL-CHECK %s %s %s rise=%.0f at (%.0f %.0f %.0f)" % ("OK" if ok else "FAIL", a.get_actor_label(), key, rise, p_.x, p_.y, p_.z))
            bad += 0 if ok else 1
    m("AUTHOR-HULLS %d component(s), check failures=%d" % (n, bad))
    return bad

try:                # counted on its own line (AUTHOR-HULLS): these are not spline bodies
    author_hull_bodies()
except Exception as ex:
    import traceback
    m("AUTHOR-HULL-CHECK FAIL the step raised: %r %s" % (ex, traceback.format_exc()[-400:].replace("\n", " | ")))
    m("AUTHOR-HULLS NOT-FINISHED, check failures=1")
m("SPLINE-BODIES %d actors %d hulls, check failures=%d" % (n_act, n_hull, fails))
if not CHECK_ONLY:
    m("save_map ok=%s" % ue.save_map(world, PKG))
m("done")
