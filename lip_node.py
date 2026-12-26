#!/usr/bin/env python3
"""lip_node.py - the LIP rule of FLOORNODE-CHECK (pure Python; collision_qa.py hands it the tracers).

An author path node that is a JumpStart/JumpEnd of a reach spec is a point the author's nav builder computed on the EDGE of its navmesh polygon.
FLOORNODE-CHECK judged its exact xy, so a point a few dozen units past the rim of a platform counted as "no pawn floor" (FR-Lifted01 n1106 /
n974, FR-HornWood04 n700 / n1001 / n1028, 2026-12-26: the floor is 80..200 uu away, no mesh under the point).  A failing node counts as a LIP node
only when BOTH hold:
  (a) a pawn floor exists within REACH_XY (200 uu) horizontally and within DZ (80 uu) in height of the node (found by rings of floor probes), and
  (b) the author's own geometry has no floor directly under the point either: every source mesh actor whose real bounds hold the point's xy and reach
      the floor window answers a trace (it has a collision body in our level, so its surface at the point is what the source has), and no source mesh
      near the point is unresolved (no bounds from the level / unresolvable transform = it may be a floor we lack).
If the source has floor there and we do not (a mesh actor of the window without collision body, a mesh the level lacks, a displaced actor) it is a real
gap, whatever lies nearby.  Lip nodes are counted and listed (NODE-LIP lines, FLOORNODE-LIP-CHECK in qa_findings), never silent.
"""
import math

REACH_XY, DZ, RING_STEP, RING_N = 200.0, 80.0, 40.0, 16

def nearest_floor(x, y, z, floor_at, reach=REACH_XY, dz=DZ):
    """-> (px, py, fz, distance) of the nearest ring point with a floor within dz of z, or None.  floor_at(px, py) -> z or None."""
    r = RING_STEP
    while r <= reach + 1e-6:
        best = None
        for k in range(RING_N):
            a = 2.0 * math.pi * k / RING_N
            px, py = x + r * math.cos(a), y + r * math.sin(a)
            fz = floor_at(px, py)
            if fz is not None and abs(fz - z) <= dz and (best is None or abs(fz - z) < abs(best[2] - z)): best = (px, py, fz, r)
        if best: return best
        r += RING_STEP
    return None

def judge(x, y, z, floor_at, cands, unresolved):
    """cands: [(actor name, answers_traces bool)] from source_floor.mesh_candidates; unresolved: its second value.
    -> ('lip', {'floor': (px,py,fz), 'd': r, 'dz': fz-z}) or ('gap', reason)"""
    if unresolved: return "gap", "%d source mesh components near the point cannot be resolved (a floor we lack cannot be excluded)" % unresolved
    silent = [n for n, ok in cands if not ok]
    if silent: return "gap", "source mesh actor(s) over the point have no collision body in our level: %s" % ", ".join(silent[:3])
    f = nearest_floor(x, y, z, floor_at)
    if f is None: return "gap", "no pawn floor within %.0f uu and %.0f in height" % (REACH_XY, DZ)
    return "lip", {"floor": (f[0], f[1], f[2]), "d": f[3], "dz": f[2] - z}
