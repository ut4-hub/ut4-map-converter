#!/usr/bin/env python3
"""graphcmp.py run  OUT MAP OLD.pak NEW.pak [--image IMG] [--cpus 1]   4 runs of each pak, NO early stop, same variants, same host and image
   graphcmp.py report OUT                                              per map numbers, sums and a paired exact sign test (runs with a capture)
Only claims like 'the paths are complete' follow from a single map; 'bots play better' needs the group result of `report`."""
import argparse, json, math, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import headless as H


def run(a):
    os.makedirs(a.out, exist_ok=True)
    for tag, pak in (("old", a.old), ("new", a.new)):
        os.makedirs(os.path.join(a.out, "logs"), exist_ok=True)
        res = H.test_pak(pak, a.map, H.game_of(a.map), 600, os.path.join(a.out, "logs"), a.cpus, "3g", 128, 4, 2700, 30, tag, a.image, stop_early=False)
        json.dump({k: res.get(k) for k in ("map", "sha256", "verdict", "reason", "run_verdicts", "run_detail")}, open(os.path.join(a.out, "%s-%s.json" % (a.map, tag)), "w"), indent=1)


def sign_p(better, worse):
    """two-sided exact sign test, ties dropped"""
    n = better + worse
    if n == 0: return 1.0
    k = min(better, worse)
    return min(1.0, 2 * sum(math.comb(n, i) for i in range(k + 1)) / 2 ** n)


def report(a):
    rows = []; maps = sorted({f.rsplit("-", 1)[0] for f in os.listdir(a.out) if f.endswith("-old.json") or f.endswith("-new.json")})
    tot = {"old": [0, 0, 0, 0], "new": [0, 0, 0, 0]}
    print("%-26s %-28s %-28s" % ("map", "old: captures/runs-with-capture/stuck-runs/pass", "new: same"))
    better = worse = 0
    for m in maps:
        try: d = {t: json.load(open(os.path.join(a.out, "%s-%s.json" % (m, t)))) for t in ("old", "new")}
        except FileNotFoundError: continue
        s = {}
        for t in d:
            det = d[t]["run_detail"]
            s[t] = [sum(x["captures"] for x in det), sum(1 for x in det if x["captures"] > 0), sum(1 for x in det if x["verdict"] == "STUCK"), sum(1 for x in det if x["verdict"] == "PASS")]
            tot[t] = [p + q for p, q in zip(tot[t], s[t])]
        better += s["new"][1] > s["old"][1]; worse += s["new"][1] < s["old"][1]
        print("%-26s %-28s %-28s" % (m, "/".join(map(str, s["old"])), "/".join(map(str, s["new"]))))
    print("%-26s %-28s %-28s" % ("SUM", "/".join(map(str, tot["old"])), "/".join(map(str, tot["new"]))))
    print("maps with more capture runs after: %d, fewer: %d, equal: %d; two-sided exact sign test p = %.3f" % (
        better, worse, len(maps) - better - worse, sign_p(better, worse)))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sp = ap.add_subparsers(dest="sub", required=True)
    r = sp.add_parser("run"); r.add_argument("out"); r.add_argument("map"); r.add_argument("old"); r.add_argument("new")
    r.add_argument("--image", default=H.IMAGE); r.add_argument("--cpus", type=float, default=1)
    p = sp.add_parser("report"); p.add_argument("out")
    a = ap.parse_args(); {"run": run, "report": report}[a.sub](a)


if __name__ == "__main__":
    main()
