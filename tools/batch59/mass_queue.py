#!/usr/bin/env python3
"""mass_queue.py <dir with one sub-dir per map holding <Map>.mapsrc-bundle.tar.gz> [--skip file]...
Prints the mass-pass build order for mapsrc-only maps as TSV: priority, type, map, bundle_mb.
Priority (user, 2026-12-25): 1 Blitz/Flag Run (FR), 2 CTF, 3 DM, 4 everything else.  Within a type: small bundles
first (they finish fast and prove the pass; the long tail of huge maps comes last).  --skip: files with one map name
per line (already built / claimed elsewhere)."""
import os, sys, re
args = sys.argv[1:]; root = args[0]; skip = set()
for i, a in enumerate(args):
    if a == "--skip": skip |= {l.strip() for l in open(args[i + 1]) if l.strip()}
def typ(name):
    p = re.split(r"[-_]", name, 1)[0].upper()
    if p in ("FR", "BLITZ"): return 1, "FR"
    if p in ("CTF", "DCTF", "ICTF"): return 2, "CTF"
    if p in ("DM", "DDM", "TDM"): return 3, "DM"
    return 4, p if len(p) <= 5 else "MISC"
rows = []
for m in sorted(os.listdir(root)):
    b = os.path.join(root, m, m + ".mapsrc-bundle.tar.gz")
    if m in skip or not os.path.isfile(b): continue
    pr, t = typ(m); rows.append((pr, os.path.getsize(b), t, m))
for pr, sz, t, m in sorted(rows): print("%d\t%s\t%s\t%.1f" % (pr, t, m, sz / 1048576))
