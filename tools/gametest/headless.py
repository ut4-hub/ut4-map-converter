#!/usr/bin/env python3
"""headless.py: play a bot match on every cooked map with the dedicated server, no client, CPU only, fixed verdict rules.

  headless.py run   --pak P [--map M] [--game FlagRun|CTF|DM] [--secs 600] [--out DIR]   one pak, up to 2 runs, one TSV row
  headless.py sweep --paks DIR | --release URL  [--match REGEX] [--jobs 10] [--cpus 1] [--results FILE] ...   many paks, parallel, resumable
  headless.py judge LOG [--type FR|CTF|DM]                                                 re-judge a saved server log
  exit code of run: 0 PASS, 3 anything else, 4 NOTJUDGED

How it works: the 5.9 dedicated server (docker image, --network none so it can never register at a master server) runs
the map with 6 bots at -benchmark -fps=30 (fixed 1/30 s steps, as fast as the CPU goes).  `-csvExecCmds` starts the match
without a human (bDelayedStart False), stops the empty-server map reload (AutoRestartTime) and logs `getall` samples of
the same objects the client checker (batch59_score_check.sh) logs, so score_digest.digest() judges BOTH (one rule set).
The whole command line must stay under ~16000 characters or the pak does not mount, hence at most ~24 samples.

Verdicts (fixed rules):
  PASS        kills >= 3 and deaths >= 3, the flag was held, a capture and a team score (DM: kills and deaths >= 3, bots move)
  NO-CAPTURE  flag held, no capture (also in the second run); `route=yes` = the carrier was sent to the enemy base
  FAIL        flag never held / nobody moves / attackers never leave their start / no route / no kills / match never ran
  NOTJUDGED   score_digest's flag-late case: the flag appeared late and only round 1 was seen
  CRASH       the server died: the assertion and the asset it was reading are named
A map that is not a PASS is run a second time (bots vary); the better of the two counts."""
import argparse, math, concurrent.futures as cf, glob, hashlib, json, os, re, struct, subprocess, sys, threading, time

HERE = os.path.dirname(os.path.abspath(__file__))
for _p in (os.path.join(HERE, "..", ".."), HERE):
    sys.path.insert(0, os.path.abspath(_p))
import analysis, carry, pakindex, rounds, score_digest, score_steps                                    # the converter's rules, one copy (repo root)

IMAGE = ""        # no default: the released server image has no SoundWave fix (FR-City / FR-Scrapyard / FR-District-v5 crashed on it as "map faults").  Every run names its test image.
SERVER = "/server/UnrealTournament/Binaries/Linux/UnrealTournamentServer"
PAKDIR = "/server/UnrealTournament/Content/Paks"
# same objects as batch59_score_check.sh (+ Deaths) so score_digest reads the log unchanged
SAMPLE = ["UTGameState MatchState", "UTFlagRunGameState CTFRound", "UTTeamInfo Score", "UTCarriedObject ObjectState",
          "UTCarriedObject HoldingPawn", "UTPlayerState FlagCaptures", "UTBot Pawn", "UTBot GoalString",
          "UTPlayerState Kills", "UTPlayerState Deaths", "CapsuleComponent RelativeLocation"]
HEADER = ["UTGameObjective bHidden", "UTFlagRunGameState DeliveryPoint", "UTFlagRunGameState FlagSpawner",
          "UTWorldSettings KillZ", "SceneComponent RelativeLocation", "UTPathNode NearbyDeaths",
          "UTReachSpec_Team Distance", "UTReachSpec_JumpPad Distance", "UTReachSpec_Lift Distance",
          "UTBot PlayerState", "UTPlayerState Team", "UTTeamInfo TeamIndex"]   # once: kill height, door/start positions, node count, bot -> team (rounds.py)
CARRY_SAMPLE = ["UTCarriedObject HoldingPawn", "CapsuleComponent RelativeLocation", "UTBot Pawn", "UTBot GoalString"]   # extra early samples for carry.py (flag carriers)
CARRY_STEP_S = 6         # game seconds between them, from CARRY_FIRST_S on; as many as the 15000-char command line has room for
CARRY_FIRST_S = 12
CARRY_MARGIN = 400       # chars kept free for url / ini / the rest of the command line
PROBE_SAMPLE = ["UTGameState MatchState", "CapsuleComponent RelativeLocation"]   # lift probe: pawn positions only, every few game seconds
PROBE = False
MUTE = ["LogNetLifecycle", "LogStreaming", "LogConfig", "LogAnimMarkerSync", "LogStaticMesh"]
MAX_CMDLINE = 15000
SAMPLE_VERSION = "1"   # bump when the command set or the run variants change: matches run again
JUDGE_VERSION = "2"    # bump when only the rules change: saved logs are judged again
RANK = {"INFRA": 0, "PASS": 9, "LOAD-OK": 9, "WEAK": 8, "NO-CAPTURE": 7, "STUCK": 6, "DOOR": 5, "NOTJUDGED": 4, "FALLS": 3, "FAIL": 2, "CRASH": 1}
STUCK_BOTS = 3        # distinct non-defender bots standing still ...
STUCK_SECS = 150      # ... for this many game seconds = STUCK (no capture, or a capture without any fight)
FALLS_MIN = 8          # deaths without a killer, and
FALLS_SHARE = 0.5      # their share of all deaths (stock FR-Fort: 1 of 21; provisional, see calibration)
COLS = ["map", "sha256", "game", "secs", "runs", "start", "kills", "deaths", "pickups", "captures", "rounds", "lost_share",
        "speed", "verdict", "reason", "time", "mem_mb", "fps", "run_verdicts", "pass_runs",
        "env_deaths", "env_share", "killz", "stuck", "door", "cells", "nodes"]


