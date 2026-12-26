"""hull_resolve.py -- pure helpers (no unreal) for import_baked_collision leg B.

A source-pak dump file is named after the package path with '/' turned into '_' ("tidu_Lifted_ramp_array_01"
for /Game/tidu/Lifted/ramp_array_01).  That is ambiguous to reverse: asset and folder names contain underscores.
The package path is not stored in the dump (entries carry only Type/Name/Properties), so the name is resolved by
an EXACT match against the keys of the assets that exist in the tree: key(path) = path under /Game with '/' -> '_'.
More than one asset with the same key = unresolved (never guess)."""


def key_of(asset_path):
    p = str(asset_path).split(".")[0]
    if p.startswith("/Game/"):
        p = p[len("/Game/"):]
    return p.strip("/").replace("/", "_")


def build_index(asset_paths):
    """key -> sorted list of distinct asset paths (without the .Name suffix)."""
    idx = {}
    for ap in asset_paths:
        p = str(ap).split(".")[0]
        lst = idx.setdefault(key_of(p), [])
        if p not in lst:
            lst.append(p)
    return idx


def resolve(rel, idx):
    """-> (path, why).  path is None when unresolved; why is 'ok', 'none' or 'ambiguous:<a>|<b>'."""
    c = idx.get(rel) or []
    if len(c) == 1:
        return c[0], "ok"
    if not c:
        return None, "none"
    return None, "ambiguous:" + "|".join(sorted(c))
