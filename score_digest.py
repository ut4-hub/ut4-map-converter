"""score_digest.py <client stdout.log> [--min-path-share 0.05]: verdict line of a Flag Run bot match (batch59_score_check.sh).

Reads the `getall` samples the match logged (team scores, flag state, holding pawn, bot GoalString) and prints ONE line:

  SCORE-CHECK OK captures=N ...            at least one flag capture (a team score rose and a player has FlagCaptures)
  SCORE-CHECK OK captures=0 route=yes ...  no capture in the time, but the flag was picked up and its carrier was
                                           sent to the enemy base by the path network (defenders simply held)
  SCORE-CHECK FAIL attackers never leave their start ... | FAIL nobody moves ...
                                           kills 0, no pickup, and >= 2 bots that lived half the match stood within 400 uu
                                           of where they were first seen (DM: all of them); the checker re-runs it once
  SCORE-CHECK FAIL <why> ...               no pickup / bots have no route (their goals are "Lost, wander randomly..."
                                           and never a path-driven one) / the match never ran

  SCORE-CHECK NOTJUDGED flag-late: ...     Flag Run: the flag appeared after the match start and only round 1 was seen
                                           (exit 4; see the comment in digest())

Calibration (stock FR-Fort, 6 bots, published client, 2026-12-25): first capture after 60 game seconds, 2-3 in 240 s;
path-driven goals are > 50 % of the goal samples and "Lost" never appears.  FR-andAction with unusable nav data:
"Lost" 32 % of the samples, path-driven 0.  Exit code 0 = OK, 3 = FAIL.  Pure Python; `python3 test_score_digest.py`.
"""
import re, sys

PATH_GOALS = ("Head to enemy base", "Attack enemy base", "Get inventory", "Get super pickup", "Go to defense point",
              "Initial rush", "Go to rally", "Get flag (via", "Find flag carrier", "Fallback to better pickup",
              "Camp dropped flag", "Wander to inventory",
              # CTF (stock CTF-TitanPass, 2026-12-25): the squad's objective goals are routed by the path network too
              "Attack objective", "Return to base with enemy flag", "Find friendly flag carrier")
STILL_UU = 400.0
CARRY_GOALS = ("Head to enemy base with flag", "Go to rally", "Wait for teammates", "Return to base with enemy flag")


