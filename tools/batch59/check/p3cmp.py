#!/usr/bin/env python3
"""p3cmp.py <result A> <result B> [--tol 5]    compare two drop / walk results (the <kind>_<run>.res files of p3run.sh, same pak, two hosts).

Agreement means: the same KillZ, the same VOLUME-CLIENT line, the same WALK-CHECK line, and for every drop sample / walk step the same alive-or-dead state, the same movement
mode, the same physics volume and last game volume names, the same label, samples matched by section and rank (not by frame number), and end positions within --tol uu (default 5) on each axis.  Movers (lifts, doors, jump pads in motion)
are NOT excepted by the program: a position difference on a mover shows up as a difference with its numbers, the reader decides.  The header line (time, run id, host) is ignored; a KillZ / VOLUME-CLIENT / WALK-CHECK line that only one result has (the old walk results have none) is not compared.
AFTER A DEATH the pawn respawns at a randomly chosen player start: samples of a drop point after the first dead sample, and the "last alive" position of a step that DIED, are not measured
points and are LEFT OUT of the comparison (printed as "not compared: ..." lines); the death itself (same sample, same step, same label) is compared.  That is a definition, not a wider tolerance.
A sample without a pose line (cut out of the log) on either side is a difference, not a pass: repeat the run.
Exit 0 = agree, 1 = differ (every difference printed), 2 = usage."""
import re, sys

POSE = re.compile(r"pose=\((-?[\d.]+) (-?[\d.]+) (-?[\d.]+)\)")
LAST = re.compile(r"last alive at (-?[\d.]+) (-?[\d.]+) (-?[\d.]+)")


def parse(path):
    d = {"incomplete": None, "killz": None, "vol": None, "check": None, "samples": [], "steps": []}; sec = None
    for l in open(path, errors="replace").read().split("\n"):
        if l.startswith("== "): continue
        if l.startswith("INCOMPLETE"): d["incomplete"] = l.strip(); continue
        if l.startswith("KillZ = "): d["killz"] = l.strip()
        elif l.startswith("VOLUME-CLIENT"): d["vol"] = l.strip()
        elif l.startswith("WALK-CHECK"): d["check"] = l.strip()
        elif l.startswith("-- "): sec = l[3:].strip()
        elif "pose=" in l and re.match(r"\s+f\d+", l):
            m = POSE.search(l); f = re.match(r"\s+f(\d+)", l).group(1)
            hp = re.search(r"health=(\S+)", l); alive = bool(hp) and "NO-UTCharacter" not in hp.group(1) and not re.search(r"=-\d", hp.group(1)) and not re.search(r"=0(\.0*)?$", hp.group(1))
            d["samples"].append({"sec": sec, "f": f, "pos": tuple(float(v) for v in m.groups()) if m else None, "alive": alive, "move": (re.search(r"move=(\S+)", l) or [0, ""])[1],
                                 "pv": (re.search(r"capsulePhysVol=(\S+)", l) or [0, ""])[1], "gv": (re.search(r"lastGameVol=(\S+)", l) or [0, ""])[1]})
        elif re.match(r"(alive|DIED|FELL|BASE|NORUN)\b", l):
            m = LAST.search(l); d["steps"].append({"st": l.split()[0], "label": re.sub(r"\s+from \[.*", "", l[6:]).strip(), "pos": tuple(float(v) for v in m.groups()) if m else None})
    return d


def near(a, b, tol):
    return (a is None and b is None) or (a is not None and b is not None and all(abs(x - y) <= tol for x, y in zip(a, b)))


NOTES = []


def compare(A, B, tol=5.0):
    a, b = parse(A), parse(B); out = []; del NOTES[:]
    for r_, v_ in (("A", a["incomplete"]), ("B", b["incomplete"])):
        if v_: out.append("result %s is INCOMPLETE (%s): REPEAT the run" % (r_, v_[:80]))
    for k in ("killz", "vol", "check"):
        if a[k] is not None and b[k] is not None and a[k] != b[k]: out.append("%s differs: %r vs %r" % (k, a[k], b[k]))
    if len(a["samples"]) != len(b["samples"]): out.append("sample count %d vs %d" % (len(a["samples"]), len(b["samples"])))
    rk = {}; died = {}; skipped = {}
    for x, y in zip(a["samples"], b["samples"]):
        n = rk[x["sec"]] = rk.get(x["sec"], 0) + 1                      # frame numbers differ between a drop run and a looks-and-drops run: samples are matched by section and rank
        w = "%s #%d" % (x["sec"], n)
        if x["sec"] != y["sec"]: out.append("sample order differs at %s / %s" % (w, y["sec"])); break
        if x["alive"] != y["alive"]: out.append("%s: alive %s vs %s" % (w, x["alive"], y["alive"]))
        if x["sec"] in died:
            skipped[x["sec"]] = skipped.get(x["sec"], 0) + 1; continue          # after the death: the respawn is a random player start
        for k in ("move", "pv", "gv"):
            if x[k] != y[k] and not (k == "move" and (x[k].startswith(y[k]) or y[k].startswith(x[k]))): out.append("%s: %s %s vs %s" % (w, k, x[k], y[k]))
        if x["pos"] is None or y["pos"] is None: out.append("%s: no pose line on one side (%s vs %s): the log lost it, REPEAT the run" % (w, x["pos"], y["pos"]))
        elif not near(x["pos"], y["pos"], tol): out.append("%s: position %s vs %s" % (w, x["pos"], y["pos"]))
        if not x["alive"] or not y["alive"]: died[x["sec"]] = n
    for sec, c in skipped.items(): NOTES.append("not compared: %d sample(s) of %s after its death (random respawn)" % (c, sec))
    if len(a["steps"]) != len(b["steps"]): out.append("step count %d vs %d" % (len(a["steps"]), len(b["steps"])))
    for x, y in zip(a["steps"], b["steps"]):
        if x["st"] != y["st"] or x["label"] != y["label"]: out.append("step %s: %s vs %s" % (x["label"], x["st"], y["st"]))
        elif x["st"] == "DIED": NOTES.append("not compared: last alive position of the DIED step %s (the pawn respawned at a random start)" % x["label"])
        elif not near(x["pos"], y["pos"], tol): out.append("step %s: last alive %s vs %s" % (x["label"], x["pos"], y["pos"]))
    return out


if __name__ == "__main__":
    args = [v for v in sys.argv[1:]]; tol = 5.0
    if "--tol" in args: i = args.index("--tol"); tol = float(args[i + 1]); del args[i:i + 2]
    if len(args) != 2: print(__doc__.split("\n")[0]); sys.exit(2)
    d = compare(args[0], args[1], tol)
    print("\n".join(d) if d else "AGREE (tolerance %g uu)" % tol); print("\n".join("note: " + n for n in NOTES)) if NOTES else None; sys.exit(1 if d else 0)
