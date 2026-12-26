#!/usr/bin/env python3
"""fcoll_walk_judge.py <spec.json> <digest of the pak WITHOUT the copy step> <digest of the pak WITH it>

Spec = a volrisk walk spec (vr.sh / mk.py format) whose walks carry "expect": "into" (a walk at a placed stock mesh from "dist" uu in
front of its centre) or "control" (the walk away from the same start, over ground the path node proves is walkable).  Each walk's last
pose is read from the digest like walk_judge.py does (the entry i belongs to the i-th teleport) and projected on the walk direction:
  travel = (last - start) . unit(vec)
Verdicts per "into" walk, with its "control" (the next entry):
  INCONCLUSIVE  the control travelled less than CONTROL_MIN in either pak (the lane is not free: nothing is learned)
  OK            WITHOUT: travel >= dist + PASS_PAST (went through)   WITH: travel <= STOP_MAX (stopped in front)
  FAIL-WITHOUT  the old pak already stops (the step is not needed for this mesh)
  FAIL-WITH     the new pak still goes through (the step did nothing)
Last line: FCOLL-WALK OK|FAIL|INCONCLUSIVE.  Exit 0 only on OK."""
import json, math, re, sys
CONTROL_MIN, PASS_PAST, STOP_MAX = 300.0, 60.0, 120.0
def poses(dig, n):
    F = [int(x) for x in re.findall(r"(?m)^== frame (\d+) teleport", dig)] + [10 ** 9]
    P = [(int(m.group(1)), m.group(2)) for m in re.finditer(r"(?m)^\s+f(\d+)\s+pose=\(([^)?]*)\).*health=(?!NO-UTCharacter)", dig)]
    out = []
    for i in range(n):
        L = [tuple(float(v) for v in p.split()) for f, p in P if F[i] <= f < F[i + 1]] if i + 1 < len(F) else []
        out.append(L[-1] if L else None)
    return out
def vec(s):
    d = dict((k, float(v)) for k, v in (kv.split("=") for kv in s.split(",")))
    n = math.hypot(d.get("X", 0.0), d.get("Y", 0.0)) or 1.0
    return d.get("X", 0.0) / n, d.get("Y", 0.0) / n
def travel(e, last):
    if last is None: return None
    ux, uy = vec(e["vec"]); return (last[0] - e["p"][0]) * ux + (last[1] - e["p"][1]) * uy
def judge(spec, d_without, d_with):
    pw, pn = poses(d_without, len(spec)), poses(d_with, len(spec)); out = []; res = []
    for i, e in enumerate(spec):
        if e.get("expect") != "into": continue
        c = i + 1
        tw, tn, cw, cn = travel(e, pw[i]), travel(e, pn[i]), travel(spec[c], pw[c]) if c < len(spec) else None, travel(spec[c], pn[c]) if c < len(spec) else None
        if None in (tw, tn, cw, cn) or min(cw, cn) < CONTROL_MIN: v = "INCONCLUSIVE"
        elif tw < e["dist"] + PASS_PAST: v = "FAIL-WITHOUT"
        elif tn > STOP_MAX: v = "FAIL-WITH"
        else: v = "OK"
        res.append(v)
        out.append("%-13s %-60s without=%s with=%s control=%s/%s" % (v, e.get("l", "")[:60], *(("%.0f" % x if x is not None else "-") for x in (tw, tn, cw, cn))))
    tot = "FAIL" if any(r.startswith("FAIL") for r in res) else "INCONCLUSIVE" if (not res or "INCONCLUSIVE" in res) else "OK"
    return out, tot
if __name__ == "__main__":
    spec = json.load(open(sys.argv[1])); lines, tot = judge(spec, open(sys.argv[2], errors="replace").read(), open(sys.argv[3], errors="replace").read())
    print("\n".join(lines)); print("FCOLL-WALK %s" % tot); sys.exit(0 if tot == "OK" else 1)
