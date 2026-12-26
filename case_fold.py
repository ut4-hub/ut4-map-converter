#!/usr/bin/env python3
"""case_fold.py - two folders that differ only in case (Maps/P4V and Maps/p4v, Textures and textures) in one Content tree.
The cooker's file layer ignores case: the newer sibling shadows the older, and every package that exists only under the shadowed spelling
'does not exist' for the cook although its file is on disk (FR-Emberstorm 2026-12-26: SM_GlassWindow_N, Castle_Wall, Neutral_Wall, Amphi+Light under
P4V after FR-Villa's import created p4v; FR-RiverCity, FR-Garden, FR-Hill likewise; FR-LavaGiant / FR-Morbias_Gothic earlier with Textures/textures).
  fold(content, pkg)        -> pkg with every folder part in the spelling that already exists in the tree (import steps use it, so no second spelling is born)
  twins(content, pkgs=None) -> [(parent, [spelling, spelling...])] of case twins; with a package list only those on the path of a listed package
  python3 case_fold.py --sums <SHA256SUMS>  -> the same for a hand-off's file list (Mac / Windows cook, exit 15)
  python3 case_fold.py <Content dir> [closure list]  -> one line CASE-FOLD-CHECK OK|FAIL ..., exit 0 / 15 (rebake.sh refuses before the cook)
"""
import os, sys

def _entries(d):
    try: return [n for n in os.listdir(d) if os.path.isdir(os.path.join(d, n))]
    except OSError: return []

def _size(p):
    n = 0
    for _r, _d, f in _walk(p): n += len(f)
    return n

_walk = os.walk                       # the regress case swaps these three for a virtual tree (a Mac's disk cannot hold both spellings)

def _pick(d, names):
    """the established spelling: most files under it, then the sorted first (deterministic)"""
    return sorted(names, key=lambda n: (-_size(os.path.join(d, n)), n))[0]

def fold(content, pkg):
    """'/Game/RestrictedAssets/Maps/p4v/X/Y' -> the same with the folder spellings that exist under <content>; the asset name (last part) is never changed"""
    if not pkg.startswith("/Game/"): return pkg
    parts = pkg[len("/Game/"):].split("/"); out = []; d = content
    for i, p in enumerate(parts):
        if i == len(parts) - 1: out.append(p); break
        names = [n for n in _entries(d) if n.lower() == p.lower()]
        if p in names: use = p if len(names) == 1 else _pick(d, names)
        elif names: use = _pick(d, names)
        else: use = p
        out.append(use); d = os.path.join(d, use)
    return "/Game/" + "/".join(out)

def twins(content, pkgs=None):
    found = []
    if pkgs is None:
        for r, dirs, _f in _walk(content):
            by = {}
            for n in dirs: by.setdefault(n.lower(), []).append(n)
            for names in by.values():
                if len(names) > 1: found.append((os.path.relpath(r, content), sorted(names)))
        return found
    seen = set()
    for pk in pkgs:
        if not pk.startswith("/Game/"): continue
        parts = pk[len("/Game/"):].split("/")[:-1]; d = content
        for p in parts:
            names = [n for n in _entries(d) if n.lower() == p.lower()]
            if len(names) > 1 and (d, p.lower()) not in seen:
                seen.add((d, p.lower())); found.append((os.path.relpath(d, content), sorted(names)))
            d = os.path.join(d, p)
    return found

def verdict(content, closure=None):
    """(ok, text): the first line is the verdict on the closure's paths; a pair elsewhere in the tree is a second line CASE-FOLD-WARN (never stops: the closure can lack exactly
    the packages that were shadowed)"""
    pk = None
    if closure and os.path.exists(closure): pk = [l.strip() for l in open(closure, encoding="utf-8", errors="replace") if l.strip()]
    t = twins(content, pk)
    scope = "on the path of %d packages" % len(pk) if pk is not None else "anywhere in the tree"
    warn = ""
    if pk is not None:
        used = {(r, tuple(n)) for r, n in t}; other = [(r, n) for r, n in twins(content) if (r, tuple(n)) not in used]
        if other: warn = "\nCASE-FOLD-WARN %d more folder pair(s) elsewhere in the tree: %s" % (len(other), "; ".join("%s/{%s}" % (r if r != "." else "", ",".join(n)) for r, n in other[:6]))
    if not t: return True, "CASE-FOLD-CHECK OK no folders that differ only in case %s%s" % (scope, warn)
    return False, "CASE-FOLD-CHECK FAIL %d folder(s) exist in two spellings %s: %s (the cook sees one of them: packages under the other 'do not exist'; merge them first)" % (
        len(t), scope, "; ".join("%s/{%s}" % (r if r != "." else "", ",".join(n)) for r, n in t[:6])) + warn

def sums_twins(text):
    """twins among the folders named by the lines of a hand-off's SHA256SUMS ('<64 hex>  Content/<dir>/<file>'): the Mac and the Windows cook copy the hand-off
    onto a disk that ignores case, where both spellings would be merged into one; the Linux build hosts keep them apart."""
    by = {}
    for l in text.splitlines():
        if len(l) > 66 and l[64:66] == "  " and l[66:].startswith("Content/"):
            parts = l[66:].split("/")[:-1]
            for i in range(1, len(parts) + 1): by.setdefault(("/".join(p.lower() for p in parts[:i - 1]), parts[i - 1].lower()), set()).add("/".join(parts[:i]))
    tw = {k for k, v in by.items() if len(v) > 1}
    # only the topmost twin: below Maps/{P4V,p4v} every sub-folder is a twin too
    return sorted(sorted(v) for k, v in by.items() if len(v) > 1 and not any((k[0] == t[0] + "/" + t[1] or k[0].startswith(t[0] + "/" + t[1] + "/")) for t in tw if t != k))

if __name__ == "__main__":
    if len(sys.argv) > 2 and sys.argv[1] == "--sums":
        t = sums_twins(open(sys.argv[2], encoding="utf-8", errors="replace").read())
        if t: print("CASE-FOLD-CHECK FAIL %d folder(s) of the hand-off exist in two spellings: %s" % (len(t), "; ".join(" | ".join(x) for x in t[:6]))); sys.exit(15)
        print("CASE-FOLD-CHECK OK the hand-off names no folders that differ only in case"); sys.exit(0)
    ok, line = verdict(sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else None)
    print(line); sys.exit(0 if ok else 15)
