#!/usr/bin/env python3
"""source_floor.py - pure Python (no Unreal): why an author path node has no pawn floor in the CONVERTED map, judged on the
SOURCE dump.  Used by collision_qa.py (node oracle) so FLOORNODE-CHECK fails only for a node whose floor the author really had.

  hazard   the node lies inside a volume the author made lethal or painful (a death fan, KillVolume, PainVolume, kill-Z volume):
           pawns are meant to die/be hurt there, there is no floor to restore (FR-MiddlePoint BP_DeathFan_Toggleable).
  nosource no up-facing BSP polygon within a pawn's reach below the node (xy inside the polygon, z in [z-REACH, z+UP]) and no
           author static mesh component origin close by.  The converted map cannot be wrong about a floor the source never had (FR-MiddlePoint
           40 of 40 listed nodes; pawns landed exactly on the source's floors).
  floor    anything else: a real missing floor, the node FAILS.
Meshes are judged conservatively by component origin only (a mesh within MESH_R horizontally and in the z window keeps the node a
real failure): a wrong "floor" costs a look at a map, a wrong "nosource" would hide a hole.
"""
import re, sys

REACH, UP, MESH_R = 300.0, 150.0, 1500.0
HAZARD_RE = re.compile(r"(KillVolume|PainVolume|DeathFan|KillZ|DeathVolume|UTKillVolume|UTPainVolume)", re.I)

def _pt_in_poly(x, y, poly):
    inside = False; n = len(poly)
    for i in range(n):
        x1, y1 = poly[i][0], poly[i][1]; x2, y2 = poly[(i + 1) % n][0], poly[(i + 1) % n][1]
        if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / (y2 - y1 + 1e-12) + x1:
            inside = not inside
    return inside

def up_polys(dump):
    """Up-facing (normal.z > 0.7) polygons of the biggest Model export: [[(x,y,z)...]...].  Same walk as import_bsp."""
    best = None
    for e in dump:
        if e.get("Type") == "Model" and (e.get("VertexBuffer") or {}).get("Vertices"):
            if best is None or len(e["VertexBuffer"]["Vertices"]) > len(best["VertexBuffer"]["Vertices"]): best = e
    out = []
    if not best: return out
    V = best["VertexBuffer"]["Vertices"]; off = 0
    for nd in best.get("Nodes") or []:
        n = nd.get("NumVertices", 0)
        if n >= 3 and (nd.get("Plane") or {}).get("Z", 0) > 0.7:
            out.append([(V[off + i]["Position"]["X"], V[off + i]["Position"]["Y"], V[off + i]["Position"]["Z"]) for i in range(n)])
        off += n
    return out

def mesh_origins(dump):
    out = []
    for e in dump:
        if e.get("Type") in ("StaticMeshComponent", "InstancedStaticMeshComponent"):      # the dump puts the location on the component
            rl = ((e.get("Properties") or {}).get("RelativeLocation") or e.get("Location"))
            if isinstance(rl, dict) and "X" in rl: out.append((rl["X"], rl["Y"], rl.get("Z", 0.0)))
    return out

def hazard_boxes(dump):
    """World AABBs (x0,y0,z0,x1,y1,z1) of lethal/painful author volumes and Blueprint hazard boxes.  A BoxComponent named like a
    hazard is placed with its attach parent's RelativeLocation/RelativeScale3D (Blueprint actors carry no world transform of their
    own in the dump); a box without BoxExtent uses UE's default 32."""
    comps = {}
    for e in dump:
        if e.get("Type") in ("SceneComponent", "BoxComponent") and isinstance(e.get("Properties"), dict):
            comps[(e.get("Outer"), e.get("Name"))] = e
    out = []
    for e in dump:
        if e.get("Type") == "BoxComponent" and HAZARD_RE.search(str(e.get("Name"))):
            p = e.get("Properties") or {}
            par = ((p.get("AttachParent") or {}).get("ObjectName") or "")
            m = re.search(r"\.([^.']+)\.([^.']+)'?$", par)
            s = comps.get((m.group(1), m.group(2))) if m else None
            sp = (s or {}).get("Properties") or {}
            loc = sp.get("RelativeLocation") or {"X": 0, "Y": 0, "Z": 0}; sc = sp.get("RelativeScale3D") or {"X": 1, "Y": 1, "Z": 1}
            rl = p.get("RelativeLocation") or {"X": 0, "Y": 0, "Z": 0}; be = p.get("BoxExtent") or {"X": 32, "Y": 32, "Z": 32}
            c = [loc[k] + rl[k] * sc.get(k, 1) for k in "XYZ"]; h = [abs(be[k] * sc.get(k, 1)) for k in "XYZ"]
            out.append((c[0] - h[0], c[1] - h[1], c[2] - h[2], c[0] + h[0], c[1] + h[1], c[2] + h[2]))
    return out

def classify(x, y, z, polys, meshes, hazards):
    for b in hazards:
        if b[0] <= x <= b[3] and b[1] <= y <= b[4] and b[2] - 60 <= z <= b[5] + 60: return "hazard"
    for p in polys:
        zs = [q[2] for q in p]
        if z - REACH <= sum(zs) / len(zs) <= z + UP and _pt_in_poly(x, y, p): return "floor"
    for mx, my, mz in meshes:
        if abs(mx - x) <= MESH_R and abs(my - y) <= MESH_R and z - REACH <= mz <= z + UP: return "floor"
    return "nosource"

def classify_nodes(nodes, dump):
    """nodes [(name,x,y,z)] -> {name: 'hazard'|'nosource'|'floor'}"""
    polys, meshes, haz = up_polys(dump), mesh_origins(dump), hazard_boxes(dump)
    return {n: classify(x, y, z, polys, meshes, haz) for n, x, y, z in nodes}
