"""Doubled volumes: which copies of one author volume are surplus.

FR-Megapheus-v01 had 22 PhysicsVolume / UTCustomPhysicsVolume twice (VOLUME-SET-CHECK expected 5+22, in level 49): the volume leg built them as Recon_Vol_<name>
and the T3D import made them again under <name>_0 (the import numbers its labels), so a test by exact name never saw the first copy.  Pure functions, no editor.
The AUTHOR'S DATA decides how many copies may stay:
  author = [(name, cls, centre or None, half-extent or None)]   level = [(key, label, cls, centre, half-extent)]
  base_name(label, names)   the author's name a level label stands for (Recon_Vol_ / RESTORED_ prefix and one _<digits> suffix removed, only where that gives a known name)
  surplus(level, author)    keys to destroy: a copy goes only when its author name (of the same class) is already represented by another actor in the level (our Recon_Vol_
                            copy stays, else the first); an actor that stands for no author name goes only by box, and only down to the number of author volumes of that class
                            and box; an author name that is not represented otherwise stays, whatever its box (two author volumes with one box both stay)
  counts(level, author)     per class: (in the level, in the author's data), for the check after the removal: any difference is a FAIL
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


def surplus(level, author, tol=10.0):
    names = {}
    for a in author:
        names[(a[1], a[0])] = a
    plain = set(n for (_c, n) in names)
    assigned = {}      # (cls, author name) -> [keys]
    loose = []         # actors with no author name
    for key, label, cls, c, e in level:
        bn = base_name(label, plain)
        if (cls, bn) in names:
            assigned.setdefault((cls, bn), []).append((key, label, c, e))
        else:
            loose.append((key, label, cls, c, e))
    out = []
    used = {}          # (cls, boxkey) -> number of kept actors that stand for an author volume there
    for (cls, n), lst in assigned.items():
        lst.sort(key=lambda t: (not str(t[1]).startswith("Recon_Vol_"),))   # ours first, then the original order (stable)
        out += [t[0] for t in lst[1:]]
        a = names[(cls, n)]
        if a[2] is not None and a[3] is not None:
            used[_boxkey(cls, a[2], a[3], tol)] = used.get(_boxkey(cls, a[2], a[3], tol), 0) + 1
    allowed = {}
    for (cls, n), a in names.items():
        if a[2] is not None and a[3] is not None:
            k = _boxkey(cls, a[2], a[3], tol); allowed[k] = allowed.get(k, 0) + 1
    seen = {}
    for key, label, cls, c, e in loose:
        k = _boxkey(cls, c, e, tol)
        room = allowed.get(k, 0) - used.get(k, 0) - seen.get(k, 0)
        if room > 0:
            seen[k] = seen.get(k, 0) + 1
        elif k in allowed:
            out.append(key)
        # a loose actor whose box is no author box is not ours to judge: it stays
    return out


def counts(level, author):
    r = {}
    for _k, _l, cls, _c, _e in level:
        r.setdefault(cls, [0, 0])[0] += 1
    for a in author:
        r.setdefault(a[1], [0, 0])[1] += 1
    return r
