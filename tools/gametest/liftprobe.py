#!/usr/bin/env python3
"""liftprobe.py PAK MAP [--bots 10] [--secs 300] [--runs 2] [--image IMG] --out DIR
Plays the map with many bots and samples pawn positions every few game seconds; reports per lift: rides seen (a pawn climbing at the lift),
bots near but no rise, or no bot near.  This is evidence from a match, not a test of the lift: 'no evidence' proves nothing."""
import argparse, json, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import headless as H, analysis as A


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("pak"); ap.add_argument("map"); ap.add_argument("--bots", type=int, default=10); ap.add_argument("--secs", type=int, default=300)
    ap.add_argument("--runs", type=int, default=2); ap.add_argument("--image", default=H.IMAGE); ap.add_argument("--out", required=True)
    a = ap.parse_args(); os.makedirs(a.out, exist_ok=True); H.PROBE = True
    agg = {}
    for i in range(a.runs):
        log = os.path.join(a.out, "%s-probe-%d.log" % (a.map, i + 1))
        H.run_container("ut4hl-probe-%s-%d" % (a.map, i + 1), a.pak, a.map, H.game_of(a.map), a.secs, 1, "3g", 128, log, 900, fps=30, image=a.image,
                        bots=a.bots, start_frame=60 + 45 * i)
        p = A.parse(open(log, errors="replace"))
        for k, v in A.lift_rides(p).items():
            d = agg.setdefault(k, dict(rides=0, near_pawns=0, pos=[int(c) for c in p["lifts"][k]]))
            d["rides"] += v["rides"]; d["near_pawns"] = max(d["near_pawns"], v["near_pawns"])
    for k, d in sorted(agg.items()):
        d["evidence"] = "ride seen" if d["rides"] else ("bots near, no rise" if d["near_pawns"] else "no bot near")
        print("%s %s %s" % (a.map, k.split("_")[-1], json.dumps(d)))


if __name__ == "__main__":
    main()
