"""stair_report.py: READ-ONLY.  Which level-model polys does rebuild_bsp_textured.py's stair deconflict match on this
built map?  Same slices (bounds of components whose mesh NAME contains stairs/stair/ramp/step) and the same poly test
as the leg; nothing is changed or saved.  Output: MAPPORT_STATUS lines `POLY ...` (one per matched poly, with the
slice's mesh/actor), `CLUSTER ...` (single link 600 uu, largest area first), `STAIR-REPORT ...` summary, `done`.
env: MAPPORT_OUTPKG, MAPPORT_STATUS, MAPPORT_JSON (default $MAPPORT_WORK/<Map>-actors.json)"""
import unreal, os, json, math
import sys as _sys, os as _os
_f = globals().get('__file__') or ''
for _p in (_os.environ.get('MAPPORT_WORK', ''), _os.path.dirname(_os.path.abspath(_f)) if _f else ''):
    if _p and _p not in _sys.path: _sys.path.insert(0, _p)
import ue_compat as ue
PKG = os.environ["MAPPORT_OUTPKG"]; MAP = PKG.rsplit("/", 1)[1]
SF = os.environ["MAPPORT_STATUS"]
JSON_IN = os.environ.get("MAPPORT_STAIR_JSON") or os.path.join(os.environ.get("MAPPORT_WORK", ""), MAP + "-actors.json")
open(SF, "w").close()
def m(s):
    with open(SF, "a") as f: f.write(str(s) + "\n")
try:
    exports = json.load(open(JSON_IN, encoding="utf-8"))
    wm = None
    for e in exports:
        if e.get("Type") == "Model" and (e.get("VertexBuffer") or {}).get("Vertices"):
            if wm is None or len(e["VertexBuffer"]["Vertices"]) > len(wm["VertexBuffer"]["Vertices"]): wm = e
    verts = wm["VertexBuffer"]["Vertices"]
    world = ue.load_map(PKG)
    S = []
    for a in ue.actors().get_all_level_actors():
        for c in a.get_components_by_class(unreal.StaticMeshComponent):
            sm = c.get_editor_property("static_mesh")
            if not sm: continue
            n = sm.get_path_name().split("/")[-1].lower()
            if not any(k in n for k in ("stairs", "stair", "ramp", "step")): continue
            o, e, r = unreal.SystemLibrary.get_component_bounds(c)
            S.append((o.x - e.x + 20, o.x + e.x - 20, o.y - e.y + 20, o.y + e.y - 20, o.z - e.z + 20, o.z + e.z + 170, n.split(".")[0], a.get_actor_label()))
    m("slices=%d" % len(S))
    for s in S: m("SLICE %s %s x=%.0f..%.0f y=%.0f..%.0f z=%.0f..%.0f" % (s[6], s[7], s[0], s[1], s[2], s[3], s[4], s[5]))
    off = 0; hits = []
    for i, nd in enumerate(wm["Nodes"]):
        n = nd["NumVertices"]
        if n >= 3:
            ps = [(verts[off + k]["Position"]["X"], verts[off + k]["Position"]["Y"], verts[off + k]["Position"]["Z"]) for k in range(n)]
            cx = sum(p[0] for p in ps) / n; cy = sum(p[1] for p in ps) / n; cz = sum(p[2] for p in ps) / n
            sl = next((s for s in S if s[0] <= cx <= s[1] and s[2] <= cy <= s[3] and s[4] <= cz <= s[5]), None)
            if sl:
                a, b, c2 = ps[0], ps[1], ps[2]
                u = [b[j] - a[j] for j in range(3)]; v = [c2[j] - a[j] for j in range(3)]
                nx, ny, nz = u[1] * v[2] - u[2] * v[1], u[2] * v[0] - u[0] * v[2], u[0] * v[1] - u[1] * v[0]
                ln = math.sqrt(nx * nx + ny * ny + nz * nz) or 1.0
                if abs(nz / ln) > 0.35:
                    ax = ay = az = 0.0
                    for k in range(1, n - 1):
                        u = [ps[k][j] - a[j] for j in range(3)]; v = [ps[k + 1][j] - a[j] for j in range(3)]
                        ax += u[1] * v[2] - u[2] * v[1]; ay += u[2] * v[0] - u[0] * v[2]; az += u[0] * v[1] - u[1] * v[0]
                    hits.append(dict(node=i, c=(cx, cy, cz), area=0.5 * math.sqrt(ax * ax + ay * ay + az * az), nz=nd["Plane"]["Z"], n=n, sl=sl,
                                     bb=(min(p[0] for p in ps), max(p[0] for p in ps), min(p[1] for p in ps), max(p[1] for p in ps), min(p[2] for p in ps), max(p[2] for p in ps))))
        off += n
    for h in sorted(hits, key=lambda h: -h["area"]):
        sl = h["sl"]; inside = sl[0] - 20 <= h["bb"][0] and h["bb"][1] <= sl[1] + 20 and sl[2] - 20 <= h["bb"][2] and h["bb"][3] <= sl[3] + 20
        m("POLY node=%d c=(%.0f,%.0f,%.0f) area=%.0f nz=%.2f verts=%d bb=x%.0f..%.0f,y%.0f..%.0f,z%.0f..%.0f whole_poly_in_box=%s mesh=%s actor=%s box_z=%.0f..%.0f" % (
            h["node"], h["c"][0], h["c"][1], h["c"][2], h["area"], h["nz"], h["n"], h["bb"][0], h["bb"][1], h["bb"][2], h["bb"][3], h["bb"][4], h["bb"][5], inside, sl[6], sl[7], sl[4] - 20, sl[5] - 170))
    cl = []
    for h in hits:
        hit = [c for c in cl if any(math.dist(h["c"], o["c"]) < 600 for o in c)]
        new = [h]
        for c in hit: new += c; cl.remove(c)
        cl.append(new)
    cl.sort(key=lambda c: -sum(h["area"] for h in c))
    for c in cl:
        big = max(c, key=lambda h: h["area"])
        m("CLUSTER polys=%d tris=%d area=%.0f flat_area=%.0f x=%.0f..%.0f y=%.0f..%.0f z=%.0f..%.0f biggest=node%d c=(%.0f,%.0f,%.0f) area=%.0f nz=%.2f meshes=%s" % (
            len(c), sum(h["n"] - 2 for h in c), sum(h["area"] for h in c), sum(h["area"] for h in c if abs(h["nz"]) > 0.98),
            min(h["bb"][0] for h in c), max(h["bb"][1] for h in c), min(h["bb"][2] for h in c), max(h["bb"][3] for h in c), min(h["bb"][4] for h in c), max(h["bb"][5] for h in c),
            big["node"], big["c"][0], big["c"][1], big["c"][2], big["area"], big["nz"], ",".join(sorted(set(h["sl"][6] for h in c)))[:160]))
    m("STAIR-REPORT FLOOR-CHECK-STYLE %s slices=%d matched_polys=%d matched_tris=%d area=%.0f flat_area=%.0f clusters=%d" % (
        MAP, len(S), len(hits), sum(h["n"] - 2 for h in hits), sum(h["area"] for h in hits), sum(h["area"] for h in hits if abs(h["nz"]) > 0.98), len(cl)))
except Exception as ex:
    import traceback; m("STAIR-REPORT ERROR %r %s" % (ex, traceback.format_exc()[-600:]))
m("done")
