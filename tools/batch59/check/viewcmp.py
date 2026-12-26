#!/usr/bin/env python3
"""viewcmp.py <run dir A> <run dir B> [--label-a X --label-b Y]    compare two ut4view.sh runs of the same map and pak (run dir = <out>/<run id>/<Map>)

Prints: verdict, map loaded, missing packages, unbuilt lights, per shot the mean absolute pixel difference (0-255 scale), the share of pixels that differ by more than 24,
and the mean luma of both; the frame statistics of the CSV profile of each run (FrameTime / GameThread / RenderThread / GPU, mean and p95, avg fps).
Pure Python (analyze.py beside this file decodes the PNGs; slow for 1920x1080, about 2 s per shot).  Exit 0 always: the numbers are the result."""
import glob, json, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import analyze


def load(d):
    j = json.load(open(os.path.join(d, "index.json")))
    log = os.path.join(d, "stdout.log"); t = open(log, errors="replace").read() if os.path.exists(log) else ""
    csv = sorted(glob.glob(os.path.join(d, "saved", "Profiling", "CSV", "*.csv")))
    return j, t, (csv[-1] if csv else None)


def diff(pa, pb, step=3):
    wa, ha, ca, ra = analyze.read_png(pa); wb, hb, cb, rb = analyze.read_png(pb)
    if (wa, ha, ca) != (wb, hb, cb):
        return None
    n = s = big = 0; la = lb = 0
    for y in range(0, ha, step):
        a, b = ra[y], rb[y]
        for x in range(0, wa * ca, ca * step):
            d = (abs(a[x] - b[x]) + abs(a[x + 1] - b[x + 1]) + abs(a[x + 2] - b[x + 2])) / 3.0
            s += d; n += 1; big += d > 24
            la += (a[x] + a[x + 1] + a[x + 2]) / 3.0; lb += (b[x] + b[x + 1] + b[x + 2]) / 3.0
    return s / n, big / n, la / n, lb / n


def main(a):
    if len(a) < 2:
        print(__doc__.split("\n")[0]); return 2
    A, B = a[0], a[1]; la = lb = None
    for i, v in enumerate(a):
        if v == "--label-a": la = a[i + 1]
        if v == "--label-b": lb = a[i + 1]
    la, lb = la or "A", lb or "B"
    (ja, ta, ca), (jb, tb, cb) = load(A), load(B)
    for lab, j, t in ((la, ja, ta), (lb, jb, tb)):
        print("%s: verdict=%s loaded=%s crashed=%s shots=%d missing_pkgs=%d unbuilt=%s" % (lab, j.get("verdict"), j.get("map_loaded"), j.get("crashed"), len(j.get("viewpoints", [])),
              sum(1 for l in t.split("\n") if "a dependent package" in l), (t.rsplit("Primitives with unbuilt interactions:", 1) + [""])[-1].split("\n")[0].strip() or "NA"))
    print("shot                          meanabs  >24    luma %s  luma %s" % (la, lb))
    for va, vb in zip(ja.get("viewpoints", []), jb.get("viewpoints", [])):
        d = diff(os.path.join(A, va["file"]), os.path.join(B, vb["file"]))
        print("%-28s  %s" % (va["name"][:28], "size differs" if d is None else "%7.2f  %5.3f  %7.1f  %7.1f" % d))
    for lab, c in ((la, ca), (lb, cb)):
        print("%s frame stats: %s" % (lab, json.dumps(analyze.frame_stats(c)) if c else "no CSV in saved/Profiling/CSV"))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
