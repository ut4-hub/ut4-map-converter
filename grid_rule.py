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
    if isinstance(mesh_is_stock, tuple):
        if not mesh_is_stock[0]:
            return False, mesh_is_stock[1] or "not a stock mesh"
    elif not mesh_is_stock:
        return False, "custom mesh"
    if overridden:
        return False, "collision overridden by the converter"
    if author is None:
        return False, "author placement unknown"
    if not same_placement(ours, author):
        return False, "placement differs from the author's"
    return True, "stock mesh, unchanged, placement equals the author's"


_INDEX = {}


def _index(dump):
    """{actor name: [its StaticMeshComponent entries]}, built once per dump object."""
    k = id(dump)
    if k not in _INDEX:
        d = {}
        for a in dump:
            if str(a.get("Type", "")).endswith("StaticMeshComponent"):
                d.setdefault(a.get("Outer"), []).append(a)
        _INDEX.clear(); _INDEX[k] = d
    return _INDEX[k]


def author_transform(dump, actor_name):
    """The author's (loc, rot, scale) of a StaticMeshActor from the actor dump (component entries whose Outer is the
    actor), or None when the dump has no such component.  Defaults of the engine for missing keys."""
    idx = _index(dump)
    for a in idx.get(actor_name, ()):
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


def load_sums(path):
    """{relative path under Content: sha256} from a tree_guard manifest (path, size, mtime_ns, sha256) or a
    pristine list (path, sha256): the LAST tab column is the hash."""
    out = {}
    try:
        for line in open(path):
            f = line.rstrip("\n").split("\t")
            if len(f) >= 2 and len(f[-1]) == 64:
                out[f[0]] = f[-1]
    except Exception:
        return {}
    return out


def stock_unchanged(mesh_pkg, sums, sha_of_file):
    """-> (True, '') when the mesh file's checksum equals the pristine one; else (False, reason).  sha_of_file(rel)
    returns the hash of the current file or None.  A path alone is not enough: files there were overwritten before."""
    if not sums:
        return False, "no pristine snapshot list given"
    rel = mesh_pkg[len("/Game/"):] + ".uasset" if mesh_pkg.startswith("/Game/") else None
    if rel is None or rel not in sums:
        return False, "no pristine snapshot entry"
    for r in (rel, rel[:-len(".uasset")] + ".uexp"):      # the header AND the data file when the list has the data file
        if r not in sums:
            continue
        cur = sha_of_file(r)
        if cur is None:
            return False, "mesh file not readable"
        if cur != sums[r]:
            return False, "mesh file differs from the pristine snapshot"
    return True, ""


def mesh_fingerprint(verts, tris, nd=2):
    """Fingerprint of a triangle soup that does not depend on vertex/index order: (triangle count, sha1 of the sorted
    triangles, each as its three rounded vertex positions rotated to start at the smallest one).  verts = [(x,y,z)],
    tris = flat index list."""
    import hashlib
    out = []
    for i in range(0, len(tris) - 2, 3):
        t = [tuple(round(float(c), nd) for c in verts[tris[i + k]]) for k in range(3)]
        k = t.index(min(t))
        out.append(tuple(t[k:] + t[:k]))
    out.sort()
    return len(out), hashlib.sha1(repr(out).encode()).hexdigest()


COLLFIX_DIR = "/Game/RecoveredMaps/CollFix/"


def stock_candidates(mesh_pkg, all_mesh_pkgs):
    """For a CollFix copy: the stock packages (Epic roots) with the same asset name.  Only exactly one counts."""
    if not mesh_pkg or not mesh_pkg.startswith(COLLFIX_DIR):
        return []
    name = mesh_pkg.rsplit("/", 1)[-1]
    return [p for p in all_mesh_pkgs if p.startswith(STOCK_PREFIXES) and p.rsplit("/", 1)[-1] == name]