# game (the `game` column of a row) -> (server alias of ?Game=, judge type).  Aliases are the stock ones (DefaultEngine.ini GameModeClassAliases:
# DM, TDM, CTF, FLAGRUN, DUEL, SHOWDOWN, ...).  Judge types: FR, CTF, DM = the rules with a PASS; LOADOK = a mode this server has no class
# for (Elimination, Domination, BombingRun) or whose own content we lack (Assault, BunnyTrack, Clutch, KnockOut): the map is only played as a DM
# arena and gets the verdict LOAD-OK, never PASS.  Duel is played with the stock player count (2), see DUEL_BOTS.
GAMES = {"FlagRun": ("FlagRun", "FR"), "CTF": ("CTF", "CTF"), "DM": ("DM", "DM"), "TeamDeathmatch": ("TDM", "DM"), "Duel": ("DUEL", "DM"),
         "Elimination": ("DM", "DM"), "Domination": ("DM", "LOADOK"), "BombingRun": ("DM", "LOADOK"), "Assault": ("DM", "LOADOK"),
         "Clutch": ("DM", "LOADOK"), "KnockOut": ("DM", "LOADOK"), "BunnyTrack": ("DM", "LOADOK"), "Misc": ("DM", "LOADOK")}
INDEX_GAME = {"Deathmatch": "DM"}                       # the UTCC index's gametype column -> the game name above (all other names are the same)
PREFIX_GAME = (("fr-", "FlagRun"), ("ctf-", "CTF"), ("ictf-", "CTF"), ("dm-", "DM"), ("dm_", "DM"), ("tdm-", "TeamDeathmatch"), ("duel-", "Duel"),
               ("dom-", "Domination"), ("br-", "BombingRun"), ("as-", "Assault"), ("as2-", "Assault"), ("bt-", "BunnyTrack"), ("cl-", "Clutch"),
               ("ko-", "KnockOut"))
DUEL_BOTS = 2


def game_of(name, gametype=None):
    """The game of a map: the UTCC index's gametype when it is known (a DM-* map can be a Duel, Elimination or Domination map), else the name
    prefix.  An unknown prefix is Misc (LOAD-OK only), never FlagRun: a map of another mode would be judged by the wrong rule."""
    if gametype:
        g = INDEX_GAME.get(gametype, gametype)
        if g in GAMES: return g
    n = name.lower()
    for pre, g in PREFIX_GAME:
        if n.startswith(pre): return g
    return "Misc"


def load_types(path):
    """map -> game from the UTCC index (tab separated: map, status, gametype, ...)"""
    out = {}
    try:
        for i, l in enumerate(open(path, encoding="utf-8", errors="replace")):
            f = l.rstrip("\n").split("\t")
            if i and len(f) > 2 and f[0]: out[f[0]] = game_of(f[0], f[2])
    except OSError:
        pass
    return out


def type_of(game):
    return GAMES[game][1]


def server_game(game):
    return GAMES[game][0]


def good_verdict(game):
    """the best verdict of a game: PASS, or LOAD-OK for the modes that are only loaded"""
    return "LOAD-OK" if type_of(game) == "LOADOK" else "PASS"


