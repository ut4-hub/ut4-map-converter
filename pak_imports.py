#!/usr/bin/env python3
"""pak_imports.py <extracted pak dir> --base <basepak list of that system> [--max N]
The imports of a platform pak's OWN packages against the pak and the client's base pak (not against any other build): every /Game/ or /Engine/ package that a cooked .uasset/.umap of the pak imports must be in the pak or
in the base pak list of that system (lines like UnrealTournament/Content/X.uasset).  What is in neither is REALLY missing (the material or mesh would draw as the default / not at all).
Exit 0 = nothing missing; 1 = missing packages (one line each, then a count); 2 = nothing could be read; 3 = checker unsure (a 'missing' package is in the pak under another folder).
<extracted pak dir> is the output of UnrealPak <pak> -Extract <ABSOLUTE dir> (it holds Engine/ and UnrealTournament/).  Plugin roots (/Foo/...) are counted, not judged."""
import argparse, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import cooked_pkg
def check(root, base, reader=None):
    """-> (packages read, unreadable, {stem: imported by}, [(missing stem, imported by)], plugin-root imports); base = set of lower-case list lines"""
    reader = reader or cooked_pkg.read
    have = set(); pk = []
    for r, _, fs in os.walk(root):
        for f in fs:
            rel = os.path.relpath(os.path.join(r, f), root).replace(os.sep, "/").lower()
            if rel.startswith("content/"): rel = "unrealtournament/" + rel  # a pak mounted at ../../../UnrealTournament/ extracts as Content/...
            have.add(rel)
            if f.endswith((".uasset", ".umap")): pk.append(os.path.join(r, f))
    refs = {}; nread = nfail = nroot = 0
    for p in pk:
        try: imps = reader(p)["imports"]
        except Exception: nfail += 1; continue
        nread += 1
        for i in imps:
            if not i.startswith("/") or i.startswith("/Script/"): continue
            if i.startswith("/Game/"): stem = "unrealtournament/content/" + i[6:].lower()
            elif i.startswith("/Engine/"): stem = "engine/content/" + i[8:].lower()
            else: nroot += 1; continue
            refs.setdefault(stem, os.path.relpath(p, root))
    missing = [(s, by) for s, by in sorted(refs.items()) if not any((s + e) in have or (s + e) in base for e in (".uasset", ".umap"))]
    # control: a "missing" package whose file name IS in the pak under another folder means the checker mis-reads the pak's layout (mount point), not that it is missing
    names = {h.rsplit("/", 1)[-1] for h in have}
    shifted = [m for m in missing if any((m[0].rsplit("/", 1)[-1] + e) in names for e in (".uasset", ".umap"))]
    check.shifted = len(shifted)
    return nread, nfail, refs, missing, nroot
if __name__ == "__main__":
    a = argparse.ArgumentParser(); a.add_argument("root"); a.add_argument("--base", required=True); a.add_argument("--max", type=int, default=40); o = a.parse_args()
    base = {l.strip().lower() for l in open(o.base) if l.strip()}
    nread, nfail, refs, missing, nroot = check(o.root, base)
    print("read %d packages (%d unreadable), %d distinct /Game and /Engine imports, %d plugin-root imports not judged" % (nread, nfail, len(refs), nroot))
    if nread == 0: print("NOTHING READ"); sys.exit(2)
    if check.shifted:
        print("UNSURE: %d of the %d 'missing' packages are in the pak under another folder; the checker misreads this pak's layout, nothing judged" % (check.shifted, len(missing))); sys.exit(3)
    for stem, by in missing[:o.max]: print("MISSING %s   (imported by %s)" % (stem, by))
    print("REALLY MISSING: %d of %d imported packages are in neither the pak nor the base list" % (len(missing), len(refs)))
    sys.exit(1 if missing else 0)
