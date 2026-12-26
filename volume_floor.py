"""volume_floor.py - a BlockingVolume top as the floor of an author path node.

The author's floor is sometimes an invisible BlockingVolume (FR-Hill: BoxBrush45_5, z 3335..3835, 31000 x 9900 uu; 23 path nodes at z 3845 sit 10 uu above its top).
The editor's traces (Visibility / complex line traces, Pawn-profile sweeps) do not hit a brush volume, so collision_qa's ORIGINAL-WALKABLE test called those
nodes 'no pawn floor' (NODE-FAIL); the client stands on them (four dropped: alive at z 3945).  A node whose xy is inside an axis-aligned BlockingVolume's
bounds and whose z is at most 30 above and at most 80 below the volume's top has that volume as its floor.
Pure Python (no unreal): judge(x, y, z, vols) with vols = [(label, (x0,y0,z0), (x1,y1,z1))]."""
ABOVE = 80.0      # node at most this far above the top
BELOW = 30.0      # node at most this far below the top (node inside the top layer)
INSET = 10.0      # xy margin inside the bounds


def box_ok(rot):
    """AABB of the actor bounds is the brush only when the brush is axis aligned: pitch/roll ~0, yaw a multiple of 90"""
    p, y, r = rot
    return abs(p) < 1.0 and abs(r) < 1.0 and min(abs(y % 90.0), abs(90.0 - (y % 90.0))) < 1.0


def judge(x, y, z, vols):
    """-> (label, top) of the volume whose top is the node's floor, else None"""
    best = None
    for (lab, lo, hi) in vols:
        if not (lo[0] + INSET <= x <= hi[0] - INSET and lo[1] + INSET <= y <= hi[1] - INSET): continue
        top = hi[2]
        if -BELOW <= z - top <= ABOVE and (best is None or abs(z - top) < abs(z - best[1])): best = (lab, top)
    return best