def digest(lines, min_path_share=0.05, typ="FR", min_kills=3):
    cur = None; scores = {}; maxscore = 0; caps = {}; kills = {}; held = 0; pickups = 0; last_state = {}
    bot_pawns = set(); goals = 0; lost = 0; pathg = 0; carry_route = 0; samples = 0; inprog = 0; hp = None; bot_pawn = {}; rounds = set()
    objs = {"spawner": set(), "delivery": set(), "base": set()}; flags = set(); lastframe = 0; gs = {}
    flags_now = set(); flags_max = 0     # flag objects alive in ONE sample (Flag Run: 1; a second spawner's flag would make 2)
    flag_first = None                    # (sample number, game second) of the first sample that had a flag object
    pos = {}                             # bot pawn -> its capsule position in every sample it was alive in
    lost_bots = set(); lost_at = []      # where the "Lost" bots stand (the sample's capsule positions come after its GoalStrings)
    for line in lines:
        if "commandline=" in line:
            continue
        m = re.search(r'CsvExecCommand : (.*)" \[Frame (\d+)\]', line)
        if m:
            cur = m.group(1); lastframe = max(lastframe, int(m.group(2)))
            if cur.startswith("getall UTCarriedObject ObjectState"):
                samples += 1; hp = None; lost_bots = set(); flags_now = set()
            continue
        if cur is None:
            continue
        m = re.search(r"\]\d+\) (\w+) \S+PersistentLevel\.(\S+?)\.(\w+) = (.*)$", line)
        if not m:
            continue
        cls, obj, prop, val = m.groups(); val = val.strip()
        ref = val.split("PersistentLevel.")[-1].rstrip("'") if "PersistentLevel." in val else val
        if prop == "MatchState" and val == "InProgress":
            inprog += 1
        elif prop == "CTFRound":
            rounds.add(val)
        elif prop == "Score" and cls == "UTTeamInfo":
            try: scores[obj] = max(scores.get(obj, 0), int(float(val)))
            except ValueError: pass
        elif prop == "Kills" and cls.startswith("UTPlayerState"):
            try: kills[obj] = max(kills.get(obj, 0), int(val))
            except ValueError: pass
        elif prop == "FlagCaptures":
            try: caps[obj] = max(caps.get(obj, 0), int(val))
            except ValueError: pass
        elif prop == "bHidden":          # one-time `getall UTGameObjective bHidden`: which objective actors the world holds
            k = "spawner" if "BlitzFlagSpawner" in cls else "delivery" if "BlitzDeliveryPoint" in cls else "base" if "FlagBase" in cls else None
            if k: objs[k].add(obj)
        elif prop in ("DeliveryPoint", "FlagSpawner") and "GameState" in cls:   # the pair the Flag Run game state uses
            gs[prop] = ref
        elif prop == "ObjectState":
            flags.add(obj); flags_now.add(obj); flags_max = max(flags_max, len(flags_now))
            if flag_first is None: flag_first = (samples, lastframe // 30)
            if val == "Held":
                held += 1
        elif prop == "HoldingPawn":
            if val != "None":
                hp = ref
            if last_state.get(obj) != ref and val != "None": pickups += 1
            last_state[obj] = ref
        elif cls == "CapsuleComponent" and prop == "RelativeLocation":
            pw = obj.split(".")[0]
            if pw in lost_bots or pw in bot_pawns:
                v = re.findall(r"=(-?[\d.]+)", val)[:3]
                if len(v) == 3:
                    xyz = tuple(float(x) for x in v)
                    if pw in lost_bots: lost_at.append((lastframe // 30, pw, xyz))
                    if pw in bot_pawns: pos.setdefault(pw, []).append(xyz)
        elif cls.startswith("UTBot") and prop == "Pawn":
            bot_pawn[obj] = ref; bot_pawns.add(ref)
        elif cls.startswith("UTBot") and prop == "GoalString":
            goals += 1
            if val.startswith("Lost, wander"):
                lost += 1; lost_bots.add(bot_pawn.get(obj))
            if any(val.startswith(g) for g in PATH_GOALS): pathg += 1
            if hp and bot_pawn.get(obj) == hp and any(val.startswith(g) for g in CARRY_GOALS): carry_route += 1
    ncap = sum(caps.values()); teamscore = sum(scores.values())
    nk = sum(kills.values())
    info = "captures=%d team_score=%d kills=%d pickups=%d held_samples=%d/%d goals=%d lost=%d path_goals=%d carrier_route=%d rounds=%s" % (
        ncap, teamscore, nk, pickups, held, samples, goals, lost, pathg, carry_route, ",".join(sorted(rounds)) or "-")
    if any(objs.values()) or flags:      # world census (diagnostic): Flag Run = 1 spawner + 1 delivery, CTF = 2 bases; flags_seen = distinct flag objects over the match (Flag Run makes a new one per round)
        info += " spawners=%d deliveries=%d bases=%d flags_seen=%d flags_max=%d" % (len(objs["spawner"]), len(objs["delivery"]), len(objs["base"]), len(flags), flags_max)
    if gs:
        info += " gs_spawner=%s gs_delivery=%s" % (gs.get("FlagSpawner", "-"), gs.get("DeliveryPoint", "-"))
    if lost_at:                          # diagnostic: positions to project onto the saved nav mesh (nav_probe.py MAPPORT_NAVPROBE_POINTS)
        info += " lost_at=" + ";".join("%.0f,%.0f,%.0f" % p for _, _, p in lost_at[:12])
    # bots that stood still: a pawn alive in at least half of the samples (and >= 6) that never got STILL_UU away from
    # where it was first seen.  FR-Aquarium 2026-12-25 (2 of 7 matches, old and new pak alike): the 3 attackers stood at
    # their start for the whole match (goal "Get inventory WeaponBase_C_2"), kills 0, no pickup = still 3-6 of 6;
    # healthy matches: 0-1 (a camping defender dies and respawns as a new pawn sooner or later).
    need = max(6, samples // 2); longlived = [p for p in pos.values() if len(p) >= need]
    still = sum(1 for p in longlived if max(sum((a - b) ** 2 for a, b in zip(q, p[0])) ** 0.5 for q in p) < STILL_UU)
    info += " still=%d/%d" % (still, len(longlived))
    if flag_first and flag_first[0] > 1:
        info += " flag_from_s=%d" % flag_first[1]
    info += " last_game_s=%d" % (lastframe // 30)
    if inprog == 0 or samples == 0:
        return False, "SCORE-CHECK FAIL match never in progress (no samples) " + info
    if typ != "DM" and ncap > 0 and teamscore > 0:
        return True, "SCORE-CHECK OK " + info
    if goals and pathg < min_path_share * goals:
        return False, "SCORE-CHECK FAIL bots have no route (path-driven goals %d of %d, Lost %d): navigation data unusable " % (pathg, goals, lost) + info
    # Flag Run, the flag did not exist yet when the match started (the author's InitialSpawnDelay on the flag spawner:
    # FR-CastleRush 13 s, FR-Avast 20 s; the gate's match starts < 10 s after the map load).  A squad takes its flag once,
    # when it is initialised (UTAsymCTFSquadAI::Initialize, again at every round start): in round 1 all squads have
    # Flag = None and run the base squad logic - no squad goal, a carrier is never routed.  From round 2 on they play
    # (FR-CastleRush, 540 s: round 1 as described, capture in round 2).  So round 1 alone is no verdict: exit 4,
    # the checker repeats the match over two rounds (batch59_score_decide.sh score_env).
    if typ == "FR" and flag_first and flag_first[0] > 1 and carry_route == 0 and len(rounds) <= 1:
        return None, "SCORE-CHECK NOTJUDGED flag-late: no flag until game second %d (flag spawner InitialSpawnDelay), squads have no flag in round 1 " % flag_first[1] + info
    # nobody fights and bots stand where they started: not a verdict on the map's data until it repeats (the checker
    # runs the match once more; batch59_score_decide.sh score_again / score_final)
    if nk == 0 and typ == "DM" and len(longlived) >= 2 and still == len(longlived):
        return False, "SCORE-CHECK FAIL nobody moves (%d of %d bots within %d uu of their first position, kills 0) " % (still, len(longlived), STILL_UU) + info
    if nk == 0 and typ != "DM" and held == 0 and still >= 2:
        return False, "SCORE-CHECK FAIL attackers never leave their start (%d of %d bots within %d uu of their first position, kills 0, no pickup) " % (still, len(longlived), STILL_UU) + info
    if typ == "DM":
        if nk >= min_kills:
            return True, "SCORE-CHECK OK " + info
        return False, "SCORE-CHECK FAIL bots path but only %d kills (need %d): they do not meet " % (nk, min_kills) + info
    if held == 0:
        return False, "SCORE-CHECK FAIL flag never picked up " + info
    if carry_route > 0:
        return True, "SCORE-CHECK OK route=yes (no capture in the time; carrier was routed to the enemy base) " + info
    return False, "SCORE-CHECK FAIL flag picked up but its carrier was never routed to the enemy base " + info


if __name__ == "__main__":
    mps = float(sys.argv[sys.argv.index("--min-path-share") + 1]) if "--min-path-share" in sys.argv else 0.05
    typ = sys.argv[sys.argv.index("--type") + 1] if "--type" in sys.argv else "FR"
    ok, line = digest(open(sys.argv[1], errors="replace"), mps, typ)
    print(line); sys.exit(4 if ok is None else 0 if ok else 3)
