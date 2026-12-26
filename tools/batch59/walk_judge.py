#!/usr/bin/env python3
"""walk_judge.py <spec.json> <digest>: one line per walk/drop of a volrisk spec: alive or DIED, with the first and last pose.
NOTJ: a step whose death is the author's team-safe volume (-875 within 10 frames) or a respawn more than 5000 uu away is not judged: WALK-CHECK NOT-JUDGED, never OK."""
import sys, re, json, math
spec = json.load(open(sys.argv[1])); dig = open(sys.argv[2], errors="replace").read()
KILLZ = float(sys.argv[3]) if len(sys.argv) > 3 and sys.argv[3] not in ("", "-") else -1e9      # the map's kill height (optional third argument): a pawn that fell below it is gone
if isinstance(spec, dict):      # a raw command spec ({"raw": "<frame>:<command>,...", "end": N}, made by hand for a special probe): there are no steps to judge, the digest is the evidence (it crashed with AttributeError on 2026-12-26)
    print("WALK-CHECK NOT-JUDGED raw command spec: no steps to judge, read the digest"); sys.exit(0)
# by teleport target, not by count: a teleport line that is missing from the log (FR-CWLv9d wk-0513: frame 2600 gone) shifted every later step onto the NEXT step's pawn
# (died=6 of 9 for pawns alive at their own start).  Entry i belongs to the first teleport after the previous one whose target is its start point; the section ends at the next teleport of any kind.
TP = [(int(m[0]), [float(m[1]), float(m[2]), float(m[3])]) for m in re.findall(r"(?m)^== frame (\d+) teleport BugItGo (\S+) (\S+) (\S+)", dig)]
F, E, ptr, lost = [], [], 0, []
for e in spec:
    j = next((k for k in range(ptr, len(TP)) if all(abs(TP[k][1][d] - e["p"][d]) < 1.5 for d in range(3))), None) if e.get("p") else None
    if j is None: F.append(None); E.append(None); lost.append(e); continue
    F.append(TP[j][0]); E.append(TP[j + 1][0] if j + 1 < len(TP) else 10 ** 9); ptr = j + 1
POSE = [(int(m[1]), m[0]) for m in re.finditer(r"(?m)^\s+f(\d+)\s+pose=.*$", dig)]
POSE = [(f, l) for f, l in POSE if not re.search(r"pose=\(\??\)", l)]       # a position cut out of the log line ("pose=(?)", FR-Diesel rl-0458): an unreadable sample is no sample, not a death and not a crash
# a sample without a pawn is a lost log line when the SAME pawn (its object number) is there again later (FR-CastleTest03 f3570/f4004)
ids = [(f, (re.search(r"_C_(\d+)=\d", l) or [None, None])[1]) for f, l in POSE]
def lost_line(f):
    a = [i for g, i in ids if g < f and i][-1:]; b = [i for g, i in ids if g > f and i][:1]
    return bool(a) and a == b
