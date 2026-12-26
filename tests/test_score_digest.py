"""test_score_digest.py: score_digest.digest() on synthetic client logs (the getall sample format of batch59_score_check.sh).
`python3 test_score_digest.py`.  The real-log calibration (17 recorded matches, host-b 2026-12-25) is in HANDOFF-5.9.md."""
import score_digest as sd
L = "/Game/RecoveredMaps/FR-X.FR-X:PersistentLevel."


def log(nsamp, bots, kills=0, held_from=None, goal="Get inventory WeaponBase_C_2", carry_goal=None, typ="FR"):
    """bots: {i: function(sample) -> (x, y, z)}"""
    o = []
    for s in range(nsamp):
        f = 300 + 300 * s
        def cmd(c, k): o.append('LogCsvProfiler: Display: CsvExecCommand : %s" [Frame %d]' % (c, f + k))
        def val(cls, obj, prop, v): o.append("[t][%d]0) %s %s%s.%s = %s" % (f, cls, L, obj, prop, v))
        cmd("getall UTGameState MatchState", 0); val("UTFlagRunGameState", "GS_1", "MatchState", "InProgress")
        cmd("getall UTTeamInfo Score", 2); val("UTTeamInfo", "T_0", "Score", "0")
        cmd("getall UTCarriedObject ObjectState", 3); h = held_from is not None and s >= held_from
        val("UTCarriedObject", "Flag_1", "ObjectState", "Held" if h else "Home")
        cmd("getall UTCarriedObject HoldingPawn", 4); val("UTCarriedObject", "Flag_1", "HoldingPawn", ("DefaultCharacter_C'%sPawn_0'" % L) if h else "None")
        cmd("getall UTBot Pawn", 6)
        for i in bots: val("UTBotPlayer", "Bot_%d" % i, "Pawn", "DefaultCharacter_C'%sPawn_%d'" % (L, i))
        cmd("getall UTBot GoalString", 7)
        for i in bots: val("UTBotPlayer", "Bot_%d" % i, "GoalString", carry_goal if (h and i == 0 and carry_goal) else goal)
        cmd("getall UTPlayerState Kills", 8); val("UTPlayerState", "PS_0", "Kills", str(kills))
        cmd("getall CapsuleComponent RelativeLocation", 9)
        for i, fn in bots.items(): val("CapsuleComponent", "Pawn_%d.CollisionCylinder" % i, "RelativeLocation", "(X=%f,Y=%f,Z=%f)" % fn(s))
    return o


stand = lambda p: (lambda s: p); walk = lambda p: (lambda s: (p[0] + 300.0 * s, p[1], p[2]))
n = bad = 0
def t(name, got, want):
    global n, bad; n += 1
    if want not in got[1] or got[0] != want.startswith("SCORE-CHECK OK"): bad += 1; print("FAIL %s\n  got:  %s\n  want: %s" % (name, got[1], want))
# the FR-Aquarium case: 3 attackers stand at their start, 3 defenders walk to their posts; kills 0, no pickup
t("stuck", sd.digest(log(23, {0: stand((1, 2, 3)), 1: stand((50, 2, 3)), 2: stand((90, 2, 3)), 3: walk((0, 9000, 0)), 4: walk((0, 9500, 0)), 5: walk((0, 9900, 0))})),
  "SCORE-CHECK FAIL attackers never leave their start (3 of 6 bots within 400 uu of their first position, kills 0, no pickup)")
# the same standing bots, but there was fighting: the plain verdict
t("still-but-kills", sd.digest(log(23, {0: stand((1, 2, 3)), 1: stand((50, 2, 3)), 2: walk((0, 0, 0))}, kills=4)), "SCORE-CHECK FAIL flag never picked up")
# one camping bot only
t("one-still", sd.digest(log(23, {0: stand((1, 2, 3)), 1: walk((50, 2, 3)), 2: walk((0, 0, 0))})), "SCORE-CHECK FAIL flag never picked up")
# pawns seen in fewer than 6 samples do not count (a match cut short after 50 s)
t("short-lived", sd.digest(log(5, {0: stand((1, 2, 3)), 1: stand((5, 2, 3))})), "still=0/0")
# routed carrier, nobody stuck
t("route", sd.digest(log(23, {0: walk((1, 2, 3)), 1: walk((50, 2, 3))}, kills=2, held_from=5, carry_goal="Head to enemy base with flag")), "SCORE-CHECK OK route=yes")
t("carrier", sd.digest(log(23, {0: walk((1, 2, 3)), 1: walk((50, 2, 3))}, kills=2, held_from=5)), "SCORE-CHECK FAIL flag picked up but its carrier was never routed to the enemy base")
# DM: nobody moves needs ALL long-lived bots still
t("dm-nomove", sd.digest(log(23, {0: stand((1, 2, 3)), 1: stand((900, 2, 3))}), typ="DM"), "SCORE-CHECK FAIL nobody moves (2 of 2 bots within 400 uu of their first position, kills 0)")
t("dm-some-move", sd.digest(log(23, {0: stand((1, 2, 3)), 1: walk((900, 2, 3))}), typ="DM"), "SCORE-CHECK FAIL bots path but only 0 kills")
t("dm-ok", sd.digest(log(23, {0: walk((1, 2, 3)), 1: walk((900, 2, 3))}, kills=9), typ="DM"), "SCORE-CHECK OK")
# Flag Run with a delayed flag: no flag object in the first sample, single round, no routed carrier = not judged (exit 4)
def late(lines, n_without):
    out = []; seen = 0
    for l in lines:
        if "getall UTCarriedObject ObjectState" in l: seen += 1
        if seen <= n_without and ("Flag_1.ObjectState" in l or "Flag_1.HoldingPawn" in l): continue
        out.append(l)
    return out
r = sd.digest(late(log(23, {0: walk((1, 2, 3)), 1: walk((50, 2, 3))}, kills=2, held_from=5), 1))
t("late-flag", (False, r[1]), "SCORE-CHECK NOTJUDGED flag-late: no flag until game second 20"); n += 1; bad += r[0] is not None
t("late-flag-routed", sd.digest(late(log(23, {0: walk((1, 2, 3)), 1: walk((50, 2, 3))}, kills=2, held_from=5, carry_goal="Head to enemy base with flag"), 1)), "SCORE-CHECK OK route=yes")
t("late-flag-ctf", sd.digest(late(log(23, {0: walk((1, 2, 3)), 1: walk((50, 2, 3))}, kills=2, held_from=5), 1), typ="CTF"), "SCORE-CHECK FAIL flag picked up but its carrier was never routed")
print("test_score_digest: %d of %d ok" % (n - bad, n)); raise SystemExit(1 if bad else 0)
