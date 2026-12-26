"""test_headless.py: headless.judge / analysis on saved server logs (testdata/*.log.gz, trimmed to the getall samples and the
crash lines of real matches, 2026-12-25).  `python3 -m unittest test_headless -v` in tools/gametest."""
import gzip, os, shutil, subprocess, sys, time, unittest
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import analysis, headless

D = os.path.join(os.path.dirname(os.path.abspath(__file__)), "testdata")


def log(name):
    return list(gzip.open(os.path.join(D, name + ".log.gz"), "rt"))


class RemoteHeat(unittest.TestCase):
    def test_max_temp(self):                                # the sensor command prints millidegrees; nothing readable = None
        import headless_remote as R
        self.assertEqual(R.max_temp("61000\n86500\n"), 86.5); self.assertIsNone(R.max_temp("")); self.assertIsNone(R.max_temp("n/a\n"))

    def test_start_rules(self):                             # no start above the start temperature, unreadable, held, paused or at the cap
        import headless_remote as R
        self.assertTrue(R.may_start(80.0, 85, False, [], 1, 2))
        self.assertFalse(R.may_start(85.0, 85, False, [], 0, 2)); self.assertFalse(R.may_start(None, 85, False, [], 0, 2))
        self.assertFalse(R.may_start(70.0, 85, True, [], 0, 2)); self.assertFalse(R.may_start(70.0, 85, False, ["x"], 0, 2))
        self.assertFalse(R.may_start(70.0, 85, False, [], 2, 2))


class Roles(unittest.TestCase):
    def test_basilica_rounds(self):                         # 10 bots, 5 per team: odd rounds team 0 attacks, even rounds team 1; both leave their rooms
        import rounds
        rs = rounds.rounds(log("basilica_roles"))
        self.assertEqual([r["att"] for r in rs], ["0", "1", "0", "1"])
        self.assertEqual([r["teams"]["0"]["cap"] for r in rs][:3], [1, 0, 1]); self.assertEqual([r["teams"]["1"]["cap"] for r in rs][:2], [0, 1])
        self.assertTrue(all(v["left"] == v["bots"] == 5 for r in rs for v in r["teams"].values()))
        self.assertTrue(rounds.summary(log("basilica_roles")).startswith("R1@30s att=0 [t0 left 5/5"))

    def test_no_team_data(self):                            # old logs have no team lines: said so, never a guess
        import rounds
        self.assertEqual(rounds.summary(log("fort_pass")), "teams n/a")

    def test_judge_carries_roles(self):
        self.assertIn("att=", headless.judge(log("basilica_roles"), "FR")["roles"])


class Judge(unittest.TestCase):
    def test_stock_fort_passes(self):                       # stock FR-Fort, 6 bots, 600 s: 3 captures
        r = headless.judge(log("fort_pass"), "FR")
        self.assertEqual(r["verdict"], "PASS"); self.assertEqual((r["captures"], r["kills"], r["deaths"]), (3, 20, 21))
        self.assertLess(r["env_share"], 0.2)

    def test_soundwave_crash_names_the_asset(self):         # FR-Loh-IV: client-cooked SoundWave read by the server
        r = headless.judge(log("loh4_soundwave_crash"), "FR")
        self.assertEqual(r["verdict"], "CRASH")
        self.assertIn("Array.h:1311", r["reason"]); self.assertIn("A_Wind_Open02.uasset", r["reason"])

    def test_serial_size_crash(self):                       # FR-Diofra: same fault, second symptom
        r = headless.judge(log("diofra_serialsize_crash"), "FR")
        self.assertEqual(r["verdict"], "CRASH"); self.assertIn("Serial size mismatch", r["reason"])
        self.assertIn("A_Elevator_Stone01_CloseStart", r["reason"])

    def test_end_of_match_crash_is_not_a_map_fault(self):   # NumRounds 2: the engine's navmesh save asserts after the match
        r = headless.judge(log("match_end_crash"), "FR")
        self.assertNotEqual(r["verdict"], "CRASH"); self.assertTrue(r["end_crash"]); self.assertEqual(r["verdict"], "NO-CAPTURE")

    def test_locked_door(self):                             # FR-Theatre: 3 attackers stand at a team door for 252 s
        r = headless.judge(log("theatre_door"), "FR")
        self.assertEqual(r["verdict"], "DOOR"); self.assertIn("BP_TeamDoor", r["reason"])

    def test_falls(self):                                   # FR-Megapheus-v01: 25 deaths, 0 kills
        r = headless.judge(log("megapheus_falls"), "FR")
        self.assertEqual(r["verdict"], "FALLS"); self.assertEqual((r["env_deaths"], r["deaths"]), (25, 25))

    def test_stuck_bots_next_to_a_door(self):               # FR-Morbias: attackers stand still at their team door, flag never held
        r = headless.judge(log("morbias_lost"), "FR")
        self.assertEqual(r["verdict"], "STUCK"); self.assertIn("nearest door", r["reason"]); self.assertGreater(r["lost_share"], 0.15)

    def test_same_rules_as_score_digest(self):              # one rule set for client and server logs
        import score_digest
        ok, line = score_digest.digest(iter(log("fort_pass")))
        self.assertTrue(ok); self.assertIn("captures=3", line)


