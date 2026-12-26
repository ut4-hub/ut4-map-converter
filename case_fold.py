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
import os, sys, time

def no_links(names, target):
    """a link to its own other spelling (maps -> Maps) is no second folder: both names show the same files, nothing is hidden (FR-FudgeFactory 2026-12-26)"""
    return [n for n in names if not (target(n) and target(n).rstrip("/") != n and target(n).rstrip("/").lower() == n.lower() and target(n).rstrip("/") in names)]

def _target(d):
    def f(n):
        try: return os.readlink(os.path.join(d, n))
        except OSError: return None
    return f

def _entries(d):
    try: return no_links([n for n in os.listdir(d) if os.path.isdir(os.path.join(d, n))], _target(d))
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

def asset_file(content, pkg, ext=".uasset"):
    """the file of a package path as it lies in the tree: the folder spellings that exist (the dump says Maps/p4v, the tree has Maps/P4V: FR-Villa 2026-12-26, four materials 'no asset'
    although the fix step had written them)"""
    return os.path.join(content, fold(content, pkg)[len("/Game/"):] + ext) if str(pkg).startswith("/Game/") else os.path.join(content, str(pkg).lstrip("/") + ext)


def twins(content, pkgs=None):
    found = []
    if pkgs is None:
        for r, dirs, _f in _walk(content):
            by = {}
            for n in no_links(dirs, _target(r)): by.setdefault(n.lower(), []).append(n)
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

def drop_empty(content, tw, min_age=60):
    """an EMPTY twin (no file anywhere below) beside a folder with files is removed with rmdir only, never with files in it -> [removed paths]"""
    gone = []
    for r, names in tw:
        base = os.path.normpath(os.path.join(content, r)); size = {n: _size(os.path.join(base, n)) for n in names}
        if not any(size.values()): continue
        for n in [n for n in names if size[n] == 0]:
            top = os.path.join(base, n)
            try:
                wait = min_age - (time.time() - os.path.getmtime(top))       # an import that has just made the folder gets the time to write its first file
                if wait > 0: time.sleep(min(wait, min_age))
                for d, _s, _f in os.walk(top, topdown=False): os.rmdir(d)
                gone.append(os.path.relpath(top, content))
            except OSError: pass                                             # not empty any more: it stays a twin and the check names it
    return gone

def verdict(content, closure=None):
    pk = None
    if closure and os.path.exists(closure): pk = [l.strip() for l in open(closure, encoding="utf-8", errors="replace") if l.strip()]
    t = twins(content, pk)
    scope = "on the path of %d packages" % len(pk) if pk is not None else "anywhere in the tree"
    if not t: return True, "CASE-FOLD-CHECK OK no folders that differ only in case %s" % scope
    return False, "CASE-FOLD-CHECK FAIL %d folder(s) exist in two spellings %s: %s (the cook sees one of them: packages under the other 'do not exist'; merge them first)" % (
        len(t), scope, "; ".join("%s/{%s}" % (r if r != "." else "", ",".join(n)) for r, n in t[:6]))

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
    if not ok:
        pk = [l.strip() for l in open(sys.argv[2], encoding="utf-8", errors="replace") if l.strip()] if len(sys.argv) > 2 and os.path.exists(sys.argv[2]) else None
        gone = drop_empty(sys.argv[1], twins(sys.argv[1], pk))
        if gone: ok, line = verdict(sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else None); line += "; empty twin removed: " + ", ".join(gone)
    print(line); sys.exit(0 if ok else 15)