def exec_cmds(secs, samples=24, start_frame=60, fps=30, room=0):
    """-csvExecCmds string: start the match, then `samples` rounds of getall."""
    total = secs * fps
    first = 300
    sample = PROBE_SAMPLE if PROBE else SAMPLE
    if PROBE: samples = 70
    step = max(len(sample) + 5, (total - 600) // max(1, samples - 1))
    c = ["50:set UTGameMode AutoRestartTime 1000000", "%d:set UTGameMode bDelayedStart False" % start_frame]
    c += ["%d:getall %s" % (280 + i, h) for i, h in enumerate(HEADER)]
    f = first
    while f + len(sample) < total - 20:
        c += ["%d:getall %s" % (f + i, g) for i, g in enumerate(sample)]
        f += step
    if room > 0 and not PROBE:                       # dense flag-carrier samples, only as many as fit
        used = set()
        for x in c:
            try: used.add(int(x.split(":", 1)[0]))
            except ValueError: pass
        f = CARRY_FIRST_S * fps
        while f + len(CARRY_SAMPLE) < total - 20:
            if any((f + i) in used for i in range(len(CARRY_SAMPLE))): f += 5; continue
            add = ["%d:getall %s" % (f + i, g) for i, g in enumerate(CARRY_SAMPLE)]
            n = sum(len(x) + 1 for x in add)
            if n > room: break
            room -= n; c += add; used.update(f + i for i in range(len(CARRY_SAMPLE))); f += CARRY_STEP_S * fps
    return ",".join(c)


def server_args(url, game, secs, bots=6, fps=30, start_frame=60):
    ini = "-ini:Engine:[Core.Log]:Global=Log," + ",".join("[Core.Log]:%s=Error" % m for m in MUTE)
    def build(room):
        return ["UnrealTournament", "%s?Game=%s?BotFill=%d" % (url, server_game(game) if game in GAMES else game, bots), "-unattended", "-log", "-stdout", "-nosound",
                "-benchmark", "-fps=%d" % fps, "-benchmarkseconds=%d" % (secs + 5), "-csvCaptureFrames=%d" % (secs * fps),
                "-csvExecCmds=" + exec_cmds(secs, start_frame=start_frame, fps=fps, room=room), ini, "-FullStdOutLogOutput"]
    a = build(0)
    room = MAX_CMDLINE - CARRY_MARGIN - sum(len(x) + 1 for x in a)
    if room > 0 and type_of(game) in ("FR", "CTF"): a = build(room)
    n = sum(len(x) + 1 for x in a)
    if n > MAX_CMDLINE:
        raise SystemExit("command line %d chars > %d: the pak would not mount" % (n, MAX_CMDLINE))
    return a


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 22), b""):
            h.update(b)
    return h.hexdigest()


def umap_url(pak):
    """/Game path of the map a pak carries (the .umap that is not a _BuiltData), read from the pak index."""
    try:
        names = [n for n in pakindex.list_pak(pak) if n.endswith(".umap") and not n.endswith("_BuiltData.umap")]
    except (ValueError, OSError, struct.error):
        return None
    if not names:
        return None
    p = sorted(names)[0]
    p = p.split("/Content/", 1)[1] if "/Content/" in p else re.sub(r"^Content/", "", p)
    return "/Game/" + p[:-len(".umap")]


# ---------------------------------------------------------------- the judge (pure, tested on saved logs)
CRASH_RE = re.compile(r"Assertion failed: (.*?)(?: \[File:.*)?$|Fatal error: (.*)|Signal (\d+) caught|appError called: (.*)")


def crash_info(lines):
    """None when the server did not crash, else a reason naming the assertion and the asset it was reading."""
    asset = err = assertion = exc = None; sig = False
    for l in lines:
        m = re.search(r"LogLinker: (?:Error|Fatal): \[AssetLog\] Pak: \S*?\.pak/(\S+?\.(?:uasset|umap|uexp)): (.*)$", l)
        if m and not asset:
            asset = re.sub(r"^(?:UnrealTournament/)?Content/", "", m.group(1)); err = m.group(2)
            err = re.sub(r"FName are serialized as an index recorded in the package header, the current deserialized index has value (\d+), outside of the valid range", r"FName index \1 outside the name table", err)
            err = re.sub(r"^(\w+) \S+: ", r"\1: ", err)[:140]
        m = re.search(r"Assertion failed: (.*?) ?\[File:(\S+)\] \[Line: (\d+)\]", l)
        if m and not assertion:
            assertion = "%s %s:%s" % (m.group(1).strip(), os.path.basename(m.group(2)), m.group(3))
            assertion = assertion.strip()
        m = re.search(r"Unhandled Exception: (.*)$", l)
        if m and not exc: exc = m.group(1).strip()
        if "Signal 11 caught" in l or "Critical error" in l or "Fatal error:" in l:
            sig = True
    if not (assertion or sig):
        return None
    r = assertion or exc or "fatal signal"
    if asset:
        r += " | reading %s: %s" % (asset, err)
    return r


