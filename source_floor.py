#!/usr/bin/env python3
"""source_floor.py - why an author path node has no pawn floor in the CONVERTED map, judged on the SOURCE dump (pure Python).
Used by collision_qa.py so FLOORNODE-CHECK tells three cases apart:

  hazard    the node lies INSIDE a box the author made lethal (a death fan: BoxComponent KillVolume / PainVolume / DeathFan),
            exactly inside: no tolerance in any direction.  Silent in qa_findings (counted only).
  nosource  the source has no floor under the node either: no BSP polygon whose PLANE passes within a pawn's reach below the node
            (xy inside the polygon), no landscape under it, and no author mesh whose real bounds reach the node.  NOT silent:
            qa_findings prints FLOORNODE-NOSOURCE-CHECK FAIL ... needs a look (reaches buildwarn).
  floor     anything else, including everything that cannot be determined: the node keeps failing FLOORNODE-CHECK.

Rules (2026-12-25, after review):
  * BSP: every level Model with vertices; the polygon's plane height AT THE NODE's x,y (not the polygon's mean) must lie in
    [z-REACH, z+UP].  Up-facing means plane normal z > 0.7.
  * Landscape: a node inside the xy footprint of any LandscapeComponent (section base, root transform incl. rotation and scale,
    landscape_xform.py) is "floor": the height field is not read here.
  * Meshes: the world AABB of the mesh actor (bounds supplied by the caller from the editor's copy of the actor, i.e. the real
    asset bounds times its world transform) must not overlap the window [z-REACH, z+UP] at the node's x,y.  A mesh whose bounds are
    not supplied, or whose transform cannot be resolved, counts as a possible floor for every node within UNKNOWN_R / in the
    window of unknown_window (an unresolvable transform: for every node).
"""
import re
import xform_chain as xc
import landscape_xform as lx

REACH, UP = 300.0, 150.0
UNKNOWN_R = 3000.0                  # a mesh of unknown bounds: possible floor within this xy distance of its origin
UNKNOWN_DZ = (-2000.0, 500.0)       # ... and with its origin this far below / above the node
HAZARD_RE = re.compile(r"(KillVolume|PainVolume|DeathFan|KillZ|DeathVolume)", re.I)
UP_NZ = 0.7

def _pt_in_poly(x, y, poly):
    inside = False; n = len(poly)
    for i in range(n):
        x1, y1 = poly[i][0], poly[i][1]; x2, y2 = poly[(i + 1) % n][0], poly[(i + 1) % n][1]
        if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / (y2 - y1 + 1e-12) + x1:
            inside = not inside
    return inside

def up_polys(dump):
    """[(poly [(x,y,z)...], (nx,ny,nz))] of up-facing polygons of EVERY level Model with vertices."""
    out = []
    for e in dump:
        if e.get("Type") != "Model" or not (e.get("VertexBuffer") or {}).get("Vertices"): continue
        V = e["VertexBuffer"]["Vertices"]; off = 0
        for nd in e.get("Nodes") or []:
            n = nd.get("NumVertices", 0); pl = nd.get("Plane") or {}
            if n >= 3 and pl.get("Z", 0) > UP_NZ and off + n <= len(V):
                out.append(([(V[off + i]["Position"]["X"], V[off + i]["Position"]["Y"], V[off + i]["Position"]["Z"]) for i in range(n)],
                            (pl.get("X", 0.0), pl.get("Y", 0.0), pl["Z"])))
            off += n
    return out

def plane_z(poly, nrm, x, y):
    """z of the polygon's plane at x,y"""
    v = poly[0]
    return v[2] - (nrm[0] * (x - v[0]) + nrm[1] * (y - v[1])) / nrm[2]

def landscape_quads(dump):
    """[(four (x,y) corners of a component, zmin_unknown)] of every landscape component, in world xy"""
    out = []
    try:
        acts = lx.landscape_actors(dump)
    except Exception:
        return None
    for a in acts:
        for c in a["comps"]:
            n = c["size"]; rx, ry = c["rel"][0], c["rel"][1]
            quad = []
            for dx, dy in ((0, 0), (n, 0), (n, n), (0, n)):
                p = lx.world_point(a["xf"], rx + dx, ry + dy, lx.MID); quad.append((p[0], p[1]))
            out.append(quad)
    return out

def _chain_ok(dump, i, depth=0):
    """every attach parent named in the chain can be found in the dump (else the world transform would silently be parent-relative)"""
    p = (dump[i].get("Properties") or {}).get("AttachParent")
    if not isinstance(p, dict): return True
    j = xc.ref_index(p, len(dump))
    return j is not None and j != i and depth < 64 and _chain_ok(dump, j, depth + 1)

def _comp_world(dump, i):
    try: return xc.world_xf(dump, i) if _chain_ok(dump, i) else None
    except Exception: return None

def hazard_boxes(dump):
    """[(translation, quat, half extents)] of lethal/painful author boxes, world transform from the attach chain (rotation kept)."""
    out = []
    for i, e in enumerate(dump):
        if e.get("Type") == "BoxComponent" and HAZARD_RE.search(str(e.get("Name"))):
            w = _comp_world(dump, i)
            if w is None: continue
            be = (e.get("Properties") or {}).get("BoxExtent") or {"X": 32, "Y": 32, "Z": 32}
            t, q, s = w
            out.append((t, q, (abs(be.get("X", 32) * s[0]), abs(be.get("Y", 32) * s[1]), abs(be.get("Z", 32) * s[2]))))
    return out