class Analysis(unittest.TestCase):
    def test_door_positions_and_killz(self):
        p = analysis.parse(log("theatre_door"))
        self.assertEqual(len(p["doors"]), 5); self.assertAlmostEqual(p["killz"], -508.1, 1)

    def test_stuck_ignores_holding_defenders(self):
        st = analysis.stuck(analysis.parse(log("theatre_door")))
        self.assertTrue(any(x["holding"] for x in st)); self.assertEqual(sum(1 for x in st if not x["holding"]), 3)


class Plumbing(unittest.TestCase):
    def test_command_line_fits(self):
        for secs in (300, 600, 900):
            self.assertLess(sum(len(a) + 1 for a in headless.server_args("/Game/X", "FlagRun", secs)), headless.MAX_CMDLINE)

    def test_runs_differ(self):                             # the same settings give the same match (measured), so runs must differ
        v = [tuple(sorted(headless.variant(i).items())) for i in range(4)]
        self.assertEqual(len(set(v)), 4)

    def test_blitz_runs_have_10_bots(self):                 # 6 bots skip the round-setup intermission: one team has no pawn in round 1
        v = [headless.variant(i, "FR") for i in range(4)]
        self.assertEqual({x["bots"] for x in v}, {10})
        self.assertEqual(len({x["start_frame"] for x in v}), 4)
        self.assertGreaterEqual(min(headless.variant(i, "FR")["bots"] for i in range(8)), 8)

    def test_bots_of_log(self):
        import tempfile
        with tempfile.NamedTemporaryFile("w", suffix=".log", delete=False) as f:
            f.write("LogInit: Command line: ?BotFill=8?x\n")
        self.assertEqual(headless.bots_of_log(f.name, 6), 8)
        self.assertEqual(headless.bots_of_log("/nonexistent.log", 6), 6)

    def test_game_of(self):
        self.assertEqual([headless.game_of(x) for x in ("FR-Fort", "CTF-Face", "DM-Deadfall", "Dm-Mantle")], ["FlagRun", "CTF", "DM", "DM"])


