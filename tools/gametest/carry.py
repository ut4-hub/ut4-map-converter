"""carry.py: where the flag carriers of one server log went (pure; written to the result and a side table, never judged).

Reads the getall samples HoldingPawn -> pawn position (CapsuleComponent) -> UTBot Pawn / GoalString.  A carry is a run of samples in which the same pawn
holds the flag.  Per log: carries, the closest a carrier came to the delivery point (3D, uu), the place where a carrier stood longest (samples within
STAND_UU of the first of the run; duration = first to last sample of the run) with the bot's goal there, and how the carries ended:
  near = the last sample is within NEAR_UU of the delivery point, gone = the pawn is not in the next sample (died, delivered or round reset),
  drop = the pawn is still there without the flag.
Sample spacing is whatever the log has (every ~25 game s for the normal samples, ~6 s early in the match from the extra carrier samples)."""
import re, math, collections

NEAR_UU = 400
STAND_UU = 150
MAX_GAP_S = 40
FRAME = re.compile(r'CSVEvent "CsvExecCommand : getall (\w+) (\w+)" \[Frame (\d+)\]')


def parse(lines, fps=30):
    cur = mode = None
    hold = collections.defaultdict(list); pos = collections.defaultdict(dict); bot = collections.defaultdict(dict); goal = collections.defaultdict(dict)
    deliv = None
    for l in lines:
        m = FRAME.search(l)
        if m: cur = int(m.group(3)); mode = (m.group(1), m.group(2)); continue
        m = re.search(r"UTBlitzDeliveryPoint\w*\.DummyRoot\.RelativeLocation = \(X=([-\d.]+),Y=([-\d.]+),Z=([-\d.]+)", l)
        if m and deliv is None: deliv = tuple(float(x) for x in m.groups())
        if cur is None: continue
        if mode == ("UTCarriedObject", "HoldingPawn"):
            m = re.search(r"\.HoldingPawn = .*?(DefaultCharacter_C_\d+)'", l)
            if m: hold[cur].append(m.group(1))
        elif mode == ("CapsuleComponent", "RelativeLocation"):
            m = re.search(r"(DefaultCharacter_C_\d+)\.CollisionCylinder.*X=([-\d.]+),Y=([-\d.]+),Z=([-\d.]+)", l)
            if m: pos[cur][m.group(1)] = tuple(float(x) for x in m.groups()[1:])
        elif mode == ("UTBot", "Pawn"):
            m = re.search(r"(UTBotPlayer_\d+)\.Pawn = .*?(DefaultCharacter_C_\d+)", l)
            if m: bot[cur][m.group(2)] = m.group(1)
        elif mode == ("UTBot", "GoalString"):
            m = re.search(r"(UTBotPlayer_\d+)\.GoalString = (.*)$", l)
            if m: goal[cur][m.group(1)] = m.group(2).strip()
    return deliv, hold, pos, bot, goal


def _near_frame(d, f, win):
    """the entry of d (frame -> dict) closest to frame f within win frames"""
    best = None
    for g in d:
        if abs(g - f) <= win and (best is None or abs(g - f) < abs(best - f)): best = g
    return d[best] if best is not None else {}


def analyze(lines, fps=30):
    deliv, hold, pos, bot, goal = parse(lines, fps)
    frames = sorted(set(hold) | set(pos))
    pawn_frames = sorted(pos)
    # carrier samples: (frame, pawn, position or None, goal or "")
    cs = []
    for f in sorted(hold):
        p = _near_frame(pos, f, 15)
        b = _near_frame(bot, f, 400); g = _near_frame(goal, f, 15)
        for h in hold[f]:
            cs.append((f, h, p.get(h), g.get(b.get(h), "")))
    # carries: runs of one pawn
    carries = []
    for c in cs:
        if carries and carries[-1][-1][1] == c[1] and (c[0] - carries[-1][-1][0]) / fps <= MAX_GAP_S: carries[-1].append(c)
        else: carries.append([c])
    closest = None; stand = (0.0, None, ""); ends = collections.Counter(); top = None; endcells = collections.Counter(); endpos = {}
    for run in carries:
        if deliv:
            for c in run:
                if c[2]:
                    d = math.dist(c[2], deliv)
                    if closest is None or d < closest[0]: closest = (d, c[2], c[0] / fps)
        i = 0
        while i < len(run):                                   # longest stand inside the run
            if not run[i][2]: i += 1; continue
            j = i
            while j + 1 < len(run) and run[j + 1][2] and math.dist(run[j + 1][2], run[i][2]) <= STAND_UU: j += 1
            dur = (run[j][0] - run[i][0]) / fps
            if dur > stand[0]: stand = (dur, run[i][2], run[j][3] or run[i][3])
            i = j + 1
        for c in run:
            if c[2] and (top is None or c[2][2] > top[2]): top = c[2]
        last = run[-1]
        if last[2]:
            cell = tuple(int(v // 1000) for v in last[2]); endcells[cell] += 1; endpos.setdefault(cell, last[2])
        nxt = [f for f in pawn_frames if f > last[0]]
        if last[2] and deliv and math.dist(last[2], deliv) <= NEAR_UU: ends["near"] += 1
        elif nxt and last[1] in pos[nxt[0]]: ends["drop"] += 1
        else: ends["gone"] += 1
    return dict(carries=len(carries), carrier_samples=len(cs), closest=closest, delivery=deliv, stand_s=stand[0], stand_pos=stand[1], stand_goal=stand[2], ends=dict(ends), top=top, end_cell=([(endpos[c], n) for c, n in endcells.most_common(1)] or [None])[0])


def summary(lines, fps=30):
    a = analyze(lines, fps)
    if not a["carries"]: return "carries=0"
    s = "carries=%d" % a["carries"]
    if a["closest"]: s += " closest=%d uu at (%d,%d,%d) t=%ds" % ((a["closest"][0],) + tuple(a["closest"][1]) + (a["closest"][2],))
    if a["stand_pos"] and a["stand_s"] >= 6: s += " stood=%ds at (%d,%d,%d) goal='%s'" % ((a["stand_s"],) + tuple(a["stand_pos"]) + (a["stand_goal"][:50],))
    if a["top"]: s += " highest=(%d,%d,%d)" % a["top"]
    if a["end_cell"] and a["end_cell"][1] > 1: s += " most_ends=(%d,%d,%d)x%d" % (tuple(a["end_cell"][0]) + (a["end_cell"][1],))
    s += " ends=" + ",".join("%s:%d" % kv for kv in sorted(a["ends"].items()))
    return s