def in_hazard(x, y, z, boxes):
    for t, q, h in boxes:
        l = xc.qrot((-q[0], -q[1], -q[2], q[3]), (x - t[0], y - t[1], z - t[2]))
        if abs(l[0]) <= h[0] and abs(l[1]) <= h[1] and abs(l[2]) <= h[2]: return True
    return False

def mesh_items(dump, bounds):
    """Static mesh components of the source as [(kind, data)]: ('box', (min,max)) with real world bounds when `bounds` (dict actor
    name -> ((x0,y0,z0),(x1,y1,z1)) world AABB, from the editor) has the owner, ('unknown', (x,y,z)) with the component origin when
    not, ('everywhere', None) when the transform cannot be resolved."""
    out = []
    for i, e in enumerate(dump):
        if e.get("Type") not in ("StaticMeshComponent", "InstancedStaticMeshComponent", "HierarchicalInstancedStaticMeshComponent"): continue
        b = (bounds or {}).get(e.get("Outer")) if e.get("Type") == "StaticMeshComponent" else None
        if b is not None:
            out.append(("box", b)); continue
        w = _comp_world(dump, i)
        out.append(("unknown", w[0]) if w is not None else ("everywhere", None))
    return out

def mesh_candidates(dump, bounds, x, y, z, unknown_r=600.0, polys=None, land=None):
    """For the lip rule (lip_node.py): the source mesh actors whose real world bounds hold the point's xy and reach the window [z-REACH, z+UP]
    (names, as keys of `bounds`), and the number of source mesh components that cannot be resolved near the point (no bounds from the level,
    origin within unknown_r in xy and in the window UNKNOWN_DZ, or an unresolvable transform): those can hide a floor, so they block the rule."""
    own, unresolved = set(), 0
    # a source floor that is not a mesh (BSP plane in reach, landscape under the point, the author's BlockingVolume floor over the point) is a floor
    # the source HAS: the point cannot be a lip (FR-Crescendo: three nodes stood on BlockingVolume36, a volume body our level had lost)
    for p_, n_ in (up_polys(dump) if polys is None else polys):
        if z - REACH <= plane_z(p_, n_, x, y) <= z + UP and _pt_in_poly(x, y, p_): unresolved += 1
    for q_ in ((landscape_quads(dump) if land is None else land) or []):
        if _pt_in_poly(x, y, q_): unresolved += 1
    names = {e.get("Name"): e.get("Type") for e in dump}
    for e in dump:
        if e.get("Type") == "BrushComponent" and "Blocking" in str(names.get(e.get("Outer"))):
            b = (bounds or {}).get(e.get("Outer"))
            if b is not None:
                (x0, y0, z0), (x1, y1, z1) = b
                if x0 <= x <= x1 and y0 <= y <= y1 and z1 >= z - REACH and z0 <= z + UP: unresolved += 1
            else: unresolved += 1
    for i, e in enumerate(dump):
        if e.get("Type") not in ("StaticMeshComponent", "InstancedStaticMeshComponent", "HierarchicalInstancedStaticMeshComponent"): continue
        b = (bounds or {}).get(e.get("Outer")) if e.get("Type") == "StaticMeshComponent" else None
        if b is not None:
            (x0, y0, z0), (x1, y1, z1) = b
            if x0 <= x <= x1 and y0 <= y <= y1 and z1 >= z - REACH and z0 <= z + UP: own.add(e.get("Outer"))
            continue
        w = _comp_world(dump, i)
        if w is None: unresolved += 1
        elif abs(w[0][0] - x) <= unknown_r and abs(w[0][1] - y) <= unknown_r and z + UNKNOWN_DZ[0] <= w[0][2] <= z + UNKNOWN_DZ[1]: unresolved += 1
    return sorted(own), unresolved

def classify(x, y, z, polys, landscape, meshes, hazards):
    if in_hazard(x, y, z, hazards): return "hazard"
    if landscape is None: return "floor"                    # landscape could not be read: undetermined
    for p, nrm in polys:
        if z - REACH <= plane_z(p, nrm, x, y) <= z + UP and _pt_in_poly(x, y, p): return "floor"
    for q in landscape:
        if _pt_in_poly(x, y, q): return "floor"
    for kind, d in meshes:
        if kind == "everywhere": return "floor"
        if kind == "box":
            (x0, y0, z0), (x1, y1, z1) = d
            if x0 <= x <= x1 and y0 <= y <= y1 and z1 >= z - REACH and z0 <= z + UP: return "floor"
        else:
            if abs(d[0] - x) <= UNKNOWN_R and abs(d[1] - y) <= UNKNOWN_R and z + UNKNOWN_DZ[0] <= d[2] <= z + UNKNOWN_DZ[1]: return "floor"
    return "nosource"

def classify_nodes(nodes, dump, bounds=None):
    """nodes [(name,x,y,z)] -> {name: 'hazard'|'nosource'|'floor'}.  bounds: see mesh_items (None = no real bounds known)."""
    polys, land, meshes, haz = up_polys(dump), landscape_quads(dump), mesh_items(dump, bounds), hazard_boxes(dump)
    return {n: classify(x, y, z, polys, land, meshes, haz) for n, x, y, z in nodes}