class Types(unittest.TestCase):
    """a map of another mode is not judged as a Flag Run map any more (game_of used to answer FlagRun for everything but CTF and DM)"""
    def test_every_catalog_type(self):
        want = {"FlagRun": ("FlagRun", "FR", "PASS"), "CTF": ("CTF", "CTF", "PASS"), "Deathmatch": ("DM", "DM", "PASS"),
                "TeamDeathmatch": ("TeamDeathmatch", "DM", "PASS"), "Duel": ("Duel", "DM", "PASS"), "Elimination": ("Elimination", "DM", "PASS"),
                "Domination": ("Domination", "LOADOK", "LOAD-OK"), "BombingRun": ("BombingRun", "LOADOK", "LOAD-OK"),
                "Assault": ("Assault", "LOADOK", "LOAD-OK"), "Clutch": ("Clutch", "LOADOK", "LOAD-OK"), "KnockOut": ("KnockOut", "LOADOK", "LOAD-OK"),
                "BunnyTrack": ("BunnyTrack", "LOADOK", "LOAD-OK"), "Misc": ("Misc", "LOADOK", "LOAD-OK")}
        for t, (g, typ, good) in want.items():
            self.assertEqual(headless.game_of("X-Whatever", t), g, t); self.assertEqual(headless.type_of(g), typ, t); self.assertEqual(headless.good_verdict(g), good, t)

    def test_index_beats_the_prefix_and_unknown_is_not_flagrun(self):
        self.assertEqual(headless.game_of("DM-1v1-Shaft-b03", "Duel"), "Duel"); self.assertEqual(headless.game_of("DM-Cannon-DOM", "Domination"), "Domination")
        self.assertEqual([headless.game_of(x) for x in ("AS-Bakara-2021", "BT-2P-DualRun", "BR-Anubis", "CL-ArchWays-B009", "KO-AW-BigTop-v8", "DOM-X", "Tdm-Y", "iCTF-Gauss")],
                         ["Assault", "BunnyTrack", "BombingRun", "Clutch", "KnockOut", "Domination", "TeamDeathmatch", "CTF"])
        self.assertEqual(headless.game_of("Hitscan Simulator"), "Misc"); self.assertEqual(headless.game_of("FR-Fort"), "FlagRun")

    def test_score_steps_and_the_unearned_start_score(self):
        import score_steps
        def sample(n, scores, caps, obj, state="InProgress"):
            L = ["[2026.12.26-04.00.00:000][%d]%d) UTTeamInfo /G.M:UTTeamInfo_%d.Score = %d" % (n, i, i, v) for i, v in enumerate(scores)]
            L.append("[2026.12.26-04.00.00:001][%d]0) UTPlayerState /G.M:UTPlayerState_1.FlagCaptures = %d" % (n, caps))
            L.append("[2026.12.26-04.00.00:002][%d]0) UTCarriedObject /G.M:F_1.ObjectState = %s" % (n, obj))
            L.append("[2026.12.26-04.00.00:003][%d]0) UTGameState /G.M:G_1.MatchState = %s" % (n, state))
            return L
        L = sample(1, [0, 3], 0, "Home") + sample(2, [0, 4], 0, "Held") + sample(3, [3, 4], 1, "Held") + sample(4, [3, 4], 1, "Home")
        self.assertEqual(score_steps.start_score(L), 3)
        st = score_steps.steps(L)
        self.assertEqual([(x["delta"], x["kind"]) for x in st], [(1, "timeout"), (3, "delivery")])
        self.assertEqual(score_steps.steps(sample(1, [0, 3], 0, "Home") + sample(2, [3, 3], 0, "Home"))[0]["kind"], "round won without capture")

    def test_route_proof_judges_deliveries_and_a_stopped_carrier(self):
        import routeproof
        def sample(n, scores, caps, obj, hold=None, pos=None):
            L = ["[2026.12.26-04.00.00:000][%d]%d) UTTeamInfo /G.M:UTTeamInfo_%d.Score = %d" % (n, i, i, v) for i, v in enumerate(scores)]
            L.append("[2026.12.26-04.00.00:001][%d]0) UTPlayerState /G.M:UTPlayerState_1.FlagCaptures = %d" % (n, caps))
            L.append("[2026.12.26-04.00.00:002][%d]0) UTCarriedObject /G.M:F_1.ObjectState = %s" % (n, obj))
            if hold:
                L.append("[2026.12.26-04.00.00:003][%d]0) UTCarriedObject /G.M:G.M:PersistentLevel.F_1.HoldingPawn = /X.DefaultCharacter_C'/G.M:PersistentLevel.DefaultCharacter_C_%s'" % (n, hold))
                L.append("[2026.12.26-04.00.00:004][%d]5) CapsuleComponent /G.M:PersistentLevel.DefaultCharacter_C_%s.CollisionCylinder.RelativeLocation = (X=%d.0,Y=2.0,Z=3.0)" % (n, hold, pos))
            return L
        ok = sample(1, [0, 0], 0, "Held", "11", 100) + sample(2, [3, 0], 1, "Home")
        self.assertEqual(routeproof.judge(ok)["verdict"], "ROUTE-OK")
        stop = sample(1, [0, 0], 0, "Held", "11", 100) + sample(2, [0, 0], 0, "Held", "11", 110) + sample(3, [0, 0], 0, "Held", "11", 105)
        r = routeproof.judge(stop); self.assertEqual(r["verdict"], "ROUTE-STOP"); self.assertTrue(r["stopped"])
        move = sample(1, [0, 0], 0, "Held", "11", 100) + sample(2, [0, 0], 0, "Held", "11", 5000)
        self.assertEqual(routeproof.judge(move)["verdict"], "ROUTE-NO-DELIVERY")
        self.assertEqual(routeproof.judge(sample(1, [0, 0], 0, "Home") + sample(2, [0, 0], 0, "Home"))["verdict"], "NO-CARRY")

    def test_author_path_finds_the_route_with_the_smallest_jump(self):
        import author_path
        def node(i, paths, pois, specs=()):
            return {"id": "UTPathNode_%d" % i, "props": {"Paths": paths, "POIs": [{"$ref": q} for q in pois]}, "sub": list(specs)}
        spec = lambda i, rz, js: {"id": "Spec_%d" % i, "class": "/Script/UnrealTournament.UTReachSpec_HighJump", "props": {"RequiredJumpZ": rz, "JumpStart": js}}
        P = lambda e, sp=None: dict(End={"$ref": "UTPathNode_%d" % e}, **({"Spec": {"$ref": "Spec_%d" % sp}} if sp is not None else {}))
        nav = {"objects": [{"class": "UTRecastNavMesh", "sub": [
            node(0, [], ["UTBlitzDeliveryPoint_1"]),
            node(1, [P(2), P(0, 7)], ["UTBlitzFlagSpawner_1"], [spec(7, 950.0, {"X": 5.0, "Y": 6.0, "Z": 7.0})]),
            node(2, [P(0, 8)], [], [spec(8, 1200.0, {"X": 1.0, "Y": 1.0, "Z": 1.0})])]}]}
        g = author_path.A.graph(nav)
        r = author_path.route(g, "UTBlitzFlagSpawner", "UTBlitzDeliveryPoint")
        self.assertTrue(r["reachable"]); self.assertEqual(int(r["bottleneck"]), 950)
        self.assertEqual([(a, b) for a, b, _ in r["hops"]], [("UTPathNode_1", "UTPathNode_0")])
        self.assertTrue(r["hops"][0][2].startswith("HighJump/950"))

    def test_there_is_no_default_image(self):          # the helper ran the released image when gametest/IMAGE was not read: sound crashes counted as map faults
        self.assertEqual(headless.IMAGE, "")
        with self.assertRaises(SystemExit): headless.need_image("")
        self.assertEqual(headless.need_image("x:fix2"), "x:fix2")
        with self.assertRaises(SystemExit): headless.run_container("n", None, "FR-A", "FlagRun", 10, 1, "1g", 128, "/dev/null", 10)
        self.assertEqual(subprocess.run([sys.executable, os.path.join(os.path.dirname(os.path.abspath(__file__)), "headless_daemon.py"), "--home", "/nonexistent-x", "--once"],
                                        capture_output=True).returncode, 1)

    def test_server_game_alias_and_duel_player_count(self):
        self.assertEqual([headless.server_game(g) for g in ("FlagRun", "CTF", "DM", "TeamDeathmatch", "Duel", "Elimination", "BunnyTrack")],
                         ["FlagRun", "CTF", "DM", "TDM", "DUEL", "DM", "DM"])
        self.assertIn("?Game=TDM?", headless.server_args("/Game/X", "TeamDeathmatch", 60)[1])

    def test_load_ok_is_a_verdict_of_its_own(self):
        r = headless.judge(log("fort_pass"), "LOADOK")          # a match with kills and movement
        self.assertEqual(r["verdict"], "LOAD-OK"); self.assertNotEqual(r["verdict"], "PASS")
        r = headless.judge(log("megapheus_falls"), "LOADOK")    # deaths without a killer stay FALLS
        self.assertEqual(r["verdict"], "FALLS")
        r = headless.judge(log("loh4_soundwave_crash"), "LOADOK")
        self.assertEqual(r["verdict"], "CRASH")

    def test_load_ok_is_routed_apart_from_phase3(self):
        import headless_daemon
        self.assertEqual(headless_daemon.classify(dict(verdict="LOAD-OK")), ("load-ok", "loadok"))
        self.assertEqual(headless_daemon.CLASS_OF["PASS"][1], "phase3")


