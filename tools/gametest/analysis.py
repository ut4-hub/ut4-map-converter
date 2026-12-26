"""analysis.py: what the sampled getall logs of a headless match say beyond the score_digest verdict.

Pure functions on the log lines (tested on saved logs, test_headless.py):
  falls     deaths without a killer = deaths - kills (a kill credits exactly one player; suicides and falls credit nobody),
            the share of all deaths, the map's KillZ, and where the bots that vanished (died) were last seen, grouped by z
  stuck     bots that stay within STUCK_R uu for >= STUCK_S game seconds: who, where, how long, goal; "holding" goals
            (defense point, camping) are normal and counted separately
  doors     BP_TeamDoor positions and the bots standing next to one (the locked-team-door case)
  coverage  how much of the area the bots' samples cover (1000 uu cells)
Every number is read from the log; nothing here judges by feel."""
import re, collections, math

STUCK_R = 500.0        # uu: inside this radius = "same place"
STUCK_S = 100.0        # game seconds standing there before it counts
DOOR_R = 250.0         # uu: "at the door"
HOLD_GOALS = ("Go to defense point", "Camp", "Defend", "Hold")   # a defender holding its post is normal
PROP = re.compile(r"\]\d+\) (\w+) \S+PersistentLevel\.(\S+?)\.(\w+) = (.*)$")
FRAME = re.compile(r'CsvExecCommand : (.*)" \[Frame (\d+)\]')


def _xyz(v):
    t = re.findall(r"=(-?[\d.]+)", v)[:3]
    return tuple(float(x) for x in t) if len(t) == 3 else None


def parse(lines, fps=30):
    """-> dict(samples=[{t, pos:{pawn:xyz}, goal:{bot:str}, bot_pawn:{bot:pawn}, held:bool}], killz, doors:{name:xyz},
              kills:{ps:n}, deaths:{ps:n}, starts:{name:xyz})"""
    out = dict(samples=[], killz=None, doors={}, lifts={}, kills={}, deaths={}, starts={}, nodes=0)
    cur = None; s = None; frame = 0
    for l in lines:
        if "commandline=" in l:
            continue
        m = FRAME.search(l)
        if m:
            cur = m.group(1); frame = int(m.group(2))
            if cur.startswith("getall UTGameState MatchState"):
                s = dict(t=frame / fps, pos={}, goal={}, bot_pawn={}, held=False); out["samples"].append(s)
            continue
        m = PROP.search(l)
        if not m or cur is None:
            continue
        cls, obj, prop, val = m.groups(); val = val.strip()
        if prop == "KillZ":
            try: out["killz"] = float(val)
            except ValueError: pass
        elif prop == "RelativeLocation" and "Door" in obj.split(".")[0]:
            comp = obj.split(".")
            v = _xyz(val)
            if v and (len(comp) == 1 or comp[-1] == "Arrow1" or comp[0] not in out["doors"]):
                out["doors"][comp[0]] = v
        elif prop == "RelativeLocation" and "Lift_C_" in obj and obj.endswith(".Scene1"):
            v = _xyz(val)
            if v: out["lifts"][obj.split(".")[0].split(":")[-1]] = v          # the lift's own location (its platform moves relative to it)
        elif prop == "RelativeLocation" and cls == "CapsuleComponent" and s is not None and cur.startswith("getall CapsuleComponent"):
            v = _xyz(val); pw = obj.split(".")[0]
            if v: s["pos"][pw] = v
        elif prop == "RelativeLocation" and cls == "CapsuleComponent" and "PlayerStart" in obj:
            v = _xyz(val)
            if v: out["starts"][obj.split(".")[0]] = v
        elif s is None:
            continue
        elif prop == "Pawn" and cls.startswith("UTBot"):
            s["bot_pawn"][obj] = val.split("PersistentLevel.")[-1].rstrip("'")
        elif prop == "GoalString" and cls.startswith("UTBot"):
            s["goal"][obj] = val
        elif prop == "ObjectState" and val == "Held":
            s["held"] = True
        elif prop == "Kills" and cls.startswith("UTPlayerState"):
            out["kills"][obj] = max(out["kills"].get(obj, 0), int(val))
        elif prop == "Deaths" and cls.startswith("UTPlayerState"):
            out["deaths"][obj] = max(out["deaths"].get(obj, 0), int(val))
    return out


def falls(p):
    """Deaths without a killer and the last positions of pawns that died, grouped by z (500 uu bands)."""
    kills = sum(p["kills"].values()); deaths = sum(p["deaths"].values())
    env = max(0, deaths - kills)
    last = {}
    for i, s in enumerate(p["samples"]):
        for pw, xyz in s["pos"].items():
            last[pw] = (i, xyz)
    n = len(p["samples"]); gone = [xyz for pw, (i, xyz) in last.items() if i < n - 1]    # not seen in the last sample = died
    bands = collections.Counter(int(math.floor(z / 500.0) * 500) for _, _, z in gone)
    return dict(deaths=deaths, kills=kills, env_deaths=env, env_share=round(env / deaths, 2) if deaths else 0.0,
                killz=p["killz"], last_z=dict(sorted(bands.items())),
                lowest=min((z for _, _, z in gone), default=None))


