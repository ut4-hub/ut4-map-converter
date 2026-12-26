"""rounds.py: who attacked in each round, from the getall samples of one server log (pure; written to the result, not judged).

A round starts at 'MatchExitingIntermission to InProgress'.  Per round and per team (UTTeamInfo TeamIndex of the bot's player state):
  att  = the team whose bots held the flag in it (HoldingPawn -> UTBot Pawn -> UTBot PlayerState -> UTPlayerState Team -> TeamIndex)
  left = bots of the team that were seen > LEFT_UU from where they were first seen in the round, of the bots seen
  held = samples with that team holding the flag; cap = FlagCaptures gained by the team's player states in the round.
Samples are every ~25 game s, so held and left are coarse; teams / holders that the log does not show give 'n/a'."""
import re, math, collections

LEFT_UU = 1500
FRAME = re.compile(r'CSVEvent "CsvExecCommand : getall (\w+) (\w+)" \[Frame (\d+)\]')


def parse(lines):
    cur = mode = last = None
    pos = collections.defaultdict(dict); pw = collections.defaultdict(dict); cap = collections.defaultdict(dict); hold = collections.defaultdict(list)
    psm = {}; pst = {}; ti = {}; ms = []
    for l in lines:
        m = FRAME.search(l)
        if m:
            cur = int(m.group(3)); mode = (m.group(1), m.group(2)); last = cur; continue
        mm = re.search(r"Match State Changed from (\w+) to (\w+)", l)
        if mm:
            ms.append((last, mm.group(1) + ">" + mm.group(2))); continue
        if cur is None: continue
        if mode == ("CapsuleComponent", "RelativeLocation"):
            m = re.search(r"(DefaultCharacter_C_\d+)\.CollisionCylinder.*X=([-\d.]+),Y=([-\d.]+),Z=([-\d.]+)", l)
            if m: pos[cur][m.group(1)] = tuple(float(x) for x in m.groups()[1:])
        elif mode == ("UTBot", "Pawn"):
            m = re.search(r"UTBotPlayer_(\d+)\.Pawn = .*?(DefaultCharacter_C_\d+)", l)
            if m: pw[cur][m.group(2)] = m.group(1)
        elif mode == ("UTBot", "PlayerState"):
            m = re.search(r"UTBotPlayer_(\d+)\.PlayerState = .*?(UTPlayerState_\d+)", l)
            if m: psm[m.group(1)] = m.group(2)
        elif mode == ("UTPlayerState", "Team"):
            m = re.search(r"(UTPlayerState_\d+)\.Team = .*?(UTTeamInfo_\d+)", l)
            if m: pst[m.group(1)] = m.group(2)
        elif mode == ("UTTeamInfo", "TeamIndex"):
            m = re.search(r"(UTTeamInfo_\d+)\.TeamIndex = (\d+)", l)
            if m: ti[m.group(1)] = m.group(2)
        elif mode == ("UTPlayerState", "FlagCaptures"):
            m = re.search(r"(UTPlayerState_\d+)\.FlagCaptures = (\d+)", l)
            if m: cap[cur][m.group(1)] = int(m.group(2))
        elif mode == ("UTCarriedObject", "HoldingPawn"):
            m = re.search(r"HoldingPawn = .*?(DefaultCharacter_C_\d+)", l)
            if m: hold[cur].append(m.group(1))
    return dict(pos=pos, pw=pw, cap=cap, hold=hold, psm=psm, pst=pst, ti=ti, ms=ms)


def rounds(lines):
    """-> list of dict(start_s, teams={'0': dict(bots, left, held, cap), '1': ...}, att='0'|'1'|None); [] when the log has no team data."""
    d = parse(lines)
    team_of_bot = {b: d["ti"].get(d["pst"].get(ps)) for b, ps in d["psm"].items()}
    team_of_ps = {ps: d["ti"].get(t) for ps, t in d["pst"].items()}
    if not any(team_of_bot.values()) or not d["pw"]: return []
    pwk = sorted(d["pw"])
    bot_at = lambda p, fr: d["pw"][min(pwk, key=lambda y: abs(y - fr))].get(p)
    starts = sorted(f for f, s in d["ms"] if s == "MatchExitingIntermission>InProgress" and f is not None)
    if not starts: return []
    bounds = starts + [10 ** 9]; capk = sorted(d["cap"]); out = []
    for i, r0 in enumerate(starts):
        r1 = bounds[i + 1]
        first = {}; far = collections.defaultdict(set); seen = collections.defaultdict(set); held = collections.Counter(); cap = collections.Counter()
        for fr in sorted(d["pos"]):
            if not r0 <= fr < r1: continue
            for p, v in d["pos"][fr].items():
                b = bot_at(p, fr); t = team_of_bot.get(b)
                if t is None: continue
                seen[t].add(b); first.setdefault(b, v)
                if math.dist(v, first[b]) > LEFT_UU: far[t].add(b)
        for fr, hs in d["hold"].items():
            if r0 <= fr < r1:
                for h in hs:
                    t = team_of_bot.get(bot_at(h, fr))
                    if t is not None: held[t] += 1
        if capk:
            a = d["cap"][min(capk, key=lambda x: abs(x - r0))]; b = d["cap"][min(capk, key=lambda x: abs(x - min(r1, capk[-1])))]
            for ps, v in b.items():
                t = team_of_ps.get(ps)
                if t is not None and v > a.get(ps, 0): cap[t] += v - a.get(ps, 0)
        att = max(held, key=held.get) if held else None
        out.append(dict(start_s=round(r0 / 30), att=att, teams={t: dict(bots=len(seen[t]), left=len(far[t]), held=held[t], cap=cap[t]) for t in sorted(seen)}))
    return out


def summary(lines):
    """one line: 'R1@30s att=0 [t0 left 5/5 held 7 cap 1; t1 left 5/5 held 0 cap 0] | R2@300s att=1 ...'; 'teams n/a' when the log has none."""
    try:
        rs = rounds(lines)
    except Exception as e:                                  # never let a read of the samples cost a verdict
        return "roles error: %s" % type(e).__name__
    if not rs: return "teams n/a"
    return " | ".join("R%d@%ds att=%s [%s]" % (i + 1, r["start_s"], r["att"] if r["att"] is not None else "n/a",
                      "; ".join("t%s left %d/%d held %d cap %d" % (t, v["left"], v["bots"], v["held"], v["cap"]) for t, v in r["teams"].items()))
                      for i, r in enumerate(rs))
