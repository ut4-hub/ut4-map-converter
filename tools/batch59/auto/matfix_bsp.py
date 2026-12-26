#!/usr/bin/env python3
"""matfix_bsp.py -- the share of a map's BSP surfaces that name a material which the content tree does not have, BEFORE the build (the build's own BSP-MATERIAL-CHECK,
rebuild_bsp_textured.py, measures the same thing afterwards: polys naming an author material that ended on the fallback / polys naming one).
2026-12-26: on the lent laptop the author's flat UT99 materials cannot be written into the (read-only) shared tree; CTF-Beatitude-UT99_metal-4 (100.0 percent), CTF-Gauntlet-UT99_metal-4
(100.0), CTF-CheckMate-Beta9 (100.0) ended with every named surface on the grey fallback.  A map above the limit is not for such a host.
  matfix_bsp.py share <mapsrc bundle .tar.gz> <tree list> [<base pak list>]      -> "<named polys> <missing polys> <percent>"
  tree list = one /Game/... package path per line (the host's content tree, no extension); base pak list = basepak-mac.list (Engine/ UnrealTournament/Content paths).
Library: share(bundle_path, present(pkg) -> bool) -> (named, missing)."""
import gzip, io, json, sys, tarfile

def share(bundle, present):
    with tarfile.open(bundle, "r:gz") as t:
        try:
            raw = t.extractfile("level/bsp.json.gz").read()
        except KeyError:
            return 0, 0
    objs = json.loads(gzip.decompress(raw)).get("objects") or []
    named = missing = 0
    for o in objs:
        if not str(o.get("class", "")).endswith(".Model"): continue
        d = o.get("data") or {}; surfs = d.get("Surfs") or []
        for nd in d.get("Nodes") or []:
            if (nd.get("NumVertices") or 0) < 3: continue
            i = nd.get("iSurf", -1)
            m = surfs[i].get("Material") if 0 <= i < len(surfs) else None
            a = (m or {}).get("$asset") if isinstance(m, dict) else None
            if not a: continue
            pkg = a.split(".")[0]
            if pkg.rsplit("/", 1)[-1] in ("WorldGridMaterial", "None"): continue
            named += 1
            if not present(pkg): missing += 1
    return named, missing

def present_fn(tree_list, base_list=None):
    tree = {l.strip() for l in open(tree_list) if l.strip()}
    base = set()
    if base_list and __import__("os").path.isfile(base_list):
        for l in open(base_list, errors="replace"):
            l = l.strip()
            for ext in (".uasset", ".umap"):
                if l.endswith(ext): l = l[:-len(ext)]; break
            else: continue
            base.add(l)
    def present(pkg):
        if pkg in tree: return True
        if pkg.startswith("/Game/"): return "UnrealTournament/Content/" + pkg[6:] in base
        if pkg.startswith("/Engine/"): return "Engine/Content/" + pkg[8:] in base
        return False
    return present

if __name__ == "__main__":
    if len(sys.argv) < 4 or sys.argv[1] != "share": print(__doc__); sys.exit(2)
    n, m = share(sys.argv[2], present_fn(sys.argv[3], sys.argv[4] if len(sys.argv) > 4 else None))
    print("%d %d %.1f" % (n, m, 100.0 * m / n if n else 0.0))
