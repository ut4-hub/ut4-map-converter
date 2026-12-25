#!/usr/bin/env python3
"""uvwarn_check.py -- Lightmass UV-warning regression check (pure Python; rebake.sh calls it after every bake).

  uvwarn_check.py counts  <Map>_lightmass.log  <out.tsv>      per-mesh warning counts of one bake
  uvwarn_check.py compare <reference.tsv> <new.tsv>           one line: "UV-REGRESSION none ..." or
                                                              "BAKE-CHECK FAIL UV-REGRESSION ..." (exit code 3)
The TSV: mesh package path, wrapping, overlapping (one row per mesh; lines of the log are counted exactly as
rebake.sh's "UV-WARNINGS wrapping= overlapping=" line counts them, so the totals agree with the record).
Lightmass warns once per COMPONENT, so one broken mesh used 129 times is 129 warnings.

A regression = a mesh that gained more than MESH_GAIN warnings (default 3; a mesh that is new in the list counts
from 0), or a map total that rose by more than TOTAL_PCT per cent (default 10) and by more than MESH_GAIN.
"<name>_N" (bake prep's normals clone) and "<name>" are the same mesh here: which of the two the components use can
change between two bakes.  The FAIL line starts with "BAKE-CHECK FAIL", which is what the workers and finish
scripts copy from <Map>_rebake.status into claims/<Map>/buildwarn; the client check then holds the map as pending.
FR-CWLv9d 2026-12-25: 2+17 -> 2+142 after an author-UV restore wrote overlapping lightmap channels, and the client
check passed it as ready.
"""
import sys, re, os

RX = re.compile(r"LightingResults: Warning: (\S+?)\.\S+ Object has (wrapping|overlapping) UVs")

def counts(log_text):
    c = {}
    for mm in RX.finditer(log_text):
        r = c.setdefault(mm.group(1), [0, 0]); r[0 if mm.group(2) == "wrapping" else 1] += 1
    return c

def write_tsv(c, path):
    tmp = path + ".tmp"
    with open(tmp, "w") as f:
        for k in sorted(c): f.write("%s\t%d\t%d\n" % (k, c[k][0], c[k][1]))
    os.replace(tmp, path)

def read_tsv(path):
    c = {}
    for l in open(path, encoding="utf-8", errors="replace"):
        p = l.rstrip("\n").split("\t")
        if len(p) >= 3 and p[1].isdigit() and p[2].isdigit(): c[p[0]] = [int(p[1]), int(p[2])]
    return c

def _base(c):
    """per mesh, clone and source counted as one: {package without a trailing _N: (total, display name)}"""
    b = {}
    for k, (w, o) in c.items():
        kk = k[:-2] if k.endswith("_N") else k
        t, name = b.get(kk, (0, None)); b[kk] = (t + w + o, name or k.rsplit("/", 1)[-1])
    return b

def compare(ref, new, mesh_gain=3, total_pct=10.0):
    """-> (regressed, line)"""
    r, n = _base(ref), _base(new)
    tr = sum(v[0] for v in r.values()); tn = sum(v[0] for v in n.values())
    gains = sorted(((n[k][0] - r.get(k, (0, None))[0], n[k][1]) for k in n if n[k][0] - r.get(k, (0, None))[0] > 0), reverse=True)
    big = [g for g in gains if g[0] > mesh_gain]
    total_up = tn - tr > mesh_gain and tn - tr > total_pct / 100.0 * tr
    tot = "total %d -> %d (%+d)" % (tr, tn, tn - tr)
    if not big and not total_up:
        return False, "UV-REGRESSION none: %s, no mesh gained more than %d" % (tot, mesh_gain)
    names = big if big else gains
    line = "BAKE-CHECK FAIL UV-REGRESSION %s: %s%s" % (tot, ", ".join("%s +%d" % (nm, g) for g, nm in names[:6]),
                                                        " and %d more meshes" % (len(names) - 6) if len(names) > 6 else "")
    return True, line

def main(a):
    if len(a) == 3 and a[0] == "counts":
        c = counts(open(a[1], encoding="utf-8", errors="replace").read()); write_tsv(c, a[2])
        print("UV-WARN-MESHES %d: %s" % (len(c), " ".join("%s=%d" % (k.rsplit("/", 1)[-1], sum(v)) for k, v in sorted(c.items(), key=lambda kv: -sum(kv[1]))[:8])))
        return 0
    if len(a) == 3 and a[0] == "compare":
        bad, line = compare(read_tsv(a[1]), read_tsv(a[2]), int(os.environ.get("MAPPORT_UVWARN_MESH_GAIN", "3")), float(os.environ.get("MAPPORT_UVWARN_TOTAL_PCT", "10")))
        print(line); return 3 if bad else 0
    sys.stderr.write(__doc__); return 2

if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
