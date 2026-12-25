#!/usr/bin/env python3
"""cook_missing.py <cook log> <Content dir>: packages the cook called missing although their file is on disk.

COOK-MISSING-CHECK OK|FAIL n of m: the pak lacks n assets for a reason that is not the map's (a path cache that ignores case, a mount).
Packages that really have no file are the author's or stock references; the client check judges those.
"""
import sys, re, os
log, C = sys.argv[1:3]; t = open(log, encoding="utf-8", errors="replace").read()
gone = sorted(set(re.findall(r"dependency on package /Game/(\S+) which does not exist", t)))
bad = [g for g in gone if any(os.path.exists(os.path.join(C, g + e)) for e in (".uasset", ".umap"))]
print("COOK-MISSING-CHECK %s %d of %d packages called missing are on disk%s" % ("FAIL" if bad else "OK", len(bad), len(gone), ": " + " ".join(bad[:6]) if bad else ""))
