"""floor_sweep.py: the "capsule starts inside something" handling of floor_check.py, as a pure function (no Unreal), so a regression case can run it.

floor_check sweeps the pawn capsule straight down from a probe point.  A sweep whose capsule starts inside a body returns an
initial overlap (t[1]) and no floor.  Two kinds of body overlap a nav sample:
  - a big volume that CONTAINS the sample (FR-City point i: a 3970 uu tall BlockingVolume): not a floor, it is ignored;
  - the floor itself, when the nav mesh sits a little below the collision surface (Recast voxels on a slope: 20-65 uu on the
    landscape hills of FR-SteakIsland): lifting the start clears it.
The old loop lifted the start (0, +60, +150) for the FIRST overlap only; after the first body was ignored it swept again from the
point itself, found the landscape overlapping and ignored that too, and the pawn then "fell" through the landscape to the lowest
blocking volume: FR-SteakIsland FLOOR-CHECK FAIL deep=39 (all 39 sit on COLLISION_Landscape, 20-65 uu under its surface; bots
and pawns stand on it).  FR-Schwanstein (3 points, COLLISION_BSP) and FR-Serenity_UT4 (1) show the same "starts inside A,B (ignored)".
Fix: every re-sweep after an ignored body lifts again (LIFTS), and a body is ignored only when the capsule is still inside it at
the highest lift.
sweep(x, y, z0, zbottom, ignore_list) -> None or a tuple t with t[1] = initial overlap, t[9] = the actor hit (as unreal's HitResult.to_tuple()).
"""
LIFTS = (0.0, 60.0, 150.0)
MAX_IGNORED = 4


def sweep_down(sweep, x, y, zc, killz, ign, label=lambda a: str(a), lifts=LIFTS, max_ignored=MAX_IGNORED):
    """-> (t, z0, inside_of, ign): t the final sweep result, z0 where it started, inside_of the labels of the bodies that were ignored."""
    inside_of = []
    while True:
        for lift in lifts:
            z0 = zc + lift
            t = sweep(x, y, z0, killz, ign)
            if not (t and t[1]):
                break                       # t[1] = initial overlap (the capsule starts inside something)
        if not (t and t[1]) or t[9] is None or len(inside_of) >= max_ignored:
            break
        # still inside something at the top lift: that body cannot be the floor (a volume around the point); sweep again without it,
        # lifting again (the floor under it may overlap at the lower starts too)
        inside_of.append(label(t[9])); ign = ign + [t[9]]
    return t, z0, inside_of, ign