class GraphCmp(unittest.TestCase):
    def test_sign_test(self):
        import graphcmp
        self.assertAlmostEqual(graphcmp.sign_p(8, 1), 0.0390625); self.assertEqual(graphcmp.sign_p(0, 0), 1.0)
        self.assertAlmostEqual(graphcmp.sign_p(5, 0), 0.0625)




class DaemonRules(unittest.TestCase):
    def setUp(self):
        import tempfile, headless_daemon
        self.D = headless_daemon; self.tmp = tempfile.mkdtemp()
        a = type("A", (), dict(home=self.tmp, image="x", jobs=1, secs=600, cpus=1, mem="3g", fps=30, screen_fps=20, spot_pct=0, wall=900, min_mem_gb=6,
                               floor_gb=20, keep_margin_gb=8, poll=1, once=True, events="", pak_roots="", reconcile_secs=0))()
        self.d = headless_daemon.Daemon(a)

    def queue(self, *es):
        with open(self.d.p("queue", "queue.jsonl"), "w") as f:
            for e in es: f.write(__import__("json").dumps(e) + "\n")

    def test_classes(self):
        c = self.D.classify
        self.assertEqual(c(dict(verdict="PASS")), ("pass", "phase3")); self.assertEqual(c(dict(verdict="DOOR")), ("door", "phase3"))
        self.assertEqual(c(dict(verdict="CRASH", reason="Array.h:1311 | reading RestrictedAssets/Audio/Ambient/X.uasset")), ("crash-soundwave", "trouble"))
        self.assertEqual(c(dict(verdict="CRASH", reason="SIGSEGV")), ("crash-other", "trouble"))
        self.assertEqual(c(dict(verdict="FAIL", reason="bots have no route (path-driven goals 0 of 144)")), ("no-route", "trouble"))
        self.assertEqual(c(dict(verdict="FAIL", reason="flag never held, no kills")), ("never-held", "trouble"))
        self.assertEqual(c(dict(verdict="FAIL", reason="flag never held, no kills", doors_n=3, nav_team=0)), ("nav-links", "trouble"))
        self.assertEqual(c(dict(verdict="INFRA")), ("error", "trouble"))

    def test_newest_pak_of_a_map_wins_and_published_do_not_supersede(self):
        e = lambda m, s, ts, **k: dict(map=m, sha256=s * 64, pak="/x", ts=ts, **k)
        self.queue(e("FR-A", "a", "1"), e("FR-A", "b", "2"), e("FR-A", "c", "0", all=True))
        todo = self.d.todo("img")
        self.assertEqual(sorted(t[2]["sha256"][0] for t in todo), ["b", "c"])      # a was superseded, c is a published one

    def test_a_table_row_older_than_its_result_is_made_again(self):
        import json, headless
        sha = "d" * 64; e = dict(map="FR-D", sha256=sha, pak="/x", ts="1")
        self.queue(e)
        res = dict(map="FR-D", sha256=sha, sample_v=headless.SAMPLE_VERSION, judge_v=headless.JUDGE_VERSION, image_id="img", verdict="WEAK", runs="PASS(8b)", **{"class": "weak"}, route="phase3", reason="", time="2026-12-26T00:01:11Z")
        json.dump(res, open(self.d.result_path(e), "w"))
        def table(t): open(self.d.tsv, "w").write("map\tsha256\n" + "\t".join(["FR-D", sha] + ["x"] * 13 + [t]) + "\n")
        table("2026-12-25T23:37:22Z")                                       # the CRASH row of the earlier run is still there: stale
        self.assertEqual([t[1] for t in self.d.todo("img")], ["rejudge"])
        table("2026-12-26T00:01:12Z")                                       # row and result agree: nothing to do
        self.assertEqual(self.d.todo("img"), [])

    def _screen(self, verdicts, spot=0, sha="f" * 64, **ek):
        """play the screening with a fake test_pak: verdicts = {fps: verdict}; returns (row, list of fps played)"""
        import headless
        played = []
        def fake(pak, m, g, secs, out, cpus, mem, shares, runs, wall, fps, tag, image, stop_early=True):
            played.append(fps); return dict(verdict=verdicts[fps], fps=fps, reason="")
        old = headless.test_pak; headless.test_pak = fake; self.d.a.spot_pct = spot
        try: row = self.d.screened("/x.pak", dict(map="FR-A", sha256=sha, **ek))
        finally: headless.test_pak = old
        return row, played

    def test_screening_at_the_lower_rate(self):
        row, played = self._screen({20: "PASS", 30: "NO-CAPTURE"})
        self.assertEqual((row["verdict"], row["fps"], played), ("PASS", 20, [20]))            # PASS stays a 20 fps verdict
        row, played = self._screen({20: "STUCK", 30: "NO-CAPTURE"})
        self.assertEqual((row["verdict"], row["fps"], played), ("NO-CAPTURE", 30, [20, 30]))   # only the normal-rate verdict counts
        self.assertEqual(row["screen"], "20:STUCK")
        row, played = self._screen({20: "PASS", 30: "PASS"}, full=True)
        self.assertEqual(played, [30])                                                       # a release match is played at the normal rate only

    def test_spot_check_of_pass_maps(self):
        row, played = self._screen({20: "PASS", 30: "PASS"}, spot=100)
        self.assertEqual((row["verdict"], played), ("PASS", [20, 30]))
        self.assertFalse(os.path.exists(self.d.p("routing", "spot_disagree.tsv")))
        row, played = self._screen({20: "PASS", 30: "WEAK"}, spot=100)
        self.assertEqual((row["verdict"], row["fps"], row["spot_disagree"]), ("WEAK", 30, 1))
        self.assertIn("PASS@20", open(self.d.p("routing", "spot_disagree.tsv")).read())

    def test_a_sound_crash_is_repeated_once(self):
        import headless
        calls = []
        def run(seq):
            calls.clear()
            def fake(pak, m, g, secs, out, cpus, mem, shares, runs, wall, fps, tag, image, stop_early=True):
                calls.append(fps); return dict(seq[len(calls) - 1])
            old = headless.test_pak; headless.test_pak = fake; self.d.a.spot_pct = 0
            try: return self.d.screened("/x.pak", dict(map="FR-A", sha256="e" * 64, full=True))
            finally: headless.test_pak = old
        snd = dict(verdict="CRASH", fps=30, reason="LinkerLoad.cpp:5802 | reading StarterContent/Audio/Starter_Birds01.uasset: SoundWave: Serial size mismatch")
        r = run([snd, dict(verdict="PASS", fps=30, reason="")])             # clean the second time: the map's verdict is the repeat
        self.assertEqual((r["verdict"], len(calls)), ("PASS", 2)); self.assertIn("repeated once", r["reason"])
        r = run([snd, snd])                                                 # a second crash stays a CRASH, no third run
        self.assertEqual((r["verdict"], len(calls)), ("CRASH", 2)); self.assertIn("Starter_Birds01", r["reason"])
        r = run([dict(verdict="CRASH", fps=30, reason="SIGSEGV: invalid attempt to write memory")])    # another crash is not repeated
        self.assertEqual((r["verdict"], len(calls)), ("CRASH", 1))

    def test_lifts_without_lift_links_are_listed_once(self):
        r = dict(map="FR-A", sha256="a" * 64, verdict="PASS", route="phase3", time="t", reason="", **{"class": "pass"}, evidence=dict(lifts=3, nav=[5, 2, 0]))
        self.d.route(r); self.d.route(r)
        self.assertEqual(open(self.d.p("routing", "lift_links_missing.tsv")).read().count("FR-A"), 1)
        r2 = dict(r, map="FR-B", evidence=dict(lifts=3, nav=[5, 2, 7])); self.d.route(r2)
        self.assertNotIn("FR-B", open(self.d.p("routing", "lift_links_missing.tsv")).read())

    # --- memory cap by size, oom, cleanup, reconciliation -------------------------------------------------
    def test_memory_cap_by_size_and_history(self):
        import headless as h
        big = os.path.join(self.tmp, "big.pak"); small = os.path.join(self.tmp, "small.pak")
        with open(big, "wb") as f: f.truncate(h.BIG_PAK_BYTES + 1)
        with open(small, "wb") as f: f.truncate(1000)
        self.assertEqual(h.mem_for(big), "6g"); self.assertEqual(h.mem_for(small), "3g")
        self.assertEqual(h.mem_for(small, "3g", 2712), "6g")              # a map whose earlier run came near the cap
        self.assertEqual(h.mem_for(small, "3g", 431), "3g")
        self.assertEqual((h.double_mem("3g"), h.double_mem("6g"), h.double_mem("1536m")), ("6g", "12g", "3g"))

    def _fake_pak(self, name="FR-A-Recovered-LinuxNoEditor.pak", size=100):
        path = os.path.join(self.tmp, name)
        with open(path, "wb") as f: f.write(b"x" * size)
        import headless as h
        return path, h.sha256(path)

    def _run_pak(self, outcomes, mem_seen):
        import headless
        path, sha = self._fake_pak(); e = dict(map="FR-A", sha256=sha, pak=path, ts="1")
        calls = []
        def fake(pak, m, g, secs, out, cpus, mem, shares, runs, wall, fps, tag, image, stop_early=True):
            calls.append(mem); o = outcomes[len(calls) - 1]
            if o == "oom": raise headless.OomKilled(mem)
            return dict(o)
        old = headless.test_pak; headless.test_pak = fake; self.d.a.screen_fps = 0
        try: self.d.run_pak(e, "img")
        finally: headless.test_pak = old
        mem_seen.extend(calls); return self.d.load_result(e)

    def test_a_queue_line_can_name_its_cap(self):
        import headless
        path, sha = self._fake_pak(); e = dict(map="FR-A", sha256=sha, pak=path, ts="1", mem="6g"); seen = []
        def fake(pak, m, g, secs, out, cpus, mem, shares, runs, wall, fps, tag, image, stop_early=True):
            seen.append(mem); return dict(verdict="PASS", fps=30, reason="", runs=2, game_s=600, lost_share=0, kills=1, deaths=1, pickups=1, captures=1, rounds=1, speed=1)
        old = headless.test_pak; headless.test_pak = fake; self.d.a.screen_fps = 0
        try: self.d.run_pak(e, "img")
        finally: headless.test_pak = old
        self.assertEqual(seen, ["6g"])

    def test_an_oom_kill_is_repeated_once_with_twice_the_cap_and_is_never_a_verdict(self):
        seen = []
        r = self._run_pak(["oom", dict(verdict="PASS", fps=30, reason="", runs=2, game_s=600, lost_share=0, kills=1, deaths=1, pickups=1, captures=1, rounds=1, speed=1)], seen)
        self.assertEqual(seen, ["3g", "6g"]); self.assertEqual(r["verdict"], "PASS")
        self.assertIn("FR-A", open(self.d.p("routing", "oom_repeats.tsv")).read())
        seen = []
        r = self._run_pak(["oom", "oom"], seen)
        self.assertEqual(seen, ["3g", "6g"]); self.assertEqual(r["verdict"], "INFRA"); self.assertIn("killed", r["reason"])
        self.assertEqual(r["class"], "error")

    def test_a_folder_in_the_inbox_does_not_stop_the_cleanup_or_the_run(self):
        import headless
        inbox = self.d.p("inbox"); names = ["FR-B-%s.pak" % ("1" * 12), "FR-C-%s.pak" % ("2" * 12), "FR-D-%s.pak" % ("3" * 12)]
        os.mkdir(os.path.join(inbox, names[0]))                                      # docker made it where the mounted file was missing
        for n in names[1:]:
            open(os.path.join(inbox, n), "w").write("x")
        for n in names: open(self.d.p("results", n[:-4] + ".json"), "w").write("{}")
        old = headless.free_gb; headless.free_gb = lambda p: 0
        try: self.d.disk_cleanup("x")
        finally: headless.free_gb = old
        self.assertEqual(os.listdir(inbox), [])                                      # the empty folder went too, the files behind it were removed
        os.mkdir(os.path.join(inbox, names[0])); open(os.path.join(inbox, names[0], "keep"), "w").write("x")      # a folder that cannot be removed: logged, the rest goes on
        open(os.path.join(inbox, names[1]), "w").write("x"); open(self.d.p("results", names[1][:-4] + ".json"), "w").write("{}")
        headless.free_gb = lambda p: 0
        try: self.d.disk_cleanup("x")
        finally: headless.free_gb = old
        self.assertFalse(os.path.exists(os.path.join(inbox, names[1]))); self.assertIn(names[0], open(self.d.p("routing", "cleanup_errors.tsv")).read())
        shutil.rmtree(os.path.join(inbox, names[0]))

    def test_a_pak_that_is_a_folder_counts_as_missing(self):
        d = os.path.join(self.d.p("inbox"), "FR-A-%s.pak" % ("a" * 12)); os.mkdir(d)
        self.assertIsNone(self.d.pak_file(dict(map="FR-A", sha256="a" * 64, pak=d))); self.assertFalse(os.path.exists(d))

    def _events(self, *lines):
        open(self.d.p("events.log"), "w").write("".join(l + "\n" for l in lines))

    def test_reconcile_queues_done_paks_without_a_row(self):
        import headless
        root = os.path.join(self.tmp, "roots"); os.makedirs(os.path.join(root, "FR-A", "paks")); os.makedirs(os.path.join(root, "FR-B", "paks"))
        pa = os.path.join(root, "FR-A", "paks", "FR-A-Recovered-LinuxNoEditor.pak"); pb = os.path.join(root, "FR-B", "paks", "FR-B-Recovered-LinuxNoEditor.pak")
        open(pa, "w").write("alpha"); open(pb, "w").write("bravo")
        sa, sb = headless.sha256(pa), headless.sha256(pb); self.d.a.pak_roots = root; self.d.a.floor_gb = 0
        self._events("2026-12-26T09:00:00Z\tDONE FR-A rc=0 new pak " + sa[:12], "2026-12-26T09:00:01Z\tDONE FR-B rc=0 new pak " + sb[:12],
                     "2026-12-26T09:00:02Z\tGATE FR-B nav-links: graph repair queued, no bot test", "2026-12-26T09:00:03Z\tDONE-IGNORED FR-Z rc=2 lane=x",
                     "2026-12-26T09:00:04Z\tDONE FR-C rc=0 new pak " + "c" * 12)
        self.assertEqual(self.d.reconcile(), 2)
        q = {e["map"]: e for e in self.d.entries()}
        self.assertEqual(sorted(q), ["FR-A", "FR-B"]); self.assertEqual(q["FR-A"]["sha256"], sa); self.assertNotIn("note", q["FR-A"])
        self.assertIn("nav-links gate", q["FR-B"]["note"]); self.assertTrue(os.path.isfile(q["FR-B"]["pak"]))      # the gate skip is run, with its note
        log = open(self.d.p("reconcile.log")).read()
        self.assertEqual(log.count("\tqueued\t"), 2); self.assertEqual(log.count("need-pak"), 1)          # FR-C: no copy here, listed for the relay
        self.assertIn("FR-C\t" + "c" * 12, open(self.d.p("routing", "need_pak.tsv")).read())
        self.assertEqual(self.d.reconcile(), 0); self.assertEqual(open(self.d.p("reconcile.log")).read().count("need-pak"), 1)   # nothing twice
        # a pak with a row is left alone
        open(self.d.tsv, "a").write("\t".join(["FR-A", sa] + ["x"] * 14) + "\n")
        self._events("2026-12-26T09:00:00Z\tDONE FR-A rc=0 new pak " + sa[:12]); os.remove(self.d.p("queue", "queue.jsonl"))
        self.assertEqual(self.d.reconcile(), 0)

    def test_reconcile_skips_a_pak_that_a_newer_done_line_replaced(self):
        open(self.d.p("events.log"), "w").write("t1\tDONE FR-A rc=0 new pak " + "a" * 12 + "\nt2\tDONE FR-A rc=0 new pak " + "b" * 12 + "\n")
        self.assertEqual(list(self.d.done_paks()), [("FR-A", "b" * 12)])

    def test_the_note_of_a_gate_skip_reaches_result_and_row(self):
        import headless
        path, sha = self._fake_pak(); e = dict(map="FR-A", sha256=sha, pak=path, ts="1", note="nav-links gate: x")
        def fake(pak, m, g, secs, out, cpus, mem, shares, runs, wall, fps, tag, image, stop_early=True):
            return dict(verdict="PASS", fps=30, reason="", runs=2, game_s=600, lost_share=0, kills=1, deaths=1, pickups=1, captures=1, rounds=1, speed=1)
        old = headless.test_pak; headless.test_pak = fake; self.d.a.screen_fps = 0
        try: self.d.run_pak(e, "img")
        finally: headless.test_pak = old
        self.assertEqual(self.d.load_result(e)["note"], "nav-links gate: x"); self.assertIn("[nav-links gate: x]", open(self.d.tsv).read())

    def test_claim_is_exclusive_and_stale_claims_expire(self):
        ent = dict(map="FR-A", sha256="a" * 64, pak="/x")
        self.assertTrue(self.d.try_claim(ent, "host-a")); self.assertFalse(self.d.try_claim(ent, "host-b"))
        old = time.time() - 4000; os.utime(self.d.claim_path(ent), (old, old))
        self.assertTrue(self.d.try_claim(ent, "host-b")); self.d.release(ent); self.assertTrue(self.d.try_claim(ent, "host-a"))

    def test_done_key_is_skipped_and_rules_change_rejudges(self):
        import json, headless
        ent = dict(map="FR-A", sha256="a" * 64, pak="/x", ts="1")
        self.queue(ent)
        res = dict(map="FR-A", sha256="a" * 64, sample_v=headless.SAMPLE_VERSION, judge_v=headless.JUDGE_VERSION, image_id="img",
                   verdict="PASS", reason="", route="phase3", **{"class": "pass"}, time="t")
        self.D.atomic_write(self.d.result_path(ent), json.dumps(res))
        self.assertEqual([x[1] for x in self.d.todo("img")], ["rejudge"])        # no table row (lost in a race): judged again from the logs
        with open(self.d.tsv, "a") as f: f.write("FR-A\t%s\n" % ("a" * 64))
        self.assertEqual(self.d.todo("img"), [])                                  # same key: nothing to do, routing line written
        self.assertTrue(os.path.exists(self.d.p("routing", "phase3.tsv")))
        self.assertEqual(self.d.todo("other-image"), [])                          # new server image: a clean result stays
        res["runs"] = "CRASH(6b),PASS(8b)"; self.D.atomic_write(self.d.result_path(ent), json.dumps(res))
        self.assertEqual([t[1] for t in self.d.todo("other-image")], ["run"])     # ... a result with a crash in any run runs again
        res["runs"] = ""
        res["judge_v"] = "0"; self.D.atomic_write(self.d.result_path(ent), json.dumps(res))
        self.assertEqual([t[1] for t in self.d.todo("img")], ["rejudge"])         # only the rules changed: saved logs are judged again


if __name__ == "__main__":
    unittest.main()