def judge(lines, typ="FR", secs=None):
    """-> dict(verdict, reason, kills, deaths, pickups, captures, rounds, lost_share, game_s, start, digest)."""
    lines = list(lines)
    crash = crash_info(lines)
    ended = any("Match State Changed from" in l and "to WaitingPostMatch" in l for l in lines)
    end_crash = None
    if crash and ended and "Archive.cpp:172" in crash:
        # the engine's end-of-match navmesh save trips an archive assertion on every
        # dedicated server: the match HAD ended, so it is judged from its samples and the crash is only noted
        end_crash = "match ended, server then crashed saving navigation data (Archive.cpp:172)"; crash = None
    ok, line = score_digest.digest(iter(lines), typ="DM" if typ == "LOADOK" else typ)
    info = line.split(" captures=", 1)[1] if " captures=" in line else ""
    kv = dict(re.findall(r"(\w+)=(\S+)", " captures=" + info))
    I = lambda k: int(kv.get(k, "0").split("/")[0] or 0)
    deaths = {}
    for l in lines:
        m = re.search(r"\]\d+\) UTPlayerState\S* \S+PersistentLevel\.(\S+?)\.Deaths = (\d+)", l)
        if m:
            deaths[m.group(1)] = max(deaths.get(m.group(1), 0), int(m.group(2)))
    nd = sum(deaths.values())
    goals = I("goals")
    start = score_steps.start_score(lines)              # the 3 that one team shows at the first sample in runs with >= 8 bots is not earned (2026-12-26)
    r = dict(kills=I("kills"), deaths=nd, pickups=I("pickups"), captures=I("captures"), team_score=max(0, I("team_score") - start), team_score_start=start,
             rounds=len([x for x in kv.get("rounds", "-").split(",") if x != "-"]),
             lost_share=round(I("lost") / goals, 2) if goals else 0.0, game_s=I("last_game_s"), digest=line,
             start="CRASH" if crash else "OK")
    r["match_ended"] = ended; r["end_crash"] = end_crash
    r["roles"] = rounds.summary(lines) if typ == "FR" else ""     # who attacked in each round: written, never judged
    r["carry"] = carry.summary(lines) if typ in ("FR", "CTF") else ""     # where the flag carriers went: written, never judged
    held = I("held_samples") > 0 or r["pickups"] > 0
    an = analysis.analyze(lines, held)
    nav = {k: 0 for k in ("UTReachSpec_Team", "UTReachSpec_JumpPad", "UTReachSpec_Lift")}
    for l in lines:
        m = re.search(r"\]\d+\) (UTReachSpec_(?:Team|JumpPad|Lift)) \S+PersistentLevel\.", l)
        if m and ".Distance" not in l: nav[m.group(1)] += 1
    f = an["falls"]; dr = an["doors"]; st = [x for x in an["stuck"] if not x["holding"]]
    r.update(env_deaths=f["env_deaths"], env_share=f["env_share"], killz=f["killz"], cells=an["cells"],
             nodes=sum(1 for l in lines if "UTPathNode_" in l and ".NearbyDeaths = " in l),
             stuck="%d" % len(st) + ("; " + "; ".join("%s@%d,%d,%d %ds %s" % (x["bot"][-4:], x["at"][0], x["at"][1], x["at"][2], x["seconds"], x["goal"][:24]) for x in st[:3]) if st else ""),
             door="%d@%s %ds" % (dr["bots"], dr["door"], dr["seconds"]) if dr["bots"] else "",
             falls_z=f["last_z"], door_case=dr["door_case"], doors_n=dr["doors"], lifts_n=len(an.get("lift_pos", {})), nav_team=nav["UTReachSpec_Team"],
             nav_jump=nav["UTReachSpec_JumpPad"], nav_lift=nav["UTReachSpec_Lift"], lost_at=(kv.get("lost_at") or "")[:300])
    body = re.sub(r"^(SCORE-CHECK )?(FAIL |OK |NOTJUDGED )?", "", line).split(" captures=")[0].strip()
    if crash:
        r.update(verdict="CRASH", reason=crash)
    elif ok is None:
        r.update(verdict="NOTJUDGED", reason=body)
    elif "never in progress" in line:
        r.update(verdict="FAIL", reason="match never in progress (no samples)")
    elif typ == "LOADOK":                  # a mode we cannot judge: it loaded, the bots spawned, moved and fought; never PASS
        if r["kills"] >= 1 and r["cells"] >= 3:
            r.update(verdict="LOAD-OK", reason="played as a DM arena: kills %d, deaths %d, %d cells visited" % (r["kills"], nd, r["cells"]))
        else:
            r.update(verdict="FAIL", reason="bots did not play: kills %d, %d cells visited" % (r["kills"], r["cells"]))
    elif typ == "DM":
        if ok and nd >= 3:
            r.update(verdict="PASS", reason="")
        else:
            r.update(verdict="FAIL", reason=body if not ok else "deaths %d < 3" % nd)
    elif r["captures"] > 0 and r["team_score"] > 0:
        if r["kills"] >= 3 and nd >= 3:
            r.update(verdict="PASS", reason="")
        else:
            r.update(verdict="FAIL", reason="captured but kills %d deaths %d (need 3)" % (r["kills"], nd))
    elif held and (ok or "never routed" in line):
        r.update(verdict="NO-CAPTURE", reason="route=%s" % ("yes" if ok else "no"))
    else:
        r.update(verdict="FAIL", reason=body if not ok else "no capture")
        if r["kills"] == 0 and not held and "never leave" not in body and "no route" not in body:
            r["reason"] = "flag never held, no kills"
    if typ in ("FR", "CTF") and r["verdict"] == "FAIL" and not held and dr["door_case"]:
        r.update(verdict="DOOR", reason="%d bots within %d uu of %s for %d s, flag never held (locked team door)" % (
            dr["bots"], analysis.DOOR_R, dr["door"], dr["seconds"]))
    st150 = sorted({x["bot"] for x in st if x["seconds"] >= STUCK_SECS})
    if (typ in ("FR", "CTF") and len(st150) >= STUCK_BOTS and "no route" not in r["reason"]
            and (r["verdict"] in ("NO-CAPTURE", "FAIL") or (r["verdict"] == "FAIL" and r["captures"] > 0))):
        top = max((x for x in st if x["seconds"] >= STUCK_SECS), key=lambda x: x["seconds"])
        nd = min(((math.dist(top["at"], v), k) for k, v in an["door_pos"].items()), default=None)
        r.update(verdict="STUCK", reason="%d bots stood still >= %d s (%s at %d,%d,%d for %d s; nearest door %s)%s" % (
            len(st150), STUCK_SECS, top["goal"][:30], top["at"][0], top["at"][1], top["at"][2], top["seconds"],
            "%s %d uu" % (nd[1].split(".")[-1], nd[0]) if nd else "none in the map",
            "; flag held, no capture" if held and not r["captures"] else "; a capture but no fight" if r["captures"] else ""))
    if r["verdict"] not in ("CRASH", "NOTJUDGED") and f["env_deaths"] >= FALLS_MIN and f["env_share"] >= FALLS_SHARE:
        was = r["verdict"]; note = ("; was " + was + (": " + r["reason"] if r["reason"] else ""))
        r.update(verdict="FALLS", reason="%d of %d deaths without a killer; last z bands %s, lowest %s, KillZ %s%s" % (
            f["env_deaths"], f["deaths"], dict(f["last_z"]), f["lowest"] and int(f["lowest"]), f["killz"], note))
    return r


