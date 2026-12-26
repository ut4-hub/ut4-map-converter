#!/usr/bin/env python3
"""Unit test of tools/batch59/regress/fcoll/fcoll_walk_judge.py on synthetic digests in the format of the volrisk digests."""
import json, os, sys
HERE = os.path.dirname(os.path.abspath(__file__)); D = os.path.join(HERE, "tools", "batch59", "regress", "fcoll"); sys.path.insert(0, D)
import fcoll_walk_judge as J
fails = []
def ok(c, w):
    print(("ok   " if c else "FAIL ") + w)
    if not c: fails.append(w)
spec = json.load(open(os.path.join(D, "FR-DormantCoast-box1.json"))) + json.load(open(os.path.join(D, "FR-DormantCoast-box2.json")))[1:]   # the two runs as one list
def dig(travels):
    """travels: per non-warm entry the distance travelled along its vec; None = no pawn"""
    s = "== frame 1800 teleport warm\n-- warm\n   f1830  pose=(0 0 0) health=P_C_1=100 move=MOVE_Walking\n"
    f = 2000
    for e, t in zip(spec[1:], travels):
        ux, uy = J.vec(e["vec"]); s += "== frame %d teleport BugItGo\n-- walk\n" % f
        if t is not None: s += "   f%d  pose=(%.0f %.0f %.0f) health=P_C_1=100 move=MOVE_Walking\n" % (f + 150, e["p"][0] + ux * t, e["p"][1] + uy * t, e["p"][2])
        f += 200
    return s
good_without = dig([400, 700, 400, 700]); good_with = dig([50, 700, 60, 700])
l, t = J.judge(spec, good_without, good_with); ok(t == "OK" and all(x.startswith("OK") for x in l), "through without, stopped with, controls free: OK")
l, t = J.judge(spec, good_with, good_with); ok(t == "FAIL" and l[0].startswith("FAIL-WITHOUT"), "the old pak already stops: FAIL-WITHOUT")
l, t = J.judge(spec, good_without, good_without); ok(t == "FAIL" and l[0].startswith("FAIL-WITH "), "the new pak still goes through: FAIL-WITH")
l, t = J.judge(spec, dig([400, 100, 400, 700]), dig([50, 700, 60, 700])); ok(l[0].startswith("INCONCLUSIVE") and l[1].startswith("OK"), "a blocked control lane: that pair is INCONCLUSIVE, the other still judged")
l, t = J.judge(spec, dig([None, 700, 400, 700]), good_with); ok(l[0].startswith("INCONCLUSIVE"), "no pawn sampled: INCONCLUSIVE")
print("%d failed" % len(fails)); sys.exit(1 if fails else 0)
