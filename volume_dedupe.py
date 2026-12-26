"""Doubled volumes: which copies of one author volume are surplus.

FR-Megapheus-v01 had 22 PhysicsVolume / UTCustomPhysicsVolume twice (VOLUME-SET-CHECK expected 5+22, in level 49): the volume leg built them as Recon_Vol_<name>
and the T3D import made them again under <name>_0 (the import numbers its labels), so a test by exact name never saw the first copy.  Pure functions, no editor:
  base_name(label, names)  the author's name a level label stands for (Recon_Vol_ / RESTORED_ prefix and one _<digits> suffix removed, only where that gives a known name)
  surplus(items, names)    items = [(key, label, cls, centre, extent)]; the keys to destroy.  A copy that is not a Recon_Vol_ one goes when a Recon_Vol_ copy of the same
                           class stands for the same author name or has the same box; of copies with the same class and box (no Recon_Vol_ among them) all but the first go.
"""
import re

PREFIXES = ("Recon_Vol_", "RESTORED_REFL_", "RESTORED_")


def base_name(label, names):
    s = str(label)
    for p in PREFIXES:
        if s.startswith(p):
            s = s[len(p):]
            break
    if s in names:
        return s
    t = re.sub(r"_\d+$", "", s)
    return t if t in names else s


def _boxkey(cls, c, e, tol=10.0):
    return (cls,) + tuple(int(round(v / tol)) for v in tuple(c) + tuple(e))


def surplus(items, names, tol=10.0):
    names = set(names)
    recon_names = {}
    recon_boxes = {}
    for key, label, cls, c, e in items:
        if str(label).startswith("Recon_Vol_"):
            recon_names[(cls, base_name(label, names))] = key
            recon_boxes[_boxkey(cls, c, e, tol)] = key
    out = []
    seen = {}
    for key, label, cls, c, e in items:
        if str(label).startswith("Recon_Vol_"):
            continue
        bk = _boxkey(cls, c, e, tol)
        if (cls, base_name(label, names)) in recon_names or bk in recon_boxes:
            out.append(key)
        elif bk in seen:
            out.append(key)
        else:
            seen[bk] = key
    return out
