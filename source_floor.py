#!/usr/bin/env python3
"""source_floor.py - why an author path node has no pawn floor in the CONVERTED map, judged on the SOURCE dump (pure Python).
Used by collision_qa.py so FLOORNODE-CHECK tells three cases apart:

  hazard    the node lies INSIDE a box the author made lethal (a death fan: BoxComponent KillVolume / PainVolume / DeathFan),
            exactly inside: no tolerance in any direction.  Silent in qa_findings (counted only).
  nosource  the source has no floor under the node either: no BSP polygon whose PLANE passes within a pawn's reach below the node
            (xy inside the polygon), no landscape under it, and no author mesh whose real bounds reach the node.  NOT silent:
            qa_findings prints FLOORNODE-NOSOURCE-CHECK FAIL ... needs a look (reaches buildwarn).
  placeholder  the node's z is a constant the author's reach specs use where they have no z (95 nodes at z=5325 in FR-TheObservatory,
            2000..5850 below the terrain): same z to the unit, >= 20 points and >= 5 percent of all, most of them > 300 from the terrain.
  solid     the node lies inside the author's own BSP solid (bsp_region.py: tree walk, a point in rock; FR-Process n228 at z 4924 between a
            down face at 3162 and an up face at 5819): no floor can exist there, nothing was lost.  Counted apart (nodes_solid).
  air       only landscape under the node, and the terrain lies more than REACH below it (mid-air jump point).
            Both are counted and named in the log line, never silently OK and never a missing-floor FAIL.
  floor     anything else, including everything that cannot be determined: the node keeps failing FLOORNODE-CHECK.

Rules (2026-12-25, after review):
  * BSP: every level Model with vertices; the polygon's plane height AT THE NODE's x,y (not the polygon's mean) must lie in
    [z-REACH, z+UP].  Up-facing means plane normal z > 0.7.
  * Landscape: a node inside the xy footprint of any LandscapeComponent (section base, root transform incl. rotation and scale,
    landscape_xform.py) is "floor" when the height field (landheights json) has the terrain within [z-REACH, z+UP] there; terrain far
    below = air, terrain above the window = no floor from the landscape.  Without the height field every quad is a floor (old rule).
  * Meshes: the world AABB of the mesh actor (bounds supplied by the caller from the editor's copy of the actor, i.e. the real
    asset bounds times its world transform) must not overlap the window [z-REACH, z+UP] at the node's x,y.  A mesh whose bounds are
    not supplied, or whose transform cannot be resolved, counts as a possible floor for every node within UNKNOWN_R / in the
    window of unknown_window (an unresolvable transform: for every node).
"""
import collections, json, os, re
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

PAWN_HALF = 110.0                  # a pawn stands with its centre about this far above the floor (the roof test of FR-CWLv9d: floor 715 -> pawn at 825)

def drop_z(x, y, z, polys):
    """(drop z, floor z) for a client drop at a path node: the author's nearest BSP floor at or below the node (within REACH below, UP above) plus PAWN_HALF; the node's own z is
    NOT a drop height (a pawn put at the node z sits in the floor: FR-CWLv9d (-4980,6582,220) fell, FR-MoonPatrol points started inside the ground).  (None, None) without a BSP floor:
    the floor is then a mesh or terrain and the height must come from there."""
    best = None
    for p, n in polys:
        if _pt_in_poly(x, y, [(a, b) for a, b, c in p]):
            fz = plane_z(p, n, x, y)
            if z - REACH <= fz <= z + UP and (best is None or abs(fz - z) < abs(best - z)): best = fz
    return (None, None) if best is None else (best + PAWN_HALF, best)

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

# ---- terrain height and placeholder z (FR-TheObservatory: 95 of 129 "no floor" nodes at z exactly 5325, 2000..5850 below the terrain)
PH_MIN_COUNT = 20                  # a placeholder z is shared by at least this many distinct points ...
PH_MIN_SHARE = 0.05                # ... and by at least this share of all the map's reach points ...
PH_FAR = 300.0                     # ... and more than half of them lie farther than this from the terrain below them
PH_FAR_SHARE = 0.5

