#!/usr/bin/env python3
"""walk_judge.py <spec.json> <digest>: one line per walk/drop of a volrisk spec: alive or DIED, with the first and last pose.
NOTJ: a step whose death is the author's team-safe volume (-875 within 10 frames) or a respawn more than 5000 uu away is not judged: WALK-CHECK NOT-JUDGED, never OK."""
import sys, re, json, math
spec = json.load(open(sys.argv[1])); dig = open(sys.argv[2], errors="replace").read()
# by frame, not by label: entry i belongs to the i-th teleport, up to the next one
F = [int(x) for x in re.findall(r"(?m)^== frame (\d+) teleport", dig)] + [10 ** 9]
POSE = [(int(m[1]), m[0]) for m in re.finditer(r"(?m)^\s+f(\d+)\s+pose=.*$", dig)]
# a sample without a pawn is a lost log line when the SAME pawn (its object number) is there again later (FR-CastleTest03 f3570/f4004)
ids = [(f, (re.search(r"_C_(\d+)=\d", l) or [None, None])[1]) for f, l in POSE]
def lost_line(f):
    a = [i for g, i in ids if g < f and i][-1:]; b = [i for g, i in ids if g > f and i][:1]
    return bool(a) and a == b
POSE = [(f, l) for f, l in POSE if not ("NO-UTCharacter" in l and (lost_line(f) or "move=MOVE_" in l))]      # or its movement component is still listed
secs = ["\n".join(l for f, l in POSE if F[i] <= f < F[i + 1]) if i + 1 < len(F) else "" for i in range(len(spec))]
died = cut = notj = 0
seen = len(F) - 1              # fewer teleports than entries: the client ended early (memory limit, crash) - no verdict for the rest
for i, e in enumerate(spec):
    b = secs[i] if i < len(secs) else ""; L = [l for l in b.split("\n") if "pose=" in l]
    bad = len(L) < 2 or any("NO-UTCharacter" in l or re.search(r"=-\d", l.split(" move=")[0].split("health=")[-1]) for l in L)
    if i >= seen or (i == seen - 1 and seen < len(spec) and len(L) < 2):
        cut += e["t"] != "warm"; print("NORUN %-5s %-22s from %s: the run ended before this step" % (e["t"], e.get("l", ""), e["p"])); continue
    at = [re.search(r"pose=\(([^)]*)\)", l).group(1) for l in L if "NO-UTC" not in l]
    fell = e["t"] in ("drop", "walk") and at and float(at[-1].split()[2]) < e["p"][2] - 300      # a missing floor above another one, or a dead volume at an edge: the pawn survives lower down
    if e["t"] == "drop" and at:                       # somewhere else: it died and came back at a player start
        q = [float(v) for v in at[-1].split()]; bad = bad or abs(q[0] - e["p"][0]) + abs(q[1] - e["p"][1]) > 900
    # a start or base of the other team: the game's own protection (bIsTeamSafeVolume) takes 975 health at once
    base = bad and e.get("l", "").startswith(("START", "OBJ")) and "=-875" in b
    if base: bad = False
    # NOT JUDGED: the test pawn is of the other team and died in the author's team-safe volume ("-875" health within 10 frames of the teleport: the game's own protection), or the pawn that is left is more than 5000 uu from the start (it died and respawned far away): neither says anything about the volume under test
    alive_at = [re.search(r"pose=\(([^)]*)\)", l).group(1) for f, l in POSE if F[i] <= f < F[i + 1] and "NO-UTC" not in l and not re.search(r"=-\d", l.split(" move=")[0].split("health=")[-1])]
    safe_death = any("=-875" in l and f - F[i] <= 10 for f, l in POSE if F[i] <= f < F[i + 1])
    far = bool(alive_at) and math.hypot(float(alive_at[-1].split()[0]) - e["p"][0], float(alive_at[-1].split()[1]) - e["p"][1]) > 5000
    # a walk whose pawn never left the start (under 30 uu over the whole step, alive): no input arrived (a vector with a comma was split by the command list: FR-FFwip7), the step proves nothing
    pts = [tuple(float(v) for v in a_.split()[:2]) for a_ in at]
    still = e["t"] == "walk" and not (bad or fell) and len(pts) >= 3 and max(math.hypot(q[0] - e["p"][0], q[1] - e["p"][1]) for q in pts) < 30
    nj = ("the pawn did not move at all (under 30 uu from the start in every sample): no walking input arrived" if still else "") or (("died within 10 frames of the start with -875 health: the start is inside a team-safe volume (the other team's pawn dies there by design)" if safe_death else
          "the last pawn alive is more than 5000 uu from the start: it died and respawned far away") if e["t"] != "warm" and (bad or fell) and (safe_death or far) else "")
    if nj: bad = fell = False; notj += 1
    if e["t"] != "warm": died += bool(bad or fell)
    print("%s %-5s %-22s from %s last alive at %s%s" % ("NOTJ " if nj else "BASE " if base else "DIED " if bad else "FELL " if fell else "alive", e["t"], e.get("l", ""), e["p"], at[-1] if at else "-", "  NOT-JUDGED: " + nj if nj else ""))
print("WALK-CHECK %s died=%d of %d%s%s" % ("FAIL" if died else "INCONCLUSIVE" if cut else "NOT-JUDGED" if notj else "OK", died, sum(e["t"] != "warm" for e in spec), " not_run=%d" % cut if cut else "", " not_judged=%d" % notj if notj else ""))
