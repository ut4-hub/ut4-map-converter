"""grid_rule.py - which grid pass-through cells are "as in the original" (counted, named, not failed).

A grid cell where the eye sees a surface but the pawn sweep finds none is a pass-through.  It is the same in the
original game, and not our defect, when ALL of these hold for the actor that owns the cell:
  1. the mesh is a stock mesh of the base game (never a custom mesh: a custom mesh without collision still fails),
  2. nothing was overridden on our side (no body setup / collision settings written by the converter),
  3. the placement (location, rotation, scale) equals the author's within a small tolerance.
The line printed for the cells says which mesh and that its simple collision is absent / partial there (e.g. a tree
crown), so the case is named, never swallowed.  Pure functions: no engine import, tested in test_grid_rule.py."""

TOL_LOC = 1.0
TOL_ROT = 0.5
TOL_SCALE = 0.01


def _close(a, b, tol):
    return len(a) == len(b) and all(abs(float(x) - float(y)) <= tol for x, y in zip(a, b))


def _rot_close(a, b, tol=TOL_ROT):
    for x, y in zip(a, b):
        d = abs(float(x) - float(y)) % 360.0
        if min(d, 360.0 - d) > tol:
            return False
    return len(a) == len(b)


def same_placement(ours, author):
    """ours/author = (loc(x,y,z), rot(pitch,yaw,roll), scale(x,y,z)); author None = unknown = not equal."""
    if not ours or not author:
        return False
    return _close(ours[0], author[0], TOL_LOC) and _rot_close(ours[1], author[1]) and _close(ours[2], author[2], TOL_SCALE)


def classify(mesh_is_stock, overridden, ours, author):
    """-> (True, reason) when the cells count as 'as in the original', else (False, why not)."""
    if not mesh_is_stock:
        return False, "custom mesh"
    if overridden:
        return False, "collision overridden by the converter"
    if author is None:
        return False, "author placement unknown"
    if not same_placement(ours, author):
        return False, "placement differs from the author's"
    return True, "stock mesh, unchanged, placement equals the author's"


def author_transform(dump, actor_name):
    """The author's (loc, rot, scale) of a StaticMeshActor from the actor dump (component entries whose Outer is the
    actor), or None when the dump has no such component.  Defaults of the engine for missing keys."""
    for a in dump:
        if a.get("Outer") != actor_name or not str(a.get("Type", "")).endswith("StaticMeshComponent"):
            continue
        p = a.get("Properties") or {}
        loc = p.get("RelativeLocation") or {}
        rot = p.get("RelativeRotation") or {}
        sc = p.get("RelativeScale3D") or {}
        return ((loc.get("X", 0.0), loc.get("Y", 0.0), loc.get("Z", 0.0)),
                (rot.get("Pitch", 0.0), rot.get("Yaw", 0.0), rot.get("Roll", 0.0)),
                (sc.get("X", 1.0), sc.get("Y", 1.0), sc.get("Z", 1.0)))
    return None


STOCK_PREFIXES = ("/Game/RestrictedAssets/", "/Game/EpicInternal/")


def is_stock(mesh_pkg, basepak=()):
    """A stock mesh of the base game: listed in the base pak, or under Epic's own content roots (some of them, e.g.
    the Chill prototype trees, are not in the list of the base pak that is read here).  Map folders (tidu/, Maps/,
    RecoveredMaps/) are never stock."""
    if not mesh_pkg:
        return False
    return mesh_pkg in basepak or mesh_pkg.startswith(STOCK_PREFIXES)
