#!/usr/bin/env python3
"""dumper_names_check.py <extract/Map> [<reference extract/Map>]   (read-only)

Checks the same-short-name rule of the dumper (extractall): within one map every manifest "file" belongs to ONE package path
(before the rule two packages with the asset name M_Glass wrote /materials/M_Glass.json twice and the later one won), every file
named in the manifest exists, and a suffixed name is <Name>__<8 hex of sha1(package path)>.  With a reference extract (an earlier
dump of the same pak) it also says whether the two are byte-identical (they must be for a map without a clash) and lists the
files that differ.  Exit 0 = rule holds (and identical when a reference is given and the map has no clash), 1 = not."""
import os, sys, json, hashlib, re, collections

def manifest_problems(X):
    man = json.load(open(os.path.join(X, "manifest.json"), encoding="utf-8")); g = collections.defaultdict(set); out = []
    for e in man:
        if e.get("file") and e.get("path") and e.get("kind") in ("mesh", "texture", "material"): g[(e["kind"], e["file"])].add(e["path"])
        if e.get("file") and e.get("kind") != "missing" and not os.path.exists(os.path.join(X, e["file"])): out.append("file missing: %s" % e["file"])
    for (k, f), ps in sorted(g.items()):
        if len(ps) > 1: out.append("%s file %s holds %d package paths: %s" % (k, f, len(ps), sorted(ps)))
    for e in man:
        f = e.get("file") or ""; m = re.search(r"__([0-9a-f]{8})\.(json|png)$", f)
        if m and e.get("path") and e.get("kind") in ("mesh", "texture", "material") and hashlib.sha1(e["path"].encode()).hexdigest()[:8] != m.group(1):
            out.append("suffix of %s is not sha1(%s)" % (f, e["path"]))
    return out, sum(1 for e in man if re.search(r"__[0-9a-f]{8}\.(json|png)$", e.get("file") or ""))

def tree_diff(A, B):
    fa = {os.path.relpath(os.path.join(r, f), A) for r, _, fs in os.walk(A) for f in fs}
    fb = {os.path.relpath(os.path.join(r, f), B) for r, _, fs in os.walk(B) for f in fs}
    d = sorted(fa ^ fb)
    for f in sorted(fa & fb):
        if hashlib.sha256(open(os.path.join(A, f), "rb").read()).digest() != hashlib.sha256(open(os.path.join(B, f), "rb").read()).digest(): d.append(f)
    return d

if __name__ == "__main__":
    if len(sys.argv) < 2: print(__doc__); sys.exit(2)
    X = sys.argv[1].rstrip("/"); probs, nsuf = manifest_problems(X); rc = 1 if probs else 0
    print("%s: %d suffixed files, %d problems" % (os.path.basename(X), nsuf, len(probs)))
    for p in probs: print("  " + p)
    if len(sys.argv) > 2:
        d = tree_diff(sys.argv[2].rstrip("/"), X)
        print("vs reference: %s" % ("BYTE-IDENTICAL" if not d else "%d files differ: %s" % (len(d), d[:10])))
        if d and nsuf == 0: rc = 1
    sys.exit(rc)
