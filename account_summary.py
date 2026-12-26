#!/usr/bin/env python3
"""account_summary.py <dir with <Map>-account.tsv> [--out file]  -- the converter's work list: the classes LOST over all maps, sorted by (number of maps x importance for play).
Importance: play = 3, looks = 1.  Report only."""
import collections, glob, os, sys
def main():
    d = sys.argv[1]; by = collections.defaultdict(lambda: {"maps": set(), "n": 0, "play": False, "sec": ""})
    for f in sorted(glob.glob(os.path.join(d, "*-account.tsv"))):
        for line in open(f, encoding="utf-8").read().splitlines()[1:]:
            p = line.split("\t")
            if len(p) < 9 or p[5] != "LOST" or p[1] not in ("objects", "components", "meshes", "scripts"): continue
            if p[2] == "StaticMesh references": continue
            b = by[(p[1], p[2])]; b["maps"].add(p[0]); b["play"] |= p[6] == "play"
            try: b["n"] += max(int(p[3] or 0) - int(p[4] or 0), 1)
            except ValueError: b["n"] += 1
    rows = sorted(by.items(), key=lambda kv: -(len(kv[1]["maps"]) * (3 if kv[1]["play"] else 1)))
    out = ["score\\tmaps\\tlost objects\\tplay or looks\\tsection\\tclass"]
    out = ["score\tmaps\tlost\tplay_or_looks\tsection\tclass"]
    for (sec, c), b in rows: out.append("%d\t%d\t%d\t%s\t%s\t%s" % (len(b["maps"]) * (3 if b["play"] else 1), len(b["maps"]), b["n"], "play" if b["play"] else "looks", sec, c))
    t = "\n".join(out) + "\n"
    if "--out" in sys.argv: open(sys.argv[sys.argv.index("--out") + 1], "w").write(t)
    else: sys.stdout.write(t)
if __name__ == "__main__": main()
