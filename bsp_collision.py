"""Reusable BSP->collision-StaticMesh emitter for the UT4 map-reconstruction pipeline.

The cooked UT4.15 world UModel (exported by CUE4Parse) stores, per BSP Node, a
convex polygon whose render vertices are packed *sequentially* in Model.VertexBuffer
(sum(node.NumVertices) == len(VertexBuffer.Vertices)). We fan-triangulate each node
into a StaticMeshDescription, build a UStaticMesh, and flag it USE_COMPLEX_AS_SIMPLE
so the render tris act as collision -> a walkable floor/walls surface, no CSG needed.

build_bsp_collision_mesh(model_json, out_pkg) -> (StaticMesh, ntris)
"""
import unreal
import sys as _sys, os as _os
_f = globals().get('__file__') or ''
for _p in (_os.environ.get('MAPPORT_SCRIPTS') or _os.environ.get('MAPPORT_WORK', ''), _os.path.dirname(_os.path.abspath(_f)) if _f else '', _os.path.dirname(_os.path.dirname(_os.path.abspath(_f))) if _f else ''):
    if _p and _p not in _sys.path: _sys.path.insert(0, _p)
import ue_compat as ue

def _v(p): return unreal.Vector(float(p["X"]), float(p["Y"]), float(p["Z"]))

def build_static_mesh_from_polys(polys, out_pkg, asset_name):
    """polys: list of list[(x,y,z)] convex polygons (world space). Returns (sm, ntris)."""
    at = unreal.AssetToolsHelpers.get_asset_tools()
    # fresh asset
    if ue.asset_exists(out_pkg + "/" + asset_name):
        ue.assets.delete_asset(out_pkg + "/" + asset_name)
    sm = at.create_asset(asset_name, out_pkg, unreal.StaticMesh, None)
    desc = sm.create_static_mesh_description()
    grp = desc.create_polygon_group()
    ntris = 0
    for poly in polys:
        if len(poly) < 3:
            continue
        vids = []
        for (x, y, z) in poly:
            vid = desc.create_vertex()
            desc.set_vertex_position(vid, unreal.Vector(x, y, z))
            vids.append(vid)
        # fan triangulate
        for k in range(1, len(vids) - 1):
            tri = []
            for vid in (vids[0], vids[k], vids[k + 1]):
                vi = desc.create_vertex_instance(vid)
                try: desc.set_vertex_instance_uv(vi, unreal.Vector2D(0.0, 0.0), 0)
                except Exception:
                    try: desc.set_vertex_instance_uv(vi, 0, unreal.Vector2D(0.0, 0.0))
                    except Exception: pass
                tri.append(vi)
            desc.create_triangle(grp, tri)
            ntris += 1
    sm.build_from_static_mesh_descriptions([desc])
    # collision: use the render triangles as collision
    bs = sm.get_editor_property("body_setup")
    if bs is None:
        sm.set_editor_property("body_setup", unreal.BodySetup())
        bs = sm.get_editor_property("body_setup")
    bs.set_editor_property("collision_trace_flag", unreal.CollisionTraceFlag.CTF_USE_COMPLEX_AS_SIMPLE)
    ue.assets.save_asset(out_pkg + "/" + asset_name)
    return sm, ntris

def world_bsp_polys(model_json):
    """Yield world-space convex polygons from a persistent-level world UModel."""
    verts = model_json["VertexBuffer"]["Vertices"]
    off = 0
    for nd in model_json["Nodes"]:
        n = nd["NumVertices"]
        if n >= 3:
            poly = [(verts[off + i]["Position"]["X"],
                     verts[off + i]["Position"]["Y"],
                     verts[off + i]["Position"]["Z"]) for i in range(n)]
            yield poly
        off += n
    assert off == len(verts), "vertex packing mismatch %d != %d" % (off, len(verts))

if __name__ == "__main__":
    import json, os
    SF = (__import__("os").environ.get("MAPPORT_WORK") or "/path/to/work-mapport") + "/bsp_collision.txt"; open(SF, "w").close()
    def m(s):
        with open(SF, "a") as f: f.write(str(s) + "\n")
        unreal.log("BSPCOL: " + str(s))
    try:
        d = json.load(open(os.environ.get("MAPPORT_JSON", (__import__("os").environ.get("MAPPORT_WORK") or "/path/to/work-mapport") + "/FR-Morbias-actors.json")))
        world = None
        for e in d:
            if e.get("Type") == "Model" and e.get("Outer") == "PersistentLevel" and (e.get("VertexBuffer") or {}).get("Vertices"):
                if world is None or len(e["VertexBuffer"]["Vertices"]) > len(world["VertexBuffer"]["Vertices"]):
                    world = e
        m("world model=%s verts=%d nodes=%d" % (world["Name"], len(world["VertexBuffer"]["Vertices"]), len(world["Nodes"])))
        polys = list(world_bsp_polys(world))
        m("polys=%d" % len(polys))
        sm, nt = build_static_mesh_from_polys(polys, "/Game/RecoveredMaps", "SM_FR_Morbias_Collision")
        m("built SM tris=%d bounds=%s" % (nt, sm.get_bounds()))
        bs = sm.get_editor_property("body_setup")
        m("collision_trace_flag=%s" % bs.get_editor_property("collision_trace_flag"))
        m("done")
    except Exception as ex:
        import traceback; m("EXC %r" % ex); m(traceback.format_exc())