def bot_tracks(p):
    """bot -> [(t, pos, goal)] following the bot's current pawn through the samples."""
    tr = collections.defaultdict(list)
    for s in p["samples"]:
        for bot, pw in s["bot_pawn"].items():
            if pw in s["pos"]:
                tr[bot].append((s["t"], s["pos"][pw], s["goal"].get(bot, ""), pw))
    return tr


def stuck(p):
    """Runs of consecutive samples of one bot (same pawn) inside STUCK_R of the run's first sample, lasting >= STUCK_S."""
    res = []
    for bot, tr in bot_tracks(p).items():
        i = 0
        while i < len(tr):
            j = i
            while j + 1 < len(tr) and tr[j + 1][3] == tr[i][3] and math.dist(tr[j + 1][1], tr[i][1]) < STUCK_R:
                j += 1
            dur = tr[j][0] - tr[i][0]
            if dur >= STUCK_S:
                goals = collections.Counter(re.sub(r"\s*[\d_]+$|\(.*", "", x[2]).strip() for x in tr[i:j + 1])
                g = goals.most_common(1)[0][0]
                res.append(dict(bot=bot, at=tuple(round(c) for c in tr[i][1]), seconds=int(dur), goal=g, t0=int(tr[i][0]),
                                holding=any(g.startswith(h) for h in HOLD_GOALS)))
            i = j + 1
    return res


def lift_use(p, r_xy=350.0, rise=150.0):
    """What the samples can say about each lift (one position per bot every ~25 game seconds, so this is thin evidence):
    bots seen within r_xy of the lift at its base height ('low'), above it by more than `rise` ('high'), both in the same run = 'ride seen'
    only when a bot is high there and was low there earlier or the same pawn is high at the lift.  -> {lift: dict(low, high, evidence)}"""
    out = {}
    for name, (lx, ly, lz) in p.get("lifts", {}).items():
        low = high = 0
        for sm in p["samples"]:
            for pw, (x, y, z) in sm["pos"].items():
                if (x - lx) ** 2 + (y - ly) ** 2 > r_xy ** 2: continue
                if z - lz > rise and z - lz < 2500: high += 1
                elif abs(z - lz) <= 120: low += 1
        out[name] = dict(low=low, high=high, evidence="top reached" if high else ("bots at the base only" if low else "no bot near"))
    return out


def lift_rides(p, r_xy=300.0, rise=120.0, window=4):
    """Dense probe samples (a few game seconds apart): a ride is a pawn that stays within r_xy of the lift's xy while its z climbs by `rise` or
    more within `window` samples.  -> {lift: dict(rides, near_pawns, evidence)}; evidence: 'ride seen' | 'bots near, no rise' | 'no bot near'."""
    out = {}; tracks = {}
    for sm in p["samples"]:
        for pw, v in sm["pos"].items(): tracks.setdefault(pw, []).append(v)
    for name, (lx, ly, lz) in p.get("lifts", {}).items():
        rides = 0; near = set()
        for pw, tr in tracks.items():
            for i in range(len(tr)):
                x, y, z = tr[i]
                if (x - lx) ** 2 + (y - ly) ** 2 > r_xy ** 2: continue
                near.add(pw)
                seg = tr[i:i + window + 1]
                if all((q[0] - lx) ** 2 + (q[1] - ly) ** 2 <= (r_xy * 1.6) ** 2 for q in seg) and max(q[2] for q in seg) - z >= rise:
                    rides += 1; break
        out[name] = dict(rides=rides, near_pawns=len(near), evidence="ride seen" if rides else ("bots near, no rise" if near else "no bot near"))
    return out


def doors(p, held_ever):
    """Bots that stood still (a stuck run of >= STUCK_S s) within DOOR_R uu (xy; z within 300) of a team door.  The locked
    team door case: >= 3 such bots and the flag never held.  -> dict(bots, door (nearest to most), seconds, doors, door_case)"""
    if not p["doors"]:
        return dict(bots=0, door=None, seconds=0, doors=0, door_case=False)
    hit = {}                                                                     # bot -> (door, seconds)
    for x in stuck(p):
        if x["holding"]:
            continue
        for d, dp in p["doors"].items():
            if math.dist(x["at"][:2], dp[:2]) <= DOOR_R and abs(x["at"][2] - dp[2]) <= 300:
                if x["bot"] not in hit or x["seconds"] > hit[x["bot"]][1]:
                    hit[x["bot"]] = (d, x["seconds"])
    cnt = collections.Counter(d for d, _ in hit.values())
    door = cnt.most_common(1)[0][0] if cnt else None
    return dict(bots=len(hit), door=door, seconds=max((s for _, s in hit.values()), default=0), doors=len(p["doors"]),
                door_case=len(hit) >= 3 and not held_ever)


def coverage(p):
    cells = set()
    for s in p["samples"]:
        for x, y, z in s["pos"].values():
            cells.add((int(x // 1000), int(y // 1000), int(z // 500)))
    return len(cells)


def analyze(lines, held_ever=False):
    p = parse(lines)
    f = falls(p); st = stuck(p)
    sp = [x for x in st if not x["holding"]]
    d = doors(p, held_ever)
    return dict(falls=f, stuck=st, stuck_moving_goal=len(sp), doors=d, cells=coverage(p), samples=len(p["samples"]), door_pos=p["doors"], lift_pos=p.get("lifts", {}))