def load_terrain(path):
    """f(x, y) -> world z of the author's landscape (bilinear, no rotation: the landheights json has one root), or None when
    the file is missing / unreadable.  Same formula as import_landscape.py (z = rootLoc.z + (h-32768)/128*scale.z)."""
    try:
        L = json.load(open(path, encoding="utf-8"))
        rl, rs = L["rootLoc"], L["rootScale"]; H = {}
        for c in L["comps"]:
            for j, row in enumerate(c["heights"]):
                for i, h in enumerate(row): H[(c["bx"] + i, c["by"] + j)] = h
    except Exception:
        return None
    def f(x, y):
        gx = (x - rl[0]) / rs[0]; gy = (y - rl[1]) / rs[1]; ix, iy = int(gx // 1), int(gy // 1)
        hs = [H.get((ix, iy)), H.get((ix + 1, iy)), H.get((ix, iy + 1)), H.get((ix + 1, iy + 1))]
        if None in hs: return None
        fx, fy = gx - ix, gy - iy
        h = hs[0] * (1 - fx) * (1 - fy) + hs[1] * fx * (1 - fy) + hs[2] * (1 - fx) * fy + hs[3] * fx * fy
        return rl[2] + (h - 32768) / 128.0 * rs[2]
    return f

def find_placeholders(points, terrain, polys=None):
    """points [(name,x,y,z)] = ALL distinct reach points of the map -> {z: count} of z values that are a placeholder, not a floor:
    the same z to the unit, shared by >= PH_MIN_COUNT points and >= PH_MIN_SHARE of all, and most of them far (> PH_FAR) from the
    terrain under them and have no BSP floor polygon of the source within reach (real plateaus on BSP at z 6435 / 7565 in
    FR-TheObservatory are far from the terrain too).  Without terrain nothing can be proven: {}."""
    if terrain is None or not points: return {}
    by = collections.defaultdict(list)
    for _n, x, y, z in points: by[round(z)].append((x, y, z))
    out = {}
    for zr, ps in by.items():
        if len(ps) < PH_MIN_COUNT or len(ps) < PH_MIN_SHARE * len(points): continue
        far = tot = 0
        for x, y, z in ps:
            t = terrain(x, y)
            if t is None: continue
            tot += 1
            if abs(t - z) > PH_FAR and not any(z - REACH <= plane_z(p, nrm, x, y) <= z + UP and _pt_in_poly(x, y, p) for p, nrm in (polys or ())): far += 1
        if tot and far > PH_FAR_SHARE * tot: out[zr] = len(ps)
    return out

def classify(x, y, z, polys, landscape, meshes, hazards, terrain=None, placeholders=(), solid=None):
    """-> 'hazard' | 'placeholder' | 'floor' | 'air' | 'nosource'.  placeholder: z is a constant the author's data uses for "no z"
    (find_placeholders).  air: only a landscape under the node, and it lies more than REACH below it (a jump's mid-air point)."""
    if in_hazard(x, y, z, hazards): return "hazard"
    if round(z) in placeholders: return "placeholder"
    if solid is not None and solid(x, y, z): return "solid"      # inside the author's own BSP rock (FR-Process n228): neither a missing floor nor a part we lost
    if landscape is None: return "floor"                    # landscape could not be read: undetermined
    for p, nrm in polys:
        if z - REACH <= plane_z(p, nrm, x, y) <= z + UP and _pt_in_poly(x, y, p): return "floor"
    air = False
    for q in landscape:
        if _pt_in_poly(x, y, q):
            t = terrain(x, y) if terrain is not None else None
            if t is None or z - REACH <= t <= z + UP: return "floor"      # no height known: a quad is a floor (old rule)
            if t < z - REACH: air = True                       # terrain far below: nothing to stand on at the node
            # terrain above the node's window: the node is under the ground, no floor from the landscape
    for kind, d in meshes:
        if kind == "everywhere": return "floor"
        if kind == "box":
            (x0, y0, z0), (x1, y1, z1) = d
            if x0 <= x <= x1 and y0 <= y <= y1 and z1 >= z - REACH and z0 <= z + UP: return "floor"
        else:
            if abs(d[0] - x) <= UNKNOWN_R and abs(d[1] - y) <= UNKNOWN_R and z + UNKNOWN_DZ[0] <= d[2] <= z + UNKNOWN_DZ[1]: return "floor"
    return "air" if air else "nosource"

def classify_nodes(nodes, dump, bounds=None, terrain=None, all_points=None, solid=None):
    """nodes [(name,x,y,z)] -> {name: 'hazard'|'placeholder'|'solid'|'air'|'nosource'|'floor'}.  bounds: see mesh_items (None = no real
    bounds known).  terrain: load_terrain() (None = a landscape quad is a floor whatever its z, the old rule).  all_points: every
    reach point of the map (the share of a z is judged against them; default: nodes)."""
    polys, land, meshes, haz = up_polys(dump), landscape_quads(dump), mesh_items(dump, bounds), hazard_boxes(dump)
    ph = find_placeholders(all_points if all_points is not None else nodes, terrain, polys)
    return {n: classify(x, y, z, polys, land, meshes, haz, terrain, ph, solid) for n, x, y, z in nodes}