def best(a, b):
    return a if RANK[a["verdict"]] >= RANK[b["verdict"]] else b


# ---------------------------------------------------------------- running one container
def parse_mb(t):
    m = re.match(r"([\d.]+)\s*([KMG]i?B)", t or "")
    return float(m.group(1)) * {"K": 1 / 1024, "M": 1, "G": 1024}[m.group(2)[0]] if m else 0.0


def need_image(image):
    if not image:
        raise SystemExit("no test image: give --image (the helper runner reads gametest/IMAGE); there is no default, the released image lacks the server fixes")
    return image


class OomKilled(RuntimeError):
    """the container was killed (rc 137) while it ran under a memory cap: says nothing about the map"""
    def __init__(self, mem, name=""):
        RuntimeError.__init__(self, "container killed (rc 137, probably the %s memory cap)%s" % (mem, " " + name if name else "")); self.mem = mem


BIG_PAK_BYTES = 400 * 1024 * 1024      # FR-Mars (650 MB, a landscape map) peaked at 2.7 GB of the 3 GB cap; the 20..140 MB paks of the sweep peaked at 0.3..0.4 GB
BIG_PEAK_MB = 2500                     # a map whose earlier run came within 20% of the 3 GB cap (the table has CTF maps at 3072 MB: the cap itself)


def mem_mb_of(mem):
    m = re.match(r"^(\d+(?:\.\d+)?)([kmgKMG]?)$", str(mem).strip())
    if not m: raise ValueError("memory cap not understood: %r" % (mem,))
    return float(m.group(1)) * {"": 1 / 1048576, "k": 1 / 1024, "m": 1, "g": 1024}[m.group(2).lower()]