POSE = [(f, l) for f, l in POSE if not ("NO-UTCharacter" in l and (lost_line(f) or "move=MOVE_" in l))]      # or its movement component is still listed
secs = ["\n".join(l for f, l in POSE if F[i] <= f < E[i]) if F[i] is not None else "" for i in range(len(spec))]
died = cut = notj = nlanded = 0
last = max([i for i in range(len(spec)) if F[i] is not None], default=-1)      # entries after the last teleport found: the client ended early (memory limit, crash) - no verdict for the rest
seen = last + 1
for i, e in enumerate(spec):
    b = secs[i] if i < len(secs) else ""; L = [l for l in b.split("\n") if "pose=" in l]
    bad = len(L) < 2 or any("NO-UTCharacter" in l or re.search(r"=-\d", l.split(" move=")[0].split("health=")[-1]) for l in L)
    if F[i] is None or i >= seen or (i == seen - 1 and seen < len(spec) and len(L) < 2):
        cut += e["t"] != "warm"; print("NORUN %-5s %-22s from %s: %s" % (e["t"], e.get("l", ""), e["p"], "its teleport line is not in the log (no verdict, never a guess from the next step)" if F[i] is None and i < seen else "the run ended before this step")); continue
    at = [re.search(r"pose=\(([^)]*)\)", l).group(1) for l in L if "NO-UTC" not in l]
    fell = e["t"] in ("drop", "walk") and at and float(at[-1].split()[2]) < e["p"][2] - 300      # a missing floor above another one, or a dead volume at an edge: the pawn survives lower down
    if e["t"] == "drop" and at:                       # somewhere else: it died and came back at a player start
        q = [float(v) for v in at[-1].split()]; bad = bad or abs(q[0] - e["p"][0]) + abs(q[1] - e["p"][1]) > 900
    # a start or base of the other team: the game's own protection (bIsTeamSafeVolume) takes 975 health at once
    base = bad and e.get("l", "").startswith(("START", "OBJ")) and "=-875" in b
    if base: bad = False
    # NOT JUDGED: the test pawn is of the other team and died in the author's team-safe volume ("-875" health within 10 frames of the teleport: the game's own protection), or the pawn that is left is more than 5000 uu from the start (it died and respawned far away): neither says anything about the volume under test
    alive_at = [re.search(r"pose=\(([^)]*)\)", l).group(1) for f, l in POSE if F[i] <= f < E[i] and "NO-UTC" not in l and not re.search(r"=-\d", l.split(" move=")[0].split("health=")[-1])]
    safe_death = any("=-875" in l and f - F[i] <= 10 for f, l in POSE if F[i] <= f < E[i])
    far = bool(alive_at) and math.hypot(float(alive_at[-1].split()[0]) - e["p"][0], float(alive_at[-1].split()[1]) - e["p"][1]) > 5000
    # a walk whose pawn never left the start (under 30 uu over the whole step, alive): no input arrived (a vector with a comma was split by the command list: FR-FFwip7), the step proves nothing
    pts = [tuple(float(v) for v in a_.split()[:2]) for a_ in at]
    still = e["t"] == "walk" and not (bad or fell) and len(pts) >= 3 and max(math.hypot(q[0] - e["p"][0], q[1] - e["p"][1]) for q in pts) < 30
    nj = ("the pawn did not move at all (under 30 uu from the start in every sample): no walking input arrived" if still else "") or (("died within 10 frames of the start with -875 health: the start is inside a team-safe volume (the other team's pawn dies there by design)" if safe_death else
          "the last pawn alive is more than 5000 uu from the start: it died and respawned far away") if e["t"] != "warm" and (bad or fell) and (safe_death or far) else "")
    # a pawn that fell far but LANDED (the last sample is the same live pawn, health above 0, above the kill height; also a pawn carried by a lift) is no fault of the map's floor by itself: "LANDED at z ..." (2026-12-26 CWLv9d: a drop of 700 uu into the open was reported as DIED)
    landed = bool(fell and not bad and not nj and L and "NO-UTCharacter" not in L[-1] and not re.search(r"=-\d|=0 ", L[-1].split(" move=")[0].split("health=")[-1] + " ") and at and float(at[-1].split()[2]) > KILLZ)
    if landed: fell = False; nlanded += 1
    if nj: bad = fell = False; notj += 1
    if e["t"] != "warm": died += bool(bad or fell)
    print("%s %-5s %-22s from %s last alive at %s%s" % ("NOTJ " if nj else "BASE " if base else "DIED " if bad else "FELL " if fell else "LAND " if landed else "alive", e["t"], e.get("l", ""), e["p"], at[-1] if at else "-", "  NOT-JUDGED: " + nj if nj else "  (died in the author's team volume: not a fault)" if e["t"] == "warm" and safe_death else ""))
print("WALK-CHECK %s died=%d of %d%s%s%s" % ("FAIL" if died else "INCONCLUSIVE" if cut else "NOT-JUDGED" if notj else "OK", died, sum(e["t"] != "warm" for e in spec), " not_run=%d" % cut if cut else "", " not_judged=%d" % notj if notj else "", " landed=%d" % nlanded if nlanded else ""))
