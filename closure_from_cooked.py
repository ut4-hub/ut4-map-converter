#!/usr/bin/env python3
"""closure_from_cooked.py <closure.txt> <cooked root>   (rewrites closure.txt in place)

Second opinion on the dependency closure, taken from the COOKED packages
themselves.  The asset-registry walk (deps_closure.py) can miss packages (seen
on 5.9: /Engine/EngineSky/BP_Sky_Sphere's colour curves were not listed, the
client then logged "a dependent package ... was not available").  Every cooked
package header carries the names of the packages it imports, so: scan each
closure package's cooked .uasset/.umap for /Game/... and /Engine/... names,
add those that exist in the cooked tree, repeat until nothing is added.
Pure python; over-inclusion is harmless (the pak step drops what the base ships).
"""
import os, re, sys
closure_f, root = sys.argv[1], sys.argv[2]
RX = re.compile(rb"/(?:Game|Engine)/[A-Za-z0-9_\-./]+")
def rel(pkg):
    return ("UnrealTournament/Content/" + pkg[6:]) if pkg.startswith("/Game/") else ("Engine/Content/" + pkg[8:])
def cooked(pkg):
    for ext in (".uasset", ".umap"):
        p = os.path.join(root, rel(pkg) + ext)
        if os.path.isfile(p): return p
    return None
# A package name that ends in _<number> (SM_PipeSimple_1) sits in the cooked name table as the base name plus a
# number, so the text scan only sees "SM_PipeSimple".  Take every cooked sibling <name>_<digits> as well.
_dirs = {}
def numbered(pkg):
    d, base = pkg.rsplit("/", 1)
    if d not in _dirs:
        try: _dirs[d] = {os.path.splitext(f)[0] for f in os.listdir(os.path.join(root, rel(d + "/x"))[:-2]) if f.endswith((".uasset", ".umap"))}
        except OSError: _dirs[d] = set()
    return [d + "/" + n for n in _dirs[d] if n.startswith(base + "_") and n[len(base) + 1:].isdigit()]
seen = [l.strip() for l in open(closure_f) if l.strip()]
have = set(seen); frontier = list(seen); added = []
while frontier:
    pkg = frontier.pop()
    p = cooked(pkg)
    if not p: continue
    try: data = open(p, "rb").read()
    except OSError: continue
    for m in set(RX.findall(data)):
        name = m.decode("ascii", "replace").split(".")[0].rstrip("/")
        if name.startswith("/Engine/EditorResources") or "/" not in name[1:]: continue
        for cand in [name] + numbered(name):
            if cand not in have and cooked(cand):
                have.add(cand); added.append(cand); frontier.append(cand)
if added:
    with open(closure_f, "w") as f:
        for p in sorted(have): f.write(p + "\n")
print("closure_from_cooked: +%d packages (total %d)%s" % (len(added), len(have), (" e.g. " + ", ".join(sorted(added)[:4])) if added else ""))