def mem_str(mb):
    return "%dg" % (mb // 1024) if mb % 1024 == 0 else "%dm" % mb


def double_mem(mem):
    return mem_str(int(mem_mb_of(mem) * 2))


def mem_for(pak, base="3g", history_mb=0):
    """memory cap of a run: the base, but twice that (6g for 3g) for a pak over BIG_PAK_BYTES or a map whose earlier run peaked near the base cap"""
    big = bool(pak) and os.path.isfile(pak) and os.path.getsize(pak) > BIG_PAK_BYTES
    if big or (history_mb or 0) >= BIG_PEAK_MB * mem_mb_of(base) / 3072.0:
        return double_mem(base)
    return base


def run_container(name, pak, mapname, game, secs, cpus, mem, shares, logpath, wall_timeout, bots=6, fps=30, start_frame=60,
                  image=IMAGE):
    """Run the server once.  -> (rc, wall seconds, map url, peak memory MB).  The match is deterministic for fixed
    (pak, bots, fps, start_frame, cpus-independent): repeating with the same values proves nothing, so callers vary them."""
    url = mapname
    mount = []
    need_image(image)
    if game == "Duel": bots = DUEL_BOTS                  # the stock mode's player count
    if pak:
        url = umap_url(pak) or "/Game/RecoveredMaps/" + mapname
        mount = ["-v", "%s:%s/%s-Recovered-LinuxNoEditor.pak:ro" % (os.path.abspath(pak), PAKDIR, mapname)]
    cmd = ["docker", "run", "--rm", "--name", name, "--network", "none", "--memory", mem, "--cpus", str(cpus),
           "--cpu-shares", str(shares)] + mount + ["--entrypoint", SERVER, image] + server_args(url, game, secs, bots, fps, start_frame)
    t0 = time.time(); peak = [0.0]; stop = threading.Event()

    def poll():
        while not stop.wait(4):
            r = subprocess.run(["docker", "stats", "--no-stream", "--format", "{{.MemUsage}}", name], capture_output=True, text=True)
            peak[0] = max(peak[0], parse_mb(r.stdout.split("/")[0].strip()))
    th = threading.Thread(target=poll, daemon=True); th.start()
    with open(logpath, "wb") as out:
        p = subprocess.Popen(cmd, stdout=out, stderr=subprocess.STDOUT)
        try:
            rc = p.wait(wall_timeout)
        except subprocess.TimeoutExpired:
            subprocess.run(["docker", "rm", "-f", name], capture_output=True)   # exact container name only
            p.wait(); rc = 124
    stop.set()
    return rc, time.time() - t0, url, peak[0]


VARIANTS = [dict(bots=6, start_frame=60), dict(bots=8, start_frame=105), dict(bots=10, start_frame=150), dict(bots=6, start_frame=195)]


# Blitz (Flag Run): every verdict run has 10 bots.  With 6 bots the server skips the 30 s round-setup intermission and one team
# has no pawn for the whole first round (measured: 6 bots never, 7 to 10 bots always get the intermission, at any start frame), so a
# 6-bot run tests that round with one team only.  Only the start frame changes between the runs.
VARIANTS_FR = [dict(bots=10, start_frame=60), dict(bots=10, start_frame=105), dict(bots=10, start_frame=150), dict(bots=10, start_frame=195)]


def variant(i, typ=None):
    """Run i of a map: it must change the match.  The same settings give the same match to the checksum (measured)."""
    v = VARIANTS_FR if typ == "FR" else VARIANTS
    return v[i % len(v)]


def bots_of_log(path, default=6):
    """BotFill the server of this log was started with (old rows used 6, 8, 10, 6 bots; rejudging must not guess from the run number)."""
    try:
        with open(path, errors="replace") as f:
            m = re.search(r"BotFill=(\d+)", f.read(400000))
        return int(m.group(1)) if m else default
    except OSError:
        return default


def test_pak(pak, mapname, game, secs, outdir, cpus=1, mem="3g", shares=128, runs=4, wall_timeout=900, fps=30, tag="",
             image=IMAGE, stop_early=True):
    """Standard: 4 runs with different settings.  PASS = a PASS run in >= 2 of them, WEAK = in exactly 1, else the best
    other verdict (NO-CAPTURE > NOTJUDGED > FAIL > CRASH).  A server that dies while loading is not repeated."""
    sha = sha256(pak) if pak else "stock"
    typ = type_of(game); res = None; seq = []; roles = []; carries = []; peak = 0.0; npass = 0; n = 0; detail = []; good = good_verdict(game)
    for i in range(runs):
        n += 1; v = variant(i, typ)
        log = os.path.join(outdir, "%s-%s-%d.log" % (mapname, sha[:12], n))
        name = "ut4hl-%s-%s-%d%s" % (re.sub(r"[^A-Za-z0-9_.-]", "_", mapname), sha[:8], n, tag)
        rc, wall, url, mb = run_container(name, pak, mapname, game, secs, cpus, mem, shares, log, wall_timeout, fps=fps, image=image, **v)
        if rc == 137:                                     # killed from outside, most often the memory cap: no verdict, the caller repeats with twice the cap
            raise OomKilled(mem, name)
        if rc in (125, 126, 127):                         # docker itself failed: nothing is known about the map
            raise RuntimeError("docker run failed rc=%d: %s" % (rc, open(log, errors="replace").read(200).strip()))
        r = judge(open(log, errors="replace"), typ)
        r["speed"] = round(r["game_s"] / wall, 1) if wall else 0
        if r.get("end_crash"): r["reason"] = (r["reason"] + " [" + r["end_crash"] + "]").strip()
        if rc == 124 and r["verdict"] != "CRASH": r["reason"] = (r["reason"] + " [wall timeout]").strip()
        detail.append(dict(verdict=r["verdict"], bots=v["bots"], fps=fps, captures=r.get("captures", 0), pickups=r.get("pickups", 0), kills=r.get("kills", 0),
                           deaths=r.get("deaths", 0), stuck_bots=len({x for x in str(r.get("stuck", "")).split(";")[1:]}) if r.get("stuck") else 0))
        roles.append("run %d (%db): %s" % (n, v["bots"], r.get("roles", ""))) if r.get("roles") else None
        carries.append("run %d (%db): %s" % (n, v["bots"], r.get("carry", ""))) if r.get("carry") else None
        seq.append("%s(%db)" % (r["verdict"], v["bots"])); peak = max(peak, mb); npass += r["verdict"] == good
        res = r if res is None or RANK[r["verdict"]] > RANK[res["verdict"]] else res
        if r["verdict"] == "CRASH" and r["game_s"] == 0:      # died while loading: deterministic
            break
        if npass >= 2 and stop_early:
            break
    if npass >= 2: res["verdict"] = good
    elif npass == 1 and good == "LOAD-OK": res["reason"] = "loaded in 1 of %d runs" % n    # no WEAK for a mode without a PASS: the best other verdict stands
    elif npass == 1: res["verdict"] = "WEAK"; res["reason"] = "capture and kills in 1 of %d runs" % n
    res.update(map=mapname, sha256=sha, game=game, secs=secs, runs=n, time=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
               mem_mb=int(peak), fps=fps, run_detail=detail, roles_runs=roles, carry_runs=carries, run_verdicts=",".join(seq), pass_runs="%d/%d" % (npass, n))
    return res


def row(r):
    f = dict(r); f["lost_share"] = "%.2f" % r["lost_share"]
    return "\t".join(str(f.get(c, "")).replace("\t", " ").replace("\n", " ") for c in COLS)


def read_results(path):
    done = set()
    if os.path.exists(path):
        for l in open(path):
            p = l.rstrip("\n").split("\t")
            if len(p) > 1 and p[0] != "map": done.add((p[0], p[1]))
    return done


# ---------------------------------------------------------------- sources of paks
def curl(url, dest):
    subprocess.run(["curl", "-sfL", "--retry", "3", "-o", dest, url], check=True)


def mapname_of(pakfile):
    return re.sub(r"(-Recovered)?-(Linux|Windows|Mac)(NoEditor)?\.pak$", "", os.path.basename(pakfile))


def mem_available_gb():
    for l in open("/proc/meminfo"):
        if l.startswith("MemAvailable:"): return int(l.split()[1]) / 1048576
    return 99


def free_gb(path):
    s = os.statvfs(path); return s.f_bavail * s.f_frsize / 1e9


def sweep(a):
    os.makedirs(a.out, exist_ok=True); os.makedirs(a.work, exist_ok=True)
    items = []                                           # (map, sha or None, local path or None, url or None, size)
    if a.release:
        base = a.release.rstrip("/")
        idx = os.path.join(a.work, "release-index.json"); curl(base + "/release-index.json", idx)
        for f in json.load(open(idx))["files"]:
            items.append((mapname_of(f["name"]), f["sha256"], None, base + "/" + f["name"], f["size"]))
    else:
        for p in sorted(glob.glob(os.path.join(a.paks, "*.pak"))):
            items.append((mapname_of(p), None, p, None, os.path.getsize(p)))
    items = [i for i in items if re.search(a.match, i[0], re.I)]
    first = [x for x in a.first.split(",") if x]
    items.sort(key=lambda i: (0 if i[0] in first else 1, i[0]))      # --first: these maps are tested before the rest
    done = read_results(a.results)
    if not os.path.exists(a.results):
        open(a.results, "w").write("\t".join(COLS) + "\n")
    lock = threading.Lock(); stats = {"n": 0}

    def one(it):
        m, sha, path, url, size = it
        if sha and (m, sha) in done:
            return
        tmp = None
        while mem_available_gb() < a.min_mem_gb:          # start a job only while the host has memory to spare
            time.sleep(10)
        try:
            if url:
                while free_gb(a.work) < a.floor_gb + size / 1e9 + 0.2 * a.jobs:
                    time.sleep(20)
                tmp = os.path.join(a.work, os.path.basename(url)); curl(url, tmp); path = tmp
                if sha256(path) != sha:
                    raise RuntimeError("sha256 mismatch")
            else:
                sha = sha256(path)
                if (m, sha) in done: return
            r = test_pak(path, m, game_of(m), a.secs, a.out, a.cpus, a.mem, a.shares, a.runs, a.wall, a.fps, a.tag, a.image, not a.no_early_stop)
        except Exception as e:                           # a broken download is a tool fault, not a map verdict
            r = dict(map=m, sha256=sha or "", game=game_of(m), secs=a.secs, runs=0, start="TOOL-ERROR", verdict="ERROR",
                     reason=str(e)[:100], kills=0, deaths=0, pickups=0, captures=0, rounds=0, lost_share=0, speed=0,
                     time=time.strftime("%Y-%m-%dT%H:%M:%S"))
        finally:
            if tmp and os.path.exists(tmp): os.remove(tmp)    # disk: one pak per job at a time
        with lock:
            open(a.results, "a").write(row(r) + "\n"); stats["n"] += 1
            print("%-28s %-10s %s" % (m, r["verdict"], r.get("reason", "")), flush=True)

    jobs = min(a.jobs, max(1, int(a.max_cpus // a.cpus)))
    with cf.ThreadPoolExecutor(jobs) as ex:
        list(ex.map(one, items))
    print("done: %d tested, %d skipped (same map+sha256)" % (stats["n"], len(items) - stats["n"]))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sp = ap.add_subparsers(dest="cmd", required=True)
    for n in ("run", "sweep"):
        s = sp.add_parser(n)
        s.add_argument("--secs", type=int, default=600); s.add_argument("--cpus", type=float, default=1); s.add_argument("--fps", type=int, default=30)
        s.add_argument("--mem", default="4g"); s.add_argument("--shares", type=int, default=128)
        s.add_argument("--runs", type=int, default=4); s.add_argument("--no-early-stop", action="store_true"); s.add_argument("--tag", default="", help="suffix of the container names (two sweeps at once)"); s.add_argument("--image", default=IMAGE); s.add_argument("--wall", type=int, default=900)
        s.add_argument("--out", default="res")
    r = sp.choices["run"]; r.add_argument("--pak", required=True); r.add_argument("--map"); r.add_argument("--game")
    w = sp.choices["sweep"]
    w.add_argument("--paks"); w.add_argument("--release"); w.add_argument("--match", default=".")
    w.add_argument("--jobs", type=int, default=10); w.add_argument("--max-cpus", type=float, default=10)
    w.add_argument("--results", default="results.tsv"); w.add_argument("--work", default="work")
    w.add_argument("--first", default=""); w.add_argument("--floor-gb", type=float, default=20); w.add_argument("--min-mem-gb", type=float, default=6)
    rp = sp.add_parser("replay", help="run ONE match with the exact settings of a recorded run")
    rp.add_argument("--pak", required=True); rp.add_argument("--map"); rp.add_argument("--bots", type=int, default=6)
    rp.add_argument("--start-frame", type=int, default=60); rp.add_argument("--secs", type=int, default=600)
    rp.add_argument("--fps", type=int, default=30); rp.add_argument("--image", default=IMAGE); rp.add_argument("--out", default="replay")
    j = sp.add_parser("judge"); j.add_argument("log"); j.add_argument("--type", default="FR")
    a = ap.parse_args()
    if a.cmd == "judge":
        r = judge(open(a.log, errors="replace"), a.type); print(json.dumps(r, indent=1)); return
    if a.cmd == "replay":
        os.makedirs(a.out, exist_ok=True); m = a.map or mapname_of(a.pak); g = game_of(m)
        log = os.path.join(a.out, "%s-replay.log" % m)
        rc, wall, url, mb = run_container("ut4hl-replay-" + re.sub(r"[^A-Za-z0-9_.-]", "_", m), a.pak, m, g, a.secs, 1, "3g", 128, log, 900,
                                          bots=a.bots, fps=a.fps, start_frame=a.start_frame, image=a.image)
        print(json.dumps(judge(open(log, errors="replace"), type_of(g)), indent=1, default=str)); return
    if a.cmd == "sweep":
        if bool(a.paks) == bool(a.release): ap.error("give --paks DIR or --release URL")
        return sweep(a)
    os.makedirs(a.out, exist_ok=True)
    m = a.map or mapname_of(a.pak); g = a.game or game_of(m)
    res = test_pak(a.pak, m, g, a.secs, a.out, a.cpus, a.mem, a.shares, a.runs, a.wall, a.fps, a.tag, a.image, not a.no_early_stop)
    print("\t".join(COLS)); print(row(res))
    sys.exit(0 if res["verdict"] in ("PASS", "LOAD-OK") else 4 if res["verdict"] == "NOTJUDGED" else 3)


if __name__ == "__main__":
    main()
