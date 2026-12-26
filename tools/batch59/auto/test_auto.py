#!/usr/bin/env python3
"""Level A tests of the auto pipeline (offline, stdlib): python3 tools/batch59/auto/test_auto.py  - exit 0 when every case passes."""
import json, os, shutil, subprocess, sys, tempfile, time, traceback
HERE = os.path.dirname(os.path.abspath(__file__))
# the tests run with the NEUTRAL example host file (ids host-a ... host-e), never with the real one: the logical host ids come from the local file
_LOC = tempfile.mkdtemp(prefix="auto-local-"); shutil.copy(os.path.join(HERE, "..", "local", "hosts.local.env.example"), os.path.join(_LOC, "hosts.local.env"))
for _n in ("lanes.conf", "hosts.conf"): shutil.copy(os.path.join(HERE, _n + ".example"), os.path.join(_LOC, _n))
os.environ["MAPPORT_LOCAL"] = _LOC
sys.path.insert(0, HERE)
import autolib as A, bq, route, status, sync_tests, import_queues
import pak_gate as pak_gate_

CASES = []
os.environ["AUTO_QUICK_SECS"] = "0"; bq.QUICK_SECS = 0      # the fake jobs here end at once; quick_failures_... sets the real limit
def case(f): CASES.append(f); return f

def S_():
    d = tempfile.mkdtemp(prefix="auto-test-"); os.environ["AUTO_STATE"] = d; return d
def Q(S, *a):
    buf = []; rc = bq.run(S, list(a), out=buf.append); return rc, "\n".join(map(str, buf))
def put(p, text, mode="w"):
    os.makedirs(os.path.dirname(p), exist_ok=True); open(p, mode).write(text)
def mkpak(d, m, content="pak"):
    p = os.path.join(d, "recovered", m, "paks", "%s-Recovered-LinuxNoEditor.pak" % m); put(p, content); return p
def rows(S): return bq.load(S)

@case
def add_once_and_names():
    S = S_()
    assert Q(S, "add", "3", "full", "FR-Heist+", "host-a", "14", "t")[0] == 0
    rc, o = Q(S, "add", "1", "first", "FR-Heist+", "host-a", "14", "again"); assert rc == 3 and "already" in o
    for bad in ("FR bad", "-x", "FR-(1)", ".x"): assert Q(S, "add", "3", "full", bad, "host-a", "14", "t")[0] == 2, bad
    assert Q(S, "add", "3", "full", "FR-A", "host-a", "14", "t", "--env", "FINISH_MEM=34g;MAPPORT_X=1")[0] == 0
    assert Q(S, "add", "3", "full", "FR-B", "host-a", "14", "t", "--env", "PATH=/x")[0] == 2
    assert Q(S, "add", "3", "full", "FR-C", "host-a", "14", "t", "--env", "FINISH_MEM=$(rm -rf x)")[0] == 2
    assert Q(S, "add", "3", "weird", "FR-D", "host-a", "14", "t")[0] == 2

@case
def host_lists_are_a_reservation_not_a_wall():       # also: no list ranks above a Blitz job (TheObservatory at priority 0.5 behind two CTF maps, 2026-12-26)
    import status, time as _t
    S = S_()
    for m, pr in (("CTF-A", "21.1"), ("CTF-B", "21.2"), ("DM-C", "30.1"), ("FR-Theirs", "3"), ("FR-Mine", "3.5"), ("FR-Free", "4"), ("CTF-Free", "21.05"), ("CTF-Held", "21")):
        Q(S, "add", pr, "first" if pr > "2" and not m.startswith("FR") else "full", m, "host-a", "14", "t", *(["--blocked", "gate"] if m == "CTF-Held" else []))
    A.write_tsv(os.path.join(S, "hostlist.tsv"), [["CTF-A", "hb", "CTF"], ["CTF-B", "ha", "CTF"], ["DM-C", "ha", "DM"], ["FR-Theirs", "hb", "Blitz"], ["FR-Mine", "ha", "Blitz"], ["CTF-Held", "ha", "CTF"]])
    got = []
    for i in range(7):
        rc, o = Q(S, "claim", "l%d" % i, "ha", "20"); assert rc == 0, o; got.append(o.split("\t")[0])
    # every Blitz job before any list (own list's Blitz, free Blitz, the other list's Blitz); then the host's own CTF/DM list, free CTF, the other's CTF
    assert got == ["FR-Theirs", "FR-Mine", "FR-Free", "CTF-B", "DM-C", "CTF-Free", "CTF-A"], got        # Blitz: host lists ignored altogether, by priority
    hl = bq.host_lists(S); rs = sorted(rows(S), key=lambda r: bq.order_key(r, "hc", hl))                                      # a host without a list
    assert [r["map"] for r in rs][:4] == ["FR-Theirs", "FR-Mine", "FR-Free", "CTF-Free"], rs
    Q(S, "heartbeat", "l3", "ha", "1", "CTF-B", "-", "0", "1")
    p = mkpak(os.path.dirname(S) + "/x" + os.path.basename(S), "CTF-B", "zz")
    rc, o = Q(S, "done", "CTF-B", "0", "--lane", "l3", "--pak", p, "--commit", "c", "--log", "-", "--secs", "3000"); assert rc == 0, o
    t = status.build(S, _t.time())[0]; line = [x for x in t.splitlines() if x.startswith("| ha | 4 (1/2/1)")]; assert line and "| 1 of 4 | 0 | 1 |" in line[0] and "50 (last 1 maps)" in line[0], t[t.index("## Host lists"):][:600]

@case
def idle_host_alert_after_15_minutes():
    """a host that has built nothing for 15 minutes while jobs wait for it: an alert FILE and one event line, not only a line of STATUS.md; it goes away when the host builds"""
    import status
    S = S_(); Q(S, "add", "3", "full", "FR-Wait", "ha", "14", "w"); Q(S, "heartbeat", "l1", "ha", "0", "-", "-", "0", "0")
    now = time.time(); al = os.path.join(S, "alerts", "idle-host-ha")
    status.build(S, now); assert not os.path.exists(al) and os.path.exists(os.path.join(S, "idle", "ha")), os.listdir(S)       # the clock starts at the first idle round
    status.build(S, now + 14 * 60); assert not os.path.exists(al)
    txt, a = status.build(S, now + 16 * 60); assert os.path.exists(al) and "built nothing for 16 min while 1 job(s) wait" in open(al).read() and any("host ha has built nothing" in x for x in a), a
    status.build(S, now + 26 * 60); ev = open(os.path.join(S, "events.log")).read(); assert ev.count("ALERT host ha has built nothing") == 1, ev      # one event line, not one per round
    Q(S, "claim", "l1", "ha", "20"); status.build(S, now + 27 * 60)
    assert not os.path.exists(al) and not os.path.exists(os.path.join(S, "idle", "ha"))                                           # it builds again: the alert is gone

@case
def hung_bake_goes_to_another_host():
    S = S_(); Q(S, "add", "2", "full", "FR-V", "ha", "14", "t"); Q(S, "claim", "l1", "ha", "20")
    lg = os.path.join(S, "v.log"); put(lg, "x\n  BAKE-CHECK FAIL bake stopped by the watchdog: hang: log silent\n")
    rc, o = Q(S, "done", "FR-V", "1", "--lane", "l1", "--pak", "/none", "--commit", "c", "--log", lg, "--secs", "3000"); assert "requeued once" in o, o
    assert Q(S, "claim", "l1", "ha", "20")[0] == 1 and Q(S, "claim", "l2", "hb", "20")[1].startswith("FR-V\t")

@case
def oom_kill_goes_back_without_a_try():
    """a job killed for memory (rc 137, or a log that says 'Killed' / oom-kill) after it ran for a while goes back in the queue with its try returned and an OOM event, three
    times; the fourth time it takes the normal infrastructure route (FR-FudgeFactory 2026-12-26 10:44:43Z went to trouble as build-fail)"""
    S = S_(); Q(S, "add", "2", "full", "FR-O", "ha", "14", "t")
    lg = os.path.join(S, "o.log"); put(lg, "BAKE step\nKilled\n")
    for k, code in enumerate(("137", "1", "137")):
        assert Q(S, "claim", "l1", "ha", "20")[0] == 0
        rc, o = Q(S, "done", "FR-O", code, "--lane", "l1", "--pak", "/none", "--commit", "c", "--log", lg, "--secs", "900")
        assert rc == 0 and "killed for memory" in o, o
        r = rows(S)[0]; assert r["state"] == "queued" and r["tries"] == "0" and ("oom=%d" % (k + 1)) in r["note"], r
    ev = open(os.path.join(S, "events.log")).read(); assert ev.count("OOM FR-O") == 3, ev
    tp = os.path.join(S, "trouble.tsv"); assert not os.path.exists(tp) or "FR-O" not in open(tp).read()
    assert Q(S, "claim", "l1", "ha", "20")[0] == 0
    rc, o = Q(S, "done", "FR-O", "137", "--lane", "l1", "--pak", "/none", "--commit", "c", "--log", lg, "--secs", "900")
    assert "killed for memory" not in o, o                           # the free passes are used up: the infrastructure retry takes over

@case
def a_refusing_host_leaves_the_queue_unchanged():
    """two lanes of one host that refuses every job at once (rc 3 and rc 253, 1 s after the claim), ten rows: afterwards all ten are queued with tries 0 and their old note and priority,
    nothing in trouble, exactly one LANE-SICK event per lane and pause, the lane stops after 3 pauses with an alert (a refusing host once put nine public full builds in TROUBLE within 25 s)"""
    S = S_(); old_pause = bq.SICK_PAUSE; bq.SICK_PAUSE = 0.0
    try:
        for i in range(10): Q(S, "add", "2", "full", "FR-V%d" % i, "ha", "14", "t%d" % i)
        before = {r["map"]: (r["tries"], r["note"], r["prio"], r["infra"]) for r in rows(S)}
        stopped = {}
        for rnd in range(40):
            for lane in ("l1", "l2"):
                if stopped.get(lane): continue
                rc, o = Q(S, "claim", lane, "ha", "20")
                if rc != 0: continue
                m = o.split("\t")[0]
                code = "253" if rnd % 2 else "3"
                rc, o = Q(S, "done", m, code, "--lane", lane, "--pak", "-", "--commit", "c", "--log", "-", "--secs", "1", "--why", "mapport_mounts: FAIL only 37 GB free (min 40)")
                if rc == 8: stopped[lane] = True
        assert stopped == {"l1": True, "l2": True}, stopped
        after = {r["map"]: (r["tries"], r["note"], r["prio"], r["infra"]) for r in rows(S)}
        assert after == before and all(r["state"] == "queued" for r in rows(S)), (before, after)
        tp = os.path.join(S, "trouble.tsv"); assert not os.path.exists(tp) or not any(l.startswith("FR-V") for l in open(tp).read().splitlines()[1:])
        ev = open(os.path.join(S, "events.log")).read() if os.path.exists(os.path.join(S, "events.log")) else ""
        for lane in ("l1", "l2"):
            n = len([l for l in ev.splitlines() if "LANE-SICK %s " % lane in l]); assert n == 3, (lane, n, ev[-600:])
            assert os.path.exists(os.path.join(S, "alerts", "lane-" + lane)), "alert"
        assert "mapport_mounts: FAIL only 37 GB free (min 40)" in ev, "the preflight's own line is in the event"
    finally:
        bq.SICK_PAUSE = old_pause

@case
def lane_pause_and_a_job_that_runs_end_the_streak():
    S = S_(); old = bq.SICK_PAUSE; bq.SICK_PAUSE = 600.0
    try:
        for i in range(4): Q(S, "add", "2", "full", "FR-W%d" % i, "ha", "14", "t")
        def fail(lane, secs="1"):
            rc, o = Q(S, "claim", lane, "ha", "20"); assert rc == 0, o
            return Q(S, "done", o.split("\t")[0], "3", "--lane", lane, "--pak", "-", "--commit", "c", "--log", "-", "--secs", secs)
        fail("l1"); fail("l1")
        assert Q(S, "claim", "l1", "ha", "20")[0] == 1, "paused lane claims nothing"
        assert Q(S, "claim", "l2", "ha", "20")[0] == 0, "another lane is not paused"
        S2 = S_()
        for i in range(3): Q(S2, "add", "2", "full", "FR-X%d" % i, "ha", "14", "t")
        rc, o = Q(S2, "claim", "l1", "ha", "20"); Q(S2, "done", o.split("\t")[0], "3", "--lane", "l1", "--pak", "-", "--commit", "c", "--log", "-", "--secs", "1")
        rc, o = Q(S2, "claim", "l1", "ha", "20"); Q(S2, "done", o.split("\t")[0], "1", "--lane", "l1", "--pak", "/none", "--commit", "c", "--log", "-", "--secs", "900")
        rc, o = Q(S2, "claim", "l1", "ha", "20"); assert rc == 0, o
        Q(S2, "done", o.split("\t")[0], "3", "--lane", "l1", "--pak", "-", "--commit", "c", "--log", "-", "--secs", "1")
        ev = open(os.path.join(S2, "events.log")).read(); assert "LANE-SICK" not in ev, "a job that ran between the refusals ends the streak"
    finally:
        bq.SICK_PAUSE = old

@case
def claim_order_host_memory():
    S = S_()
    Q(S, "add", "4", "repair", "FR-Rep2", "host-b", "10", "r"); Q(S, "add", "3", "full", "FR-Full", "host-a", "14", "f")
    Q(S, "add", "1", "first", "FR-First", "host-a", "14", "n"); Q(S, "add", "3.1", "full", "FR-Named", "host-a", "14", "n"); Q(S, "add", "4", "repair", "FR-Rep3", "host-a", "10", "r")
    Q(S, "add", "2", "full", "FR-Big", "host-a", "40", "n"); Q(S, "add", "3", "full", "FR-Gate", "host-a", "14", "n", "--blocked", "not Blitz")
    rc, o = Q(S, "claim", "l1", "host-a", "20"); assert rc == 0 and o.startswith("FR-First\tfirst"), o            # prio 1 first
    assert Q(S, "claim", "l1", "host-a", "20")[0] == 6                                                          # one job per lane
    rc, o = Q(S, "claim", "l2", "host-a", "20"); assert o.startswith("FR-Full\t"), o                              # the 40 GB job does not fit; 3 before 3.1
    rc, o = Q(S, "claim", "l3", "host-a", "50"); assert o.startswith("FR-Big\t"), o                               # prio 2 now fits
    rc, o = Q(S, "claim", "l4", "host-a", "20"); assert o.startswith("FR-Named\t"), o
    rc, o = Q(S, "claim", "l5", "host-a", "20"); assert o.startswith("FR-Rep3\t"), o                              # repair only on its home: Rep2 (host-b) is skipped
    rc, o = Q(S, "claim", "l6", "host-a", "20"); assert rc == 1, (rc, o)                                          # nothing host-a can take: the lane ends
    rc, o = Q(S, "claim", "l7", "host-b", "5"); assert rc == 4, rc                                                # Rep2 waits for memory
    rc, o = Q(S, "claim", "l7", "host-b", "20"); assert o.startswith("FR-Rep2\t"), o
    assert [r["state"] for r in rows(S) if r["map"] == "FR-Gate"] == ["blocked"]

@case
def two_lanes_at_once():
    S = S_()
    for i in range(12): Q(S, "add", "3", "full", "FR-M%02d+" % i, "host-a", "1", "t")
    ps = [subprocess.Popen([sys.executable, os.path.join(HERE, "bq.py"), "--state", S, "claim", "lane%d" % i, "host-a", "50"], stdout=subprocess.PIPE, text=True) for i in range(12)]
    got = [p.communicate()[0].split("\t")[0] for p in ps]
    assert all(p.returncode == 0 for p in ps) and len(set(got)) == 12, got                                       # twelve claims at once: twelve different maps
    assert sorted(r["lane"] for r in rows(S)) == sorted("lane%d" % i for i in range(12))

@case
def gate_before_the_bot_test():
    """an unfinished graph is repaired by itself (once), a start without floor is trouble; neither costs a bot test"""
    d = tempfile.mkdtemp(); S = os.path.join(d, "work-mapport", "batch59", "auto"); os.makedirs(S)
    chk = os.path.join(d, "chk.py")
    put(chk, "import sys\nb=open(sys.argv[1]).read()\nprint('NAV-LINKS-CHECK '+('FAIL doors=1 team_links=0' if 'half' in b else 'OK doors=1'))\n"); os.environ["AUTO_NAVCHECK"] = chk
    try:
        def go(m, lvl, c, env=()):
            Q(S, "add", "1", "full", m, "host-b", "1", "t") if not [r for r in rows(S) if r["map"] == m] else None
            assert Q(S, "claim", "l1", "host-b", "20")[0] == 0; put(os.path.join(d, "recovered", m, m + ".umap"), lvl)
            return Q(S, "done", m, "0", "--lane", "l1", "--pak", mkpak(d, m, c))
        assert "repair queued" in go("FR-N", "half", "p1")[1]
        r = rows(S); assert r[0]["type"] == "repair" and r[0]["env"] == "REPAIR_ONLY=nav" and r[0]["home"] == "host-b" and r[0]["state"] == "queued", r
        assert not A.table(os.path.join(S, "test.queue"), A.TEST_COLS)
        assert "trouble" in go("FR-N", "half", "p2")[1] and bq.trouble_rows(S)[0]["class"] == "nav-links" and not rows(S)          # no endless loop
        assert "test queued" in go("FR-OK", "whole", "p3")[1]
        W = os.path.dirname(os.path.dirname(S)); put(os.path.join(W, "FR-F_rebake.status"), "  FLOOR-CHECK FAIL fall=9 deep=0 high=0 of 358 [start:9]: START:x(1,2,3)\n")
        assert "start-no-floor" in go("FR-F", "whole", "p4")[1]
        put(os.path.join(os.path.dirname(S), "claims", "FR-F", "acceptfloor"), "author"); assert "test queued" in go("FR-F", "whole", "p5")[1]
        assert [t["map"] for t in A.table(os.path.join(S, "test.queue"), A.TEST_COLS)] == ["FR-OK", "FR-F"]
        put(os.path.join(W, "FR-D_rebake.status"), "  FLOOR-CHECK FAIL fall=0 deep=1 high=0 of 4114 [start:1]: START:PlayerStart(0,0,112)deep1604 (start=25)\n")
        assert bq.gate_late(S, "FR-D", "/x/recovered/FR-D/paks/p") == ""                                                              # far below is not lost ground
        p = mkpak(d, "FR-L", "p6"); put(os.path.join(d, "recovered", "FR-L", "FR-L.umap"), "half"); bq.set_home(S, "FR-L", "host-b")      # a pak that did not come through done
        assert bq.gate_late(S, "FR-L", p) == "nav-links" and [r["env"] for r in rows(S) if r["map"] == "FR-L"] == ["REPAIR_ONLY=nav"]
        assert bq.gate_late(S, "FR-OK", p.replace("FR-L", "FR-OK")) == ""
    finally: del os.environ["AUTO_NAVCHECK"]

@case
def author_route_is_a_note_with_a_row_per_source():
    """pak_gate writes AUTHOR-ROUTE as a note (never a hold) and one row per (map, source checksum) in author_route.tsv"""
    import gzip, hashlib, json as J
    sys.path.insert(0, os.path.join(HERE, "..", "check")); import test_author_route as T
    d = tempfile.mkdtemp(); S = os.path.join(d, "mapport", "work-mapport", "batch59", "auto"); os.makedirs(S)
    src = os.path.join(d, "mapport", "mapsrc-out", "FR-Q"); os.makedirs(os.path.join(src, "bundle", "level")); os.makedirs(os.path.join(src, "mapsrc"))
    nodes = {"A": dict(pois=["Spawner"], paths=[("B", "walk", 0)]), "B": dict(pois=["Deliver"])}
    with gzip.open(os.path.join(src, "bundle", "level", "nav.json.gz"), "wt") as f: J.dump(T.nav(nodes), f)
    J.dump(T.mapjson(), open(os.path.join(src, "mapsrc", "map.json"), "w"))
    assert pak_gate_.author_route_note(S, "FR-None") == ("", "")                                       # no source here: no note, no row
    n, rn = pak_gate_.author_route_note(S, "FR-Q"); assert rn == "" and n.startswith("AUTHOR-ROUTE YES source="), n
    n2, _ = pak_gate_.author_route_note(S, "FR-Q"); assert n2 == n
    rows_ = [l.split("\t") for l in open(os.path.join(S, "author_route.tsv")).read().splitlines()]
    assert len(rows_) == 2 and rows_[1][1] == "FR-Q" and len(rows_[1][2]) == 12 and rows_[1][3] == "YES", rows_          # header + one row, the second call adds none
    J.dump(T.mapjson(flag=(1, 1, 1)), open(os.path.join(src, "mapsrc", "map.json"), "w"))
    pak_gate_.author_route_note(S, "FR-Q"); assert len(open(os.path.join(S, "author_route.tsv")).read().splitlines()) == 3      # the source changed: a new row
    assert pak_gate_.node_ratio(80, 100) == (0.8, "") and pak_gate_.node_ratio(0, 100) == (None, "") and pak_gate_.node_ratio(5, None) == (None, "")
    r7, t7 = pak_gate_.node_ratio(70, 100); assert abs(r7 - 0.7) < 1e-9 and t7 == "NODE-RATIO 0.70 ours=70 author=100", t7
    assert pak_gate_.node_ratio(58, 100)[1].endswith("look for ground without navmesh") and pak_gate_.node_ratio(49, 100)[1].startswith("NODE-RATIO FAIL 0.49") and pak_gate_.node_ratio(54, 100)[1].startswith("NODE-RATIO 0.54")
    assert [pak_gate_.node_ratio_verdict(*x) for x in ((49, 1290), (274, 506), (240, 506), (499, 506), (0, 5), (5, None))] == ["FAIL", "OK", "FAIL", "OK", "NA", "NA"]      # Garden, LavaGiant shared cache, LavaGiant private buckets
    assert pak_gate_.nodes_of("NAV-LINKS-CHECK OK doors=0 team_links=0 pads=0 pad_links=0 lifts=0 lift_links=0 nodes=271") == 271 and pak_gate_.nodes_of("NAV-LINKS-CHECK OK (present=1)") is None
    n3, rn3 = pak_gate_.author_route_note(S, "FR-Q", 1); assert rn3.startswith("NODE-RATIO 0.50"), rn3    # the graph here has 2 path nodes: 1/2 = 0.5
    last = open(os.path.join(S, "author_route.tsv")).read().splitlines()[-1].split("\t"); assert last[8:] == ["1", "2", "0.50"], last
    pak_gate_.author_route_note(S, "FR-Q", 1); assert len(open(os.path.join(S, "author_route.tsv")).read().splitlines()) == 4        # same source, same count: no new row
    os.environ["AUTO_NAVCHECK"] = os.path.join(d, "none.py")
    try: gc, _, notes = pak_gate_.gate(S, "FR-Q", os.path.join(d, "recovered", "FR-Q", "paks", "p.pak"))
    finally: del os.environ["AUTO_NAVCHECK"]
    assert gc == "" and any(x.startswith("AUTHOR-ROUTE") for x in notes), (gc, notes)

@case
def step_not_run_is_never_done():
    S = S_(); d = tempfile.mkdtemp()
    Q(S, "add", "3", "full", "FR-N", "host-a", "1", "t"); Q(S, "claim", "l1", "host-a", "9")
    rc, o = Q(S, "done", "FR-N", "0", "--lane", "l1", "--pak", mkpak(d, "FR-N"), "--notrun", "blitzgates,cqa")           # rc 0 and a pak, but two steps did not finish
    assert rc == 0 and "step-not-run" in o, o
    t = bq.trouble_rows(S); assert [x["class"] for x in t] == ["step-not-run"] and "step not run: blitzgates,cqa" in t[0]["reason"], t
    assert not os.path.exists(os.path.join(S, "test.queue")) or not A.table(os.path.join(S, "test.queue"), A.TEST_COLS)      # not handed on as new, no test / P3 rows
    assert not rows(S)
    Q(S, "add", "3", "full", "FR-N2", "host-a", "1", "t"); Q(S, "claim", "l1", "host-a", "9")
    rc, o = Q(S, "done", "FR-N2", "0", "--lane", "l1", "--pak", mkpak(d, "FR-N2"), "--notrun-infra", "navbuild")       # host refused: no try, back in the queue
    r = rows(S)[0]; assert rc == 0 and r["state"] == "queued" and "notrun=1" in r["note"] and r["tries"] == "0", (o, r)
    for _ in range(3):
        Q(S, "claim", "l1", "host-a", "9"); Q(S, "done", "FR-N2", "0", "--lane", "l1", "--pak", mkpak(d, "FR-N2"), "--notrun-infra", "navbuild")
    assert [x["map"] for x in bq.trouble_rows(S)] == ["FR-N2", "FR-N"] or {x["map"] for x in bq.trouble_rows(S)} == {"FR-N", "FR-N2"}      # free passes end after OOM_FREE
    Q(S, "add", "3", "full", "FR-N3", "host-a", "1", "t"); Q(S, "claim", "l1", "host-a", "9")
    rc, o = Q(S, "done", "FR-N3", "0", "--lane", "l1", "--pak", mkpak(d, "FR-N3"))                                          # nothing recorded: as before
    assert "test queued" in o, o

@case
def done_new_pak_retry_trouble():
    S = S_(); d = tempfile.mkdtemp()
    Q(S, "add", "3", "full", "FR-A+", "host-a", "1", "t"); Q(S, "claim", "l1", "host-a", "9")
    assert Q(S, "done", "FR-A+", "0", "--lane", "other", "--pak", mkpak(d, "FR-A+"))[0] == 5                      # not the owner
    rc, o = Q(S, "done", "FR-A+", "0", "--lane", "l1", "--pak", mkpak(d, "FR-A+"), "--commit", "abc1234"); assert rc == 0 and "test queued" in o, o
    tq = A.table(os.path.join(S, "test.queue"), A.TEST_COLS); assert len(tq) == 1 and tq[0]["map"] == "FR-A+" and tq[0]["commit"] == "abc1234" and len(tq[0]["sha256"]) == 64
    assert not rows(S)
    Q(S, "add", "4", "repair", "FR-A+", "host-a", "1", "t"); Q(S, "claim", "l1", "host-a", "9")
    rc, o = Q(S, "done", "FR-A+", "0", "--lane", "l1", "--pak", mkpak(d, "FR-A+")); assert "unchanged" in o
    assert len(A.table(os.path.join(S, "test.queue"), A.TEST_COLS)) == 1                                          # same pak: no second test
    Q(S, "add", "3", "full", "FR-B", "host-a", "1", "t"); Q(S, "claim", "l1", "host-a", "9")
    log = os.path.join(d, "b.log"); put(log, "x\nssh: connect to host failed: Connection refused\n")
    assert Q(S, "done", "FR-B", "4", "--lane", "l1", "--log", log)[0] == 0 and rows(S)[0]["state"] == "queued" and rows(S)[0]["infra"] == "1"    # ONE retry for infrastructure
    assert bq.INFRA_RX.search("  LIGHTING FAILED rc=137 (no fresh BuiltData)") and not bq.INFRA_RX.search("  LIGHTING FAILED rc=1 (no fresh BuiltData)")      # a bake killed for memory is not the map's fault
    Q(S, "claim", "l1", "host-a", "9"); Q(S, "done", "FR-B", "4", "--lane", "l1", "--log", log)
    t = bq.trouble_rows(S); assert [x["class"] for x in t] == ["build-infra"] and not rows(S), t
    Q(S, "add", "3", "full", "FR-AW", "host-a", "1", "t")
    for _ in range(3):          # a vanished build host (rc 254) is requeued every time and never becomes trouble
        Q(S, "claim", "l1", "host-a", "9"); assert Q(S, "done", "FR-AW", "254", "--lane", "l1")[0] == 0
        r = [x for x in rows(S) if x["map"] == "FR-AW"]; assert r and r[0]["state"] == "queued" and r[0]["infra"] == "0", r
    assert "FR-AW" not in [x["map"] for x in bq.trouble_rows(S)]
    Q(S, "rm", "FR-AW")
    Q(S, "add", "3", "full", "FR-C", "host-a", "1", "t"); Q(S, "claim", "l1", "host-a", "9"); put(log, "FATAL: QA GATE FAILED\n")
    Q(S, "done", "FR-C", "1", "--lane", "l1", "--log", log); assert not rows(S) and "build-fail" in [x["class"] for x in bq.trouble_rows(S)]    # no retry for a real failure
    Q(S, "add", "3", "full", "FR-D", "host-a", "1", "t"); Q(S, "claim", "l1", "host-a", "9")
    Q(S, "done", "FR-D", "0", "--lane", "l1", "--pak", os.path.join(d, "nonexistent.pak")); assert "FR-D" in [x["map"] for x in bq.trouble_rows(S)]   # "success" without a pak is a failure

@case
def claim_by_memory_really_free():
    S = S_()
    for m in ("FR-A", "FR-B", "FR-C", "FR-D", "FR-E", "FR-F"): Q(S, "add", "3", "full", m, "host-a", "14", "t")
    cl = lambda n, free: Q(S, "claim", "l%d" % n, "host-a", str(free), "--ram", "62", "--step", "10", "--bake", "16", "--reserve", "6")[0]
    assert [cl(n, 50) for n in range(4)] == [0, 0, 0, 0]                       # 4 x 10 + 16 = 56 = RAM - reserve
    assert cl(4, 31) == 4 and cl(4, 32) == 0                                   # beyond the caps: only with 10 + 16 + 6 GB really free
    assert cl(5, 50) == 0 and Q(S, "add", "3", "full", "FR-G", "host-a", "14", "t") and cl(6, 60) == 4      # 6 x 10 + 16 = 76 of 83.7; a seventh is over the limit

@case
def release_stale_rules():
    S = S_()
    for k, m in enumerate(("FR-Dead", "FR-Live", "FR-Idle", "FR-Hung", "FR-Fresh")): Q(S, "add", "3.%d" % k, "full", m, "host-a", "1", "t")      # own priorities: with equal ones the order hung on whether a second ticked over between two adds
    for i, m in enumerate(("FR-Dead", "FR-Live", "FR-Idle", "FR-Hung", "FR-Fresh")): Q(S, "claim", "l%d" % i, "host-a", "9")
    now = time.time()
    Q(S, "heartbeat", "l0", "host-a", "1", "FR-Dead", "x", str(now - 100), "0")
    p = os.path.join(S, "lanes", "l0.json"); d = json.load(open(p)); d["seen"] = int(now - 7200); json.dump(d, open(p, "w"))        # owner silent for 2 h
    Q(S, "heartbeat", "l1", "host-a", "1", "FR-Live", "x", str(now - 20000), "1")                                   # old log but a container runs: never released
    Q(S, "heartbeat", "l2", "host-a", "1", "-", "-", "0", "0")                                                      # the lane works on nothing, no container: released
    Q(S, "heartbeat", "l3", "host-a", "1", "FR-Hung", "x", str(now - 8000), "0")                                    # log 2 h+ old, no container: released
    Q(S, "heartbeat", "l4", "host-a", "1", "FR-Fresh", "x", str(now - 60), "1")
    Q(S, "release-stale"); st = {r["map"]: r["state"] for r in rows(S)}
    assert [m for m in st if st[m] == "queued"] == ["FR-Dead"], ("a claim of this minute is not taken away for the lane's last report or the map's old log (FR-Gardens01, FR-Crescendo)", st)
    q = bq.load(S)
    for r in q: r["since"] = r["since"] and "2026-01-01T00:00:00Z"
    bq.save(S, q)
    rc, o = Q(S, "release-stale"); st = {r["map"]: r["state"] for r in rows(S)}
    assert st == {"FR-Dead": "queued", "FR-Live": "running", "FR-Idle": "queued", "FR-Hung": "queued", "FR-Fresh": "running"}, (st, o)
    assert Q(S, "done", "FR-Dead", "0", "--lane", "l0", "--pak", "/nonexistent")[0] == 5                          # the dead lane reports late: ignored, nothing changes
    assert [r for r in rows(S) if r["map"] == "FR-Dead"][0]["state"] == "queued"

@case
def requeue_class_limits():
    S = S_()
    for m in ("FR-A", "FR-B", "FR-C+"): bq.trouble_add(S, m, "s" * 64, "falls", "r", "log")
    bq.trouble_add(S, "FR-S", "s" * 64, "crash-soundwave", "r", "log", "waits for server")
    bq.set_home(S, "FR-A", "host-b")
    rc, o = Q(S, "requeue-class", "falls", "--dry"); assert "would requeue FR-A as repair" in o and not rows(S)
    rc, o = Q(S, "requeue-class", "falls"); r = {x["map"]: x for x in rows(S)}
    assert r["FR-A"]["type"] == "repair" and r["FR-A"]["home"] == "host-b" and r["FR-B"]["type"] == "full" and r["FR-C+"]["type"] == "full", r   # home unknown -> full
    assert not [t for t in bq.trouble_rows(S) if t["class"] == "falls"]
    assert "no automatic rebuild" in Q(S, "requeue-class", "crash-soundwave")[1] and not [x for x in rows(S) if x["map"] == "FR-S"]
    for k in range(2):                                                                                             # two more failures of the same class: the 2nd rebuild is the last
        for m in ("FR-B",):
            for x in rows(S): pass
        S2 = S
        rr = [x for x in rows(S2) if x["map"] == "FR-B"]; save = [x for x in rows(S2) if x["map"] != "FR-B"]; bq.save(S2, save)
        bq.trouble_add(S, "FR-B", "t" * 64, "falls", "again", "log"); Q(S, "requeue-class", "falls")
    t = [x for x in bq.trouble_rows(S) if x["map"] == "FR-B"]
    assert t and t[0]["mark"] == "LIMIT", t                                                                       # third time: stays in trouble with LIMIT
    assert not [x for x in rows(S) if x["map"] == "FR-B"]

@case
def route_verdicts():
    S = S_(); P = os.path.join(S, "pull"); os.makedirs(P)
    for m, sha in (("FR-P", "a"), ("FR-W", "b"), ("FR-D", "c"), ("FR-C", "d"), ("FR-X", "e"), ("FR-Old", "f"), ("FR-U", "g")):
        A.append_line(os.path.join(S, "test.queue"), [m, "/p/" + m, sha * 64, "c1", "t"])
    A.write_tsv(os.path.join(P, "phase3.tsv"), [["FR-P", "a" * 64, "PASS", "pass", "t"], ["FR-W", "b" * 64, "WEAK", "weak", "t"], ["FR-D", "c" * 64, "DOOR", "door", "t"], ["FR-Old", "0" * 64, "PASS", "pass", "t"]])
    A.write_tsv(os.path.join(P, "trouble.tsv"), [["FR-C", "d" * 64, "crash-soundwave", "r", "replay", "log"], ["FR-X", "e" * 64, "falls", "r2", "replay", "log2"],
                                                 ["FR-Old", "f" * 64, "falls", "r", "x", "l"], ["FR-U", "g" * 64, "brand-new-class", "r", "x", "l"], ["FR-Gone", "z" * 64, "falls", "r", "x", "l"]])
    bq.trouble_add(S, "FR-P", "z" * 64, "build-fail", "old build failure", "l")                                    # old trouble of a map whose current pak passed
    route.route(S)
    p3 = {r[0]: r for r in A.read_tsv(os.path.join(S, "phase3.list"), 4)}
    assert set(p3) == {"FR-P", "FR-W", "FR-D"} and p3["FR-W"][2] == "weak" and p3["FR-D"][2] == "door" and p3["FR-P"][2] == "pass", p3     # a stale sha (FR-Old) is ignored
    t = {x["map"]: x for x in bq.trouble_rows(S)}
    assert set(t) == {"FR-C", "FR-X", "FR-U", "FR-Old"}, set(t)
    assert t["FR-C"]["mark"] == "waits for server" and t["FR-X"]["class"] == "falls" and t["FR-U"]["mark"] == "unknown class" and "FR-P" not in t and "FR-Gone" not in t
    route.route(S); assert {x["map"] for x in bq.trouble_rows(S)} == set(t)                                         # idempotent

@case
def half_written_files():
    S = S_()
    Q(S, "add", "3", "full", "FR-A", "host-a", "1", "t")
    with open(os.path.join(S, "build.queue"), "a") as f: f.write("3\tfull\tFR-HALF\thost-a")                          # a line cut in the middle, no newline
    assert [r["map"] for r in rows(S)] == ["FR-A"]
    assert Q(S, "claim", "l1", "host-a", "9")[1].startswith("FR-A")
    with open(os.path.join(S, "test.queue"), "a") as f: f.write("FR-Z\t/p\t" + "9" * 64)                           # no newline, too few columns
    assert A.current_paks(S) == {}
    put(os.path.join(S, "pull", "phase3.tsv"), "FR-A\tabc\tPASS"); route.route(S)                                   # no crash
    status.build(S)

@case
def sync_push_pull():
    S = S_(); hl = tempfile.mkdtemp(); d = tempfile.mkdtemp()
    for sub in ("inbox", "queue", "results", "routing", "heartbeat"): os.makedirs(os.path.join(hl, sub))
    sync_tests.HL_DIR = hl; os.environ["HL_LOCAL"] = "1"; rem = sync_tests.Remote()
    pak = mkpak(d, "FR-Heist+", "heist pak"); sha = bq.sha256(pak)
    A.append_line(os.path.join(S, "test.queue"), ["FR-Heist+", pak, sha, "abc", "2026-12-25T00:00:00Z"])
    sync_tests.MIN_FREE_GB = 1e9; assert sync_tests.push(S, rem) == 0 and os.path.exists(os.path.join(S, "alerts", "host-c-disk")) and not os.listdir(os.path.join(hl, "inbox"))   # not below 25 GB free
    sync_tests.MIN_FREE_GB = 0; assert sync_tests.push(S, rem) == 1
    name = "FR-Heist+-%s.pak" % sha[:12]; assert os.listdir(os.path.join(hl, "inbox")) == [name]
    j = [json.loads(l) for l in open(os.path.join(hl, "queue", "queue.jsonl"))]
    assert len(j) == 1 and j[0]["map"] == "FR-Heist+" and j[0]["sha256"] == sha and j[0]["pak"] == os.path.join(hl, "inbox", name) and j[0]["prio"] == 0 and j[0]["converter"] == "abc"
    assert sync_tests.push(S, rem) == 0 and len(open(os.path.join(hl, "queue", "queue.jsonl")).readlines()) == 1                  # once only
    assert j[0]["src"] == "host-a:" + pak
    os.remove(os.path.join(hl, "inbox", name)); put(os.path.join(hl, "routing", "need_resend.tsv"), "FR-Heist+\t%s\n" % sha); sync_tests.pull(S, rem)
    assert sync_tests.resend(S, rem) == 1 and sync_tests.push(S, rem) == 1 and os.listdir(os.path.join(hl, "inbox")) == [name]       # deleted by the runner: sent again
    assert len(open(os.path.join(hl, "queue", "queue.jsonl")).readlines()) == 2 and sync_tests.resend(S, rem) == 0                  # the same row only once
    put(os.path.join(hl, "routing", "need_resend.tsv"), "FR-Heist+\t%s\n" % ("0" * 64)); sync_tests.pull(S, rem); assert sync_tests.resend(S, rem) == 0   # not the current pak
    A.append_line(os.path.join(S, "test.queue"), ["FR-Gone", "/nonexistent", "1" * 64, "abc", "t"]); sync_tests.push(S, rem)    # a missing pak: alert, no crash
    # a pak whose build record says "failed / lighting FAILED" for that very sha is not tested (FR-Rooftops); a record of another sha says nothing
    rd = tempfile.mkdtemp(); os.environ["READY_DIR"] = rd
    pk2 = mkpak(d, "FR-Roof", "roof pak"); sh2 = bq.sha256(pk2)
    json.dump({"status": "failed", "reason": "build incomplete: convert_rc=10 lighting=FAILED", "checks": {"convert": "OK", "lighting": "FAILED"}, "paks": {"linux": {"sha256": sh2}}}, open(os.path.join(rd, "FR-Roof.json"), "w"))
    A.append_line(os.path.join(S, "test.queue"), ["FR-Roof", pk2, sh2, "abc", "t"]); n0 = len(open(os.path.join(hl, "queue", "queue.jsonl")).readlines())
    assert sync_tests.push(S, rem) == 0 and len(open(os.path.join(hl, "queue", "queue.jsonl")).readlines()) == n0, "failed record: not pushed"
    assert ["FR-Roof", sh2, "BUILD-INCOMPLETE"] == [x for x in A.read_tsv(os.path.join(S, "test.pushed"), 3, False) if x[0] == "FR-Roof"][0][:3]
    pk3 = mkpak(d, "FR-Roof", "roof pak 2"); sh3 = bq.sha256(pk3)       # a new pak: the old record is not about it
    A.append_line(os.path.join(S, "test.queue"), ["FR-Roof", pk3, sh3, "abc", "t"]); assert sync_tests.push(S, rem) == 1
    json.dump({"status": "pending", "checks": {"convert": "OK", "lighting": "OK"}, "paks": {"linux": {"sha256": sh3}}}, open(os.path.join(rd, "FR-Roof.json"), "w"))
    assert sync_tests.build_incomplete(S, "FR-Roof", sh3) == "" and sync_tests.build_incomplete(S, "FR-Roof", sh2) == "", "pending + lighting OK: fine; another sha: not judged"
    del os.environ["READY_DIR"]; shutil.rmtree(rd)
    put(os.path.join(hl, "headless.tsv"), "x\n"); put(os.path.join(hl, "routing", "phase3.tsv"), "FR-Heist+\t%s\tPASS\tpass\tt\n" % sha)
    put(os.path.join(hl, "results", "FR-Heist+-%s.json" % sha[:12]), "{}"); put(os.path.join(hl, "heartbeat", "heartbeat.json"), json.dumps({"pid": 1, "state": "idle", "ts": time.time()}))
    assert sync_tests.pull(S, rem) >= 4
    route.route(S); assert [r[0] for r in A.read_tsv(os.path.join(S, "phase3.list"), 4)] == ["FR-Heist+"]
    assert os.path.exists(os.path.join(os.path.dirname(S), "headless.tsv"))
    os.remove(os.path.join(os.path.dirname(S), "headless.tsv"))
    # a result the test host wrote AGAIN (retest on another image) replaces the pulled copy; an unchanged one is not fetched again
    rf = os.path.join(hl, "results", "FR-Heist+-%s.json" % sha[:12]); put(rf, '{"verdict": "CRASH"}'); os.utime(rf, (1000000000, 1000000000)); sync_tests.pull(S, rem)
    pf = os.path.join(S, "pull", "results", os.path.basename(rf)); assert open(pf).read() == '{"verdict": "CRASH"}'
    put(rf, '{"verdict": "WEAK"}'); os.utime(rf, (1000000500, 1000000500)); sync_tests.pull(S, rem)
    assert open(pf).read() == '{"verdict": "WEAK"}', "the newer result of the test host must replace the old copy"
    n = sync_tests.pull(S, rem); assert open(pf).read() == '{"verdict": "WEAK"}'

@case
def status_alerts():
    S = S_()
    Q(S, "add", "3", "full", "FR-A", "host-a", "1", "t"); Q(S, "add", "3", "full", "FR-B", "host-a", "1", "t"); Q(S, "add", "3", "full", "FR-C+", "host-a", "1", "t", "--blocked", "not Blitz")
    Q(S, "heartbeat", "idle1", "host-a", "1", "-", "-", "0", "0")
    status.DISK_MIN_GB = 0
    for m in ("FR-X", "FR-Y"):
        Q(S, "add", "1", "full", m, "host-a", "1", "t"); rc, o = Q(S, "claim", "bad1", "host-a", "9"); assert o.startswith(m), o; Q(S, "done", m, "1", "--lane", "bad1")
    Q(S, "heartbeat", "wait1", "host-a", "1", "-", "-", "0", "0"); Q(S, "lane-why", "wait1", "memory: 3 GB free"); Q(S, "heartbeat", "off1", "host-a", "1", "-", "-", "0", "0"); Q(S, "lane-end", "off1", "stopped by the stop file")
    text, alerts = status.build(S)
    assert "waits (memory: 3 GB free)" in text and "switched off on purpose" in text and not any("wait1" in a or "off1" in a for a in alerts), (text, alerts)
    assert any("idle lane idle1" in a for a in alerts) and any("2 failures in a row" in a for a in alerts), alerts
    assert "| FR-C+ | blocked | blocked: not Blitz |" in text and "maps per hour" in text and "| FR-X | trouble |" in text, text
    os.makedirs(os.path.join(S, "release"), exist_ok=True); rel = os.path.join(S, "release", "linux.tsv"); hl = os.path.join(S, "headless.tsv"); keep = open(hl).read() if os.path.exists(hl) else None
    open(rel, "w").write("FR-PubGood-Recovered-LinuxNoEditor.pak\t%s\tx\nFR-PubBad-LinuxNoEditor.pak\t%s\tx\n" % ("a" * 64, "b" * 64))
    open(hl, "w").write("map\tsha256\tverdict\treason\nFR-PubGood\t%s\tPASS\t\nFR-PubBad\t%s\tNO-CAPTURE\troute=no\n" % ("a" * 64, "b" * 64))
    al = status.build(S)[1]; assert any("FR-PubBad" in a and "route=no" in a for a in al) and not any("FR-PubGood" in a for a in al), al      # FR-LavaGiant was public for 20 minutes unseen
    os.remove(rel); os.remove(hl); keep is None or open(hl, "w").write(keep)
    status.main(["--state", S]); assert os.path.exists(os.path.join(S, "STATUS.md")) and status.main(["--state", S, "--check"]) == 0
    old = time.time() - 3600; os.utime(os.path.join(S, "STATUS.md"), (old, old)); assert status.main(["--state", S, "--check"]) == 1                 # older than 20 min

@case
def import_old_queues():
    S = S_(); b = tempfile.mkdtemp(); os.makedirs(os.path.join(b, "claims", "FR-Mars")); os.makedirs(os.path.join(b, "claims", "FR-Claimed"))
    put(os.path.join(b, "claims", "FR-Mars", "owner"), "r25 2026-12-25T00:00:00Z built on host-b in /mnt/nvme/ut4/mapport-w\n")
    put(os.path.join(b, "results.tsv"), "map\tw\trc\tl\tc\tp\tmb\ts\tt\nFR-Mars\tw1\t0\tOK\tOK\tOK\t17\t10\tt\n")
    rec = os.path.join(b, "..", "..", "recovered"); mkpak(os.path.join(b, "..", ".."), "FR-Mars")
    q3 = os.path.join(b, "q3"); put(q3, "(. ./mapport_host.env; bash ut4-map-converter/batch59_worker.sh 3 $PWD/work-mapport/batch59/mass/first9.txt $PWD/mapsrc-out)\n"
        "MAPPORT_REBAKE_NAV=1 FINISH_ID=4 FINISH_MEM=34g bash work-mapport/reconvert_map.sh FR-Mars > work-mapport/takeover/x.out 2>&1\n"
        "MAPPORT_REBAKE_NAV=1 FINISH_ID=3 bash work-mapport/reconvert_map.sh FR-Heist+ > work-mapport/takeover/y.out 2>&1\n"
        "RECONVERT_MODE=repair MAPPORT_REBAKE_NAV=1 bash work-mapport/reconvert_map.sh FR-Claimed\n"
        "CTF-Face2-UT99_metal-4 weird line\nbash ut4-map-converter/tools/batch59/reconvert_map.sh CTF-Face2-UT99_metal-4\n")
    first = os.path.join(b, "first9.txt"); put(first, "FR-Serenity_UT4\nFR-Claimed\nFR-Heist+\n")
    buf = []; sys_out = sys.stdout
    import io; sys.stdout = io.StringIO()
    try: import_queues.main(["--state", S, "--batch", b, "--recovered", os.path.join(b, "..", "..", "recovered"), "--lines", "host-a", q3, "--first-list", first]); outp = sys.stdout.getvalue()
    finally: sys.stdout = sys_out
    r = {x["map"]: x for x in rows(S)}
    assert r["FR-Mars"]["prio"] == "3" and r["FR-Mars"]["env"] == "FINISH_MEM=34g" and r["FR-Mars"]["mingb"] == "34" and r["FR-Mars"]["home"] == "host-b", r["FR-Mars"]   # settings kept, FINISH_ID dropped
    assert r["FR-Heist+"]["type"] == "first" and r["FR-Heist+"]["prio"] == "1"                                                   # no pak, no claim: first
    assert r["FR-Claimed"]["type"] == "repair" and r["FR-Claimed"]["prio"] == "4"
    assert r["FR-Serenity_UT4"]["type"] == "first" and r["CTF-Face2-UT99_metal-4"]["state"] == "blocked"
    assert "UNPARSED (1" in outp and "1 worker lines covered" in outp, outp
    assert len(r) == 5

@case
def lane_end_to_end():
    S = S_(); base = tempfile.mkdtemp(); bd = tempfile.mkdtemp()
    conf = os.path.join(base, "lanes.conf"); put(conf, "#h\nlt1\thost-a\tlocal\t7\t%s\tlocal\t1\t/\t0\t-\t-\n" % base)
    for m, t, p in (("FR-First", "first", "1"), ("FR-Heist+", "full", "3"), ("FR-Fails", "full", "3.2"), ("FR-Repair", "repair", "4")):
        Q(S, "add", p, t, m, "host-a", "1", "t")
    Q(S, "add", "3", "full", "CTF-Face2", "host-a", "1", "t", "--blocked", "not Blitz")
    job = ('if [ "$MAP" = FR-Fails ]; then echo "FATAL: QA GATE FAILED"; exit 21; fi; mkdir -p "%s/recovered/$MAP/paks"; echo "pak of $MAP $TYPE" > "%s/recovered/$MAP/paks/$MAP-Recovered-LinuxNoEditor.pak"; exit 0' % (bd, bd))
    env = dict(os.environ, AUTO_S=S, AUTO_LANES_CONF=conf, AUTO_FREE_GB="50", AUTO_FREE_DISK_GB="500", LANE_SLEEP="1", LANE_JOB_CMD=job, LANE_BD=bd, LANE_BH="x")
    r = subprocess.run(["bash", os.path.join(HERE, "lane.sh"), "lt1", "run"], env=env, capture_output=True, text=True, timeout=120); assert r.returncode == 0, r.stderr
    tq = A.table(os.path.join(S, "test.queue"), A.TEST_COLS); assert sorted(x["map"] for x in tq) == ["FR-First", "FR-Heist+", "FR-Repair"], tq
    assert [x["class"] for x in bq.trouble_rows(S)] == ["build-fail"] and bq.trouble_rows(S)[0]["map"] == "FR-Fails"
    assert [r["map"] for r in rows(S)] == ["CTF-Face2"]                                                                           # the blocked job waits
    assert os.path.exists(os.path.join(bd, "work-mapport", "batch59", "claims", "FR-First", "hold"))                                # a first build gets its hold
    assert not os.path.exists(os.path.join(bd, "work-mapport", "batch59", "claims", "FR-Heist+"))                                  # a full build creates no claims dir
    log = open(os.path.join(base, "work-mapport", "batch59", "auto-lanes", "lt1.log")).read(); assert "queue empty" in log, log
    assert json.load(open(os.path.join(S, "lanes", "lt1.json")))["state"] == "ended"

@case
def lane_script_drift_rule():
    """before every claim the lane compares the scripts a job runs with S/required.sums (the release in force): same = claim; one file differs or is missing = no claim, ONE event,
    the lane stays alive; after the repair it goes on by itself; no sums file = ONE event and it builds on"""
    import hashlib, signal
    rs = os.path.join(HERE, "req_sums.py")
    def sha(t): return hashlib.sha256(t.encode()).hexdigest()
    def setup(files, sums="ok", armed=False):
        S = S_(); base = tempfile.mkdtemp(); bd = tempfile.mkdtemp(); W = os.path.join(base, "work-mapport"); CR = os.path.join(base, "ut4-map-converter")
        os.makedirs(W); os.makedirs(CR)
        conf = os.path.join(base, "lanes.conf"); put(conf, "#h\nlt9\thost-a\tlocal\t7\t%s\tlocal\t1\t/\t0\t-\t-\n" % base)
        for n, t in files.items(): put(os.path.join(CR if n == "ready_record.py" else W, n), t)
        if sums == "ok": put(os.path.join(S, "required.sums"), "# t\n" + "".join("abc1234567\t%s\t%s\n" % (n, sha(t)) for n, t in (("leg.py", "x=1\n"), ("ready_record.py", "r=1\n"))))
        elif sums == "bad": put(os.path.join(S, "required.sums"), "nonsense\n")
        if armed: put(os.path.join(S, "required.sums.written"), "abc1234567\n")
        Q(S, "add", "3", "full", "FR-D", "host-a", "1", "t")
        job = 'mkdir -p "%s/recovered/$MAP/paks"; echo x > "%s/recovered/$MAP/paks/$MAP-Recovered-LinuxNoEditor.pak"' % (bd, bd)
        env = dict(os.environ, AUTO_S=S, AUTO_LANES_CONF=conf, AUTO_FREE_GB="50", AUTO_FREE_DISK_GB="500", LANE_SLEEP="1", LANE_JOB_CMD=job, LANE_BD=bd, LANE_BH="x", LANE_DRIFT_SLEEP="1", LANE_HB_STEP="1")
        return S, base, W, CR, env
    def events(S):
        try: return [l.split("\t", 1)[1].strip() for l in open(os.path.join(S, "events.log")) if "SCRIPT-DRIFT" in l]
        except OSError: return []
    def start(env): return subprocess.Popen(["bash", os.path.join(HERE, "lane.sh"), "lt9", "run"], env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    def wait(f, secs=40):
        for _ in range(int(secs * 4)):
            if f(): return True
            time.sleep(0.25)
        return False
    good = {"leg.py": "x=1\n", "ready_record.py": "r=1\n"}
    # same: claims, builds, no drift event
    S, base, W, CR, env = setup(good); p = start(env); p.wait(timeout=60)
    assert A.current_paks(S).get("FR-D") and not events(S), (events(S), p.stdout.read())
    # one file differs: no claim, one event naming it, stays alive; repaired: goes on by itself, one more event for the return
    S, base, W, CR, env = setup(dict(good, **{"leg.py": "x=2\n"})); p = start(env)
    try:
        assert wait(lambda: events(S)), "no event"; time.sleep(4)
        assert p.poll() is None and [r["state"] for r in rows(S)] == ["queued"], "the lane claimed with a differing script, or ended"
        ev = events(S); assert len(ev) == 1 and "1 files: leg.py" in ev[0] and "host-a" in ev[0], ev         # one event per state, not one per minute
        assert "leg.py" in open(os.path.join(S, "lanes", "lt9.why")).read() if os.path.exists(os.path.join(S, "lanes", "lt9.why")) else True
        put(os.path.join(W, "leg.py"), "x=1\n"); p.wait(timeout=60)
        assert A.current_paks(S).get("FR-D") and len(events(S)) == 2 and " 0 files" in events(S)[1], events(S)
    finally:
        if p.poll() is None: p.terminate()
    # a missing file counts; the clone-run file differs in the clone
    S, base, W, CR, env = setup(good); os.remove(os.path.join(W, "leg.py")); put(os.path.join(CR, "ready_record.py"), "r=2\n"); p = start(env)
    try:
        assert wait(lambda: events(S)); time.sleep(3); ev = events(S)
        assert p.poll() is None and len(ev) == 1 and "leg.py (missing)" in ev[0] and "ready_record.py" in ev[0] and "2 files" in ev[0], ev
    finally:
        if p.poll() is None: p.terminate()
    # no sums file, or a broken one: ONE event saying so, and the lane builds on
    for kind in ("none", "bad"):
        S, base, W, CR, env = setup(good, kind); p = start(env); p.wait(timeout=60)
        ev = events(S); assert A.current_paks(S).get("FR-D") and len(ev) == 1 and " NA " in ev[0] and "building on" in ev[0], (kind, ev)
    # AFTER the first write the sums file is a hard rule: missing or broken = no claim and one event; back = it goes on by itself
    for kind in ("none", "bad"):
        S, base, W, CR, env = setup(good, kind, armed=True); p = start(env)
        try:
            assert wait(lambda: events(S)); time.sleep(3); ev = events(S)
            assert p.poll() is None and [r["state"] for r in rows(S)] == ["queued"] and len(ev) == 1 and " NA " in ev[0] and "no claim" in ev[0], (kind, ev)
            put(os.path.join(S, "required.sums"), "# t\n" + "".join("abc1234567\t%s\t%s\n" % (n, sha(t)) for n, t in (("leg.py", "x=1\n"), ("ready_record.py", "r=1\n")))); p.wait(timeout=60)
            assert A.current_paks(S).get("FR-D") and len(events(S)) == 2 and " 0 files" in events(S)[1], events(S)
        finally:
            if p.poll() is None: p.terminate()
    # the list names: req_sums.py write refuses while a live file differs, and writes once the host is whole
    sub = tempfile.mkdtemp(); 
    subprocess.run("cd %s && git init -q && git config user.email t@t && git config user.name t && echo 'x=1' > leg.py && printf '#!/bin/sh\\n. ./leg.py\\n' > convert_map.sh && echo 'r=1' > ready_record.py && git add -A && git commit -qm c" % sub, shell=True, check=True)
    Wd = os.path.join(sub, "w"); CRd = os.path.join(sub, "c"); os.makedirs(Wd); os.makedirs(CRd)
    r = subprocess.run([sys.executable, rs, "write", "--commit", "HEAD", "--clone", sub, "--work", Wd, "--clone-run", CRd, "--out", os.path.join(sub, "o.sums")], capture_output=True, text=True)
    assert r.returncode == 2 and "REFUSED" in r.stdout and "convert_map.sh (missing)" in r.stdout, r.stdout
    for n in ("leg.py", "convert_map.sh"): shutil.copy(os.path.join(sub, n), Wd)
    shutil.copy(os.path.join(sub, "ready_record.py"), CRd)
    r = subprocess.run([sys.executable, rs, "write", "--commit", "HEAD", "--clone", sub, "--work", Wd, "--clone-run", CRd, "--out", os.path.join(sub, "o.sums")], capture_output=True, text=True)
    assert r.returncode == 0 and "3 files" in r.stdout and os.path.exists(os.path.join(sub, "o.sums.written")), r.stdout + r.stderr
    r = subprocess.run([sys.executable, rs, "check", "--sums", os.path.join(sub, "o.sums"), "--work", Wd, "--clone-run", CRd, "--host", "h"], capture_output=True, text=True); assert r.returncode == 0, r.stdout

@case
def watch_starts_lane_and_stale():
    S = S_(); base = tempfile.mkdtemp(); bd = tempfile.mkdtemp()
    conf = os.path.join(base, "lanes.conf"); put(conf, "#h\nlt2\thost-a\tlocal\t8\t%s\tlocal\t1\t/\t0\t-\t-\n" % base)
    Q(S, "add", "3", "full", "FR-W", "host-a", "1", "t")
    job = 'mkdir -p "%s/recovered/$MAP/paks"; echo x > "%s/recovered/$MAP/paks/$MAP-Recovered-LinuxNoEditor.pak"' % (bd, bd)
    env = dict(os.environ, AUTO_S=S, AUTO_LANES_CONF=conf, AUTO_FREE_GB="50", AUTO_FREE_DISK_GB="500", LANE_SLEEP="1", LANE_JOB_CMD=job, LANE_BD=bd, WATCH_BASE=base, WATCH_BQ="local")
    r = subprocess.run(["bash", os.path.join(HERE, "watch.sh"), "host-a", "once"], env=env, capture_output=True, text=True, timeout=60); assert r.returncode == 0, r.stderr
    for _ in range(60):
        if os.path.exists(os.path.join(S, "test.queue")): break
        time.sleep(0.5)
    assert A.current_paks(S).get("FR-W"), "the watch did not start the lane, or the lane did not run the job"
    assert os.path.exists(os.path.join(S, "alerts", "status-stale"))                                                              # no STATUS.md yet: stale alert

@case
def memory_budget_claim():
    S = S_()
    for i in range(7): Q(S, "add", "3", "full", "FR-B%d" % i, "host-a", "14", "t")
    got = []
    for i in range(6):
        rc, o = Q(S, "claim", "l%d" % i, "host-a", "31", "--ram", "64", "--step", "10g", "--bake", "16g", "--reserve", "6"); got.append(rc)
    assert got == [0, 0, 0, 0, 4, 4], got                       # 4 x 10 + one bake 16 = 56 <= 58; a fifth lane would need 66
    assert [r["step_gb"] for r in rows(S) if r["state"] == "running"] == ["10"] * 4 and {r["bake_gb"] for r in rows(S) if r["state"] == "running"} == {"16"}
    S = S_(); Q(S, "add", "3", "full", "FR-Mars", "host-a", "34", "t", "--env", "FINISH_MEM=34g"); Q(S, "add", "3.5", "full", "FR-Small", "host-a", "14", "t")
    assert Q(S, "claim", "l0", "host-a", "60", "--ram", "64", "--step", "10g", "--bake", "16g")[1].startswith("FR-Small")         # FR-Mars' own cap 34 holds for steps and the bake: 34 + 34 > 58, the small job goes
    S = S_(); Q(S, "add", "3", "full", "FR-Mars", "host-a", "34", "t", "--env", "FINISH_MEM=34g")
    assert Q(S, "claim", "l0", "host-a", "60", "--ram", "64", "--step", "10g", "--bake", "16g")[0] == 4                              # ... so on a 64 GB host it never starts
    assert Q(S, "claim", "l0", "host-a", "100", "--ram", "128", "--step", "10g", "--bake", "16g")[1].startswith("FR-Mars")
    S = S_(); Q(S, "add", "3", "full", "FR-A", "host-a", "14", "t"); assert Q(S, "claim", "l0", "host-a", "9")[0] == 4 and Q(S, "claim", "l0", "host-a", "20")[0] == 0   # without --ram: the old rule

@case
def own_step_cap_counts_in_the_claim():
    # 2026-12-26: TheObservatory (FINISH_STEP_MEM=16g) was claimed with the lane's 7 GB and went to a host where 16 GB did not fit
    S = S_(); Q(S, "add", "3", "full", "FR-Obs", "host-a", "14", "t", "--env", "FINISH_STEP_MEM=16g")
    assert Q(S, "claim", "l0", "host-a", "30", "--ram", "32", "--step", "7g", "--bake", "12g", "--reserve", "6")[0] == 4        # 16 + 12 + 6 > 32: not offered there
    S = S_(); Q(S, "add", "3", "full", "FR-Obs", "host-a", "14", "t", "--env", "FINISH_STEP_MEM=16g")
    rc, o = Q(S, "claim", "l0", "host-a", "60", "--ram", "64", "--step", "7g", "--bake", "12g", "--reserve", "6")
    assert rc == 0 and o.startswith("FR-Obs"), (rc, o)
    r = [r for r in rows(S) if r["map"] == "FR-Obs"][0]; assert (r["step_gb"], r["bake_gb"]) == ("16", "12"), r           # the claim records the job's own step cap and the lane's bake cap
    S = S_(); Q(S, "add", "3", "full", "FR-Big", "host-a", "14", "t", "--env", "FINISH_BAKE_MEM=30g")
    r = bq.job_caps({"env": "FINISH_BAKE_MEM=30g"}, 7.0, 12.0); assert r == (7.0, 30.0), r
    assert bq.job_caps({"env": "FINISH_MEM=34g;FINISH_STEP_MEM=20g"}, 7.0, 12.0) == (20.0, 34.0)
    assert bq.job_caps({"env": ""}, 7.0, 12.0) == (7.0, 12.0)

@case
def claim_types_filter_takes_repairs_of_any_home():
    # (2026-12-26: only for a push lane and a row with REPAIR_ALLOW=push; see repair_is_claimed_only_by_its_home_host...) a lent host (no content tree of its own) works a "--types repair" lane: only repairs, whatever their home host; without --types a repair stays on its home host
    S = S_(); Q(S, "add", "3", "full", "FR-Full", "host-a", "14", "t"); Q(S, "add", "5", "repair", "FR-Rep-A", "host-b", "10", "t", "--env", "REPAIR_ALLOW=push"); Q(S, "add", "4", "repair", "FR-Rep-B", "host-a", "10", "t", "--env", "REPAIR_ALLOW=push")
    assert Q(S, "claim", "l0", "host-c", "50", "--types", "repair", "--push")[1].startswith("FR-Rep-B")                 # the repair of the best priority, no matter whose home it is
    assert Q(S, "claim", "l1", "host-c", "50", "--types", "repair", "--push")[1].startswith("FR-Rep-A")
    assert Q(S, "claim", "l2", "host-c", "50", "--types", "repair", "--push")[0] == 1                                    # the full build stays: this lane never takes it
    assert [r["state"] for r in rows(S) if r["map"] == "FR-Full"] == ["queued"]
    S = S_(); Q(S, "add", "5", "repair", "FR-Rep-A", "host-b", "10", "t"); assert Q(S, "claim", "l0", "host-c", "50")[0] == 1                       # no --types: not its home, not taken
    assert Q(S, "claim", "l0", "host-b", "50")[1].startswith("FR-Rep-A")                                                                         # ... its home takes it
    S = S_(); Q(S, "add", "3", "full", "FR-Full", "host-a", "14", "t"); assert Q(S, "claim", "l0", "host-c", "50", "--types", "bogus")[0] == 2
    S = S_(); Q(S, "add", "5", "repair", "FR-Rep-A", "host-b", "10", "t"); Q(S, "not-on", "FR-Rep-A", "host-c", "needs a bake")
    assert Q(S, "claim", "l0", "host-c", "50", "--types", "repair", "--push")[0] == 1                                    # a not-on note still holds

@case
def repair_without_home_and_no_lane_warning():
    S = S_(); assert Q(S, "add", "1", "repair", "FR-X", "any", "10", "t")[0] == 2 and not rows(S)               # no home known: refused
    open(os.path.join(S, "homes.tsv"), "w").write("FR-X\thost-b\n")
    assert Q(S, "add", "1", "repair", "FR-X", "any", "10", "t")[0] == 0 and rows(S)[0]["home"] == "host-b"       # known: filled in
    open(os.path.join(S, "no_repair_hosts"), "w").write("host-b\n")
    assert Q(S, "add", "1", "repair", "FR-X", "host-b", "10", "t")[0] in (2, 3) and Q(S, "rm", "FR-X")[0] == 0 and Q(S, "add", "1", "repair", "FR-X", "any", "10", "t")[0] == 2 and not rows(S)      # that host runs no repairs
    os.remove(os.path.join(S, "no_repair_hosts")); assert Q(S, "add", "1", "repair", "FR-X", "any", "10", "t")[0] == 0
    ev = lambda: open(os.path.join(S, "events.log")).read().count("NO-LANE FR-X") if os.path.exists(os.path.join(S, "events.log")) else 0
    now = int(time.time())
    bq.warn_no_lane(S, now); assert ev() == 0                                                                  # just added
    os.makedirs(os.path.join(S, "lanes"), exist_ok=True); lane = os.path.join(S, "lanes", "l1.json")
    open(lane, "w").write(json.dumps({"lane": "l1", "host": "host-b", "state": "job", "seen": now + 2000}))
    bq.warn_no_lane(S, now + 2000); assert ev() == 0                                                           # a lane on its home lives
    open(lane, "w").write(json.dumps({"lane": "l1", "host": "host-b", "state": "ended", "seen": now + 2000}))
    bq.warn_no_lane(S, now + 2000); bq.warn_no_lane(S, now + 2100); assert ev() == 1                             # none: one event, not one per report

@case
def bake_caps_and_one_lock():
    base = tempfile.mkdtemp(); bd = tempfile.mkdtemp(); S = S_()
    conf = os.path.join(base, "lanes.conf")
    put(conf, "#h\nlx1\thost-a\tlocal\t7\t%s\tlocal\t1\t/\t0\t-\tSTEP_MEM=9g;BAKE_MEM=15g\nlx2\thost-a\tlocal\t8\t%s\tlocal\t1\t/\t0\t12g\t-\n" % (base, base))
    Q(S, "add", "3", "full", "FR-A", "host-a", "1", "t")
    job = 'echo "$MAP step=$FINISH_STEP_MEM bake=$FINISH_BAKE_MEM lock=$MAPPORT_BAKE_LOCK own=$ENVS" >> "%s/env.txt"' % base
    env = dict(os.environ, AUTO_S=S, AUTO_LANES_CONF=conf, AUTO_FREE_GB="50", AUTO_RAM_GB="200", AUTO_FREE_DISK_GB="500", LANE_SLEEP="1", LANE_JOB_CMD=job, LANE_BD=bd, LANE_BH="x")
    for lane in ("lx1", "lx2"):
        subprocess.run(["bash", os.path.join(HERE, "lane.sh"), lane, "run"], env=env, capture_output=True, text=True, timeout=120)
        Q(S, "add", "3", "full", "FR-Mars", "host-a", "1", "t", "--env", "FINISH_MEM=34g")
    lines = open(os.path.join(base, "env.txt")).read().splitlines()
    assert len(lines) == 2, lines
    locks = {l.split("lock=")[1].split(" ")[0] for l in lines}
    assert locks == {os.path.join(base, "work-mapport", "batch59", "bake.lock")}, locks                                     # every lane of the host: the same lock file
    text = "\n".join(lines)
    assert "step=9g bake=15g" in text or "step=10g bake=12g" in text, text                                                     # lane caps (the old finish_mem column = the bake cap)
    assert "own=FINISH_MEM=34g" in text                                                                                                  # a job's own FINISH_MEM reaches the leg
    rb = open(os.path.join(HERE, "..", "..", "..", "rebake.sh")).read()
    i = rb.index("bake_run() {"); j = rb.index("bake_unlock", i); bk = rb[i:j]                                                 # the first try, the second try and only then the unlock
    assert 'MAPPORT_MEM="$1"' in bk and "mapport_docker \"ut4-rebake-${MAP//" in bk and 'BAKE_CAP="${MAPPORT_BAKE_MEM:-$MAPPORT_MEM}"' in bk and 'bake_run "$BAKE_CAP"' in bk
    assert '_max="${MAPPORT_BAKE_RETRY_MAX:-24}"' in bk and bk.count("bake_run ") == 2              # the bake container alone gets the bake cap

@case
def reconvert_memory_rule():
    src = open(os.path.join(HERE, "..", "reconvert_map.sh")).read()
    blk = src[src.index("MEM=${FINISH_MEM:-}\nif"):src.index("fi\n", src.index("MEM=${FINISH_MEM:-}\nif")) + 3]
    def run(env, remote):
        r = subprocess.run(["bash", "-c", "REMOTE=%d\n%s\necho \"${MAPPORT_MEM:-unset} ${MAPPORT_BAKE_MEM:-unset}\"" % (remote, blk)], env=dict({k: v for k, v in os.environ.items() if not k.startswith(("FINISH_", "MAPPORT_MEM", "MAPPORT_BAKE"))}, **env), capture_output=True, text=True)
        return r.stdout.strip()
    assert run({"FINISH_MEM": "34g", "FINISH_STEP_MEM": "10g", "FINISH_BAKE_MEM": "16g"}, 0) == "34g 16g"                       # the job's own cap for steps; an explicit bake cap stays
    assert run({"FINISH_MEM": "34g"}, 1) == "34g 34g"
    assert run({"FINISH_STEP_MEM": "10g", "FINISH_BAKE_MEM": "16g"}, 1) == "10g 16g"
    assert run({}, 1) == "16g unset" and run({}, 0) == "unset unset"                                                           # nothing set: as before

@case
def rootless_back_to_one_builder():
    S = S_(); base = tempfile.mkdtemp(); os.makedirs(os.path.join(base, "work-mapport", "batch59", "auto-lanes"))
    conf = os.path.join(base, "lanes.conf")
    put(conf, "#h\nn1\thost-d\trootless\t78\t%s\tlocal\t1\t/\t0\t-\tRESERVE_GB=4\nn2\thost-d\trootless\t77\t%s\tlocal\t1\t/\t0\t-\tRESERVE_GB=4\n" % (base, base))
    env = dict(os.environ, AUTO_S=S, AUTO_LANES_CONF=conf, WATCH_BASE=base, WATCH_BQ="local")
    subprocess.run(["bash", os.path.join(HERE, "watch.sh"), "host-d", "once"], env=env, capture_output=True, text=True, timeout=60)
    LD = os.path.join(base, "work-mapport", "batch59", "auto-lanes")
    assert not os.path.exists(os.path.join(LD, "n2.stop")) and not os.path.exists(os.path.join(S, "alerts", "host-d-one-builder"))
    open(os.path.join(base, "GUARD_TRIPPED"), "w").write("x")
    subprocess.run(["bash", os.path.join(HERE, "watch.sh"), "host-d", "once"], env=env, capture_output=True, text=True, timeout=60)
    assert os.path.exists(os.path.join(LD, "n2.stop")) and not os.path.exists(os.path.join(LD, "n1.stop"))                      # the second builder ends after its job
    assert "back to one builder" in open(os.path.join(S, "alerts", "host-d-one-builder")).read()

@case
def quick_failures_stop_the_lane_not_the_queue():
    """host-d 2026-12-25: a host without one helper script sent 39 maps to trouble in 40 seconds"""
    S = S_()
    bq.QUICK_SECS = 120
    try:
        for m in ("FR-A", "FR-B", "FR-C"): Q(S, "add", "3", "full", m, "host-a", "14", "t")
        a = Q(S, "claim", "bad", "host-a", "64")[1].split("\t")[0]; assert Q(S, "done", a, "2", "--lane", "bad", "--secs", "1")[0] == 7
        b = Q(S, "claim", "bad", "host-a", "64")[1].split("\t")[0]; assert b != a                     # not the same map again on this lane
        assert Q(S, "done", b, "2", "--lane", "bad", "--secs", "1")[0] == 8                          # second in a row: the lane stops
        assert not bq.trouble_rows(S) and all(r["state"] == "queued" for r in rows(S)) and os.path.exists(os.path.join(S, "alerts", "lane-bad"))
        c = Q(S, "claim", "good", "host-a", "64")[1].split("\t")[0]; assert c == a
        assert Q(S, "done", c, "2", "--lane", "good", "--secs", "3")[0] == 0 and [t["map"] for t in bq.trouble_rows(S)] == [a]      # fails at once elsewhere too: the map's own fault
        d = Q(S, "claim", "good", "host-a", "64")[1].split("\t")[0]; assert Q(S, "done", d, "10", "--lane", "good", "--secs", "900")[0] == 0 and len(bq.trouble_rows(S)) == 2
    finally: bq.QUICK_SECS = 0

@case
def watch_children_do_not_keep_its_lock():
    t = open(os.path.join(HERE, "watch.sh")).read()
    for l in t.splitlines():
        if ('"$lane" start' in l or '"$first" start' in l or "tlane.sh" in l or "p3lane.sh" in l or "hostinfo.py" in l and "hi=$(" in l or "sync_tests.py" in l and "nohup" in l or 'bash -c "$HL_START_CMD"' in l) and not l.lstrip().startswith("#"): assert "8>&-" in l, l

@case
def host_report_and_cpu_alerts():
    import status, time as _t
    S = S_(); now = int(_t.time())
    Q(S, "add", "3", "full", "FR-W", "host-a", "99", "t")                                                                     # a job waits (nobody can take it: 99 GB)
    def put_hist(host, vals, lanes=(2, 4)):
        os.makedirs(os.path.join(S, "hosts"), exist_ok=True)
        hist = [[now - 60 * (len(vals) - 1 - i), v] for i, v in enumerate(vals)]
        json.dump({"host": host, "seen": now - 30, "cpu": vals[-1], "free_gb": 12.5, "lanes_run": lanes[0], "lanes_conf": lanes[1], "tests": 1, "hist": hist}, open(os.path.join(S, "hosts", host + ".json"), "w"))
    put_hist("host-a", [20] * 11); put_hist("host-b", [98] * 11); put_hist("host-d", [20, 99, 20, 99, 50, 60, 50, 60, 50, 60, 50])
    put_hist("host-c", [10, 10])                                                                                              # only 2 samples: no verdict yet
    txt, _a = status.build(S, now)
    al = txt[txt.index("## Alerts"):]
    assert "host host-a is 20 % busy" in al and "host host-b is 98 % busy" in al, al
    assert "host-d" not in al and "host-c is" not in al, al                                                                   # a single spike is no alert; too few samples neither
    assert "| host-a | 20 %" in txt and "12.5 GB" in txt and "2 / 4" in txt
    for f in os.listdir(os.path.join(S, "hosts")): pass
    Q(S, "claim", "x", "host-a", "200")                                                                                       # (nothing waits for a host that cannot take it: still queued)
    rc, o = Q(S, "host-report", "host-a", "55", "11.0", "2", "4", "0"); assert rc == 0
    d = json.load(open(os.path.join(S, "hosts", "host-a.json"))); assert d["cpu"] == 55 and len(d["hist"]) == 12 and d["free_gb"] == 11.0
    import hostinfo
    assert abs(hostinfo.busy((100, 1000), (190, 1100)) - 10.0) < 1e-6 and hostinfo.busy((0, 0), (0, 0)) == 0.0
    sp = os.path.join(tempfile.mkdtemp(), "stat"); open(sp, "w").write("cpu  10 0 10 80 0 0 0 0 0 0\n"); a = hostinfo.read_stat(sp)
    open(sp, "w").write("cpu  60 0 10 130 0 0 0 0 0 0\n"); assert abs(hostinfo.busy(a, hostinfo.read_stat(sp)) - 50.0) < 1e-6

@case
def scale_up_down_and_vanish():
    import time as _t
    S = S_(); now = int(_t.time())
    for i in range(6): Q(S, "add", "3", "full", "FR-S%d" % i, "host-a", "14", "t")
    def hist(vals, seen=0, host="host-a", step=60):
        os.makedirs(os.path.join(S, "hosts"), exist_ok=True)
        h = [[now - step * (len(vals) - 1 - i), v] for i, v in enumerate(vals)]
        json.dump({"host": host, "seen": now - seen, "cpu": vals[-1], "free_gb": 20, "lanes_run": 1, "lanes_conf": 4, "tests": 0, "hist": h}, open(os.path.join(S, "hosts", host + ".json"), "w"))
    def sc(run, last=0, mx=4, ram=64):
        return Q(S, "scale", "host-a", str(mx), str(run), str(last), "--ram", str(ram), "--step", "10g", "--bake", "16g", "--reserve", "6")[1].split()[0]
    assert sc(0) == "up"                                                                       # no lane, a job waits: start one at once
    hist([50] * 11); assert sc(1) == "up" and sc(3) == "up" and sc(4) == "hold"                # below 80 % for 10 minutes: one more, up to the maximum
    assert sc(1, last=now - 120) == "hold"                                                     # a change 2 minutes ago: the window restarts
    hist([85] * 11); assert sc(2) == "hold"                                                    # between 80 and 95: nothing
    hist([97] * 11); assert sc(3) == "down" and sc(1) == "hold"                                # above 95 %: one ends, never the last one
    hist([50, 99, 50, 99, 50, 50, 50, 50, 50, 50, 50]); assert sc(2) == "up"                   # one spike does not decide
    hist([50] * 11, seen=900); assert sc(2) == "hold"                                           # the host stopped reporting: no change
    for i in range(3): Q(S, "claim", "m%d" % i, "host-a", "50", "--ram", "200")                  # three lanes run with their caps (3 x 10 + one bake 16 = 46)
    hist([50] * 11); assert sc(3, ram=48) == "hold" and sc(3, ram=64) == "up"                   # a fourth: 4 x 10 + 16 = 56 > 48 - 6, but <= 64 - 6
    for i in range(3, 6): Q(S, "claim", "m%d" % i, "host-a", "50", "--ram", "200")              # all jobs taken: nothing waits, no new lane
    assert sc(2) == "hold"
    # the vanish case: a host whose lanes die with their jobs: the rows go back to the queue and the others take them
    S = S_(); Q(S, "add", "3", "full", "FR-V", "host-a", "14", "t")
    assert Q(S, "claim", "gone", "host-a", "40")[0] == 0
    p = os.path.join(S, "build.queue"); L = open(p).read().replace("\trunning\t", "\trunning\t"); 
    old = (_t.time() - 3 * 3600)
    os.makedirs(os.path.join(S, "lanes"), exist_ok=True)
    json.dump({"lane": "gone", "host": "host-a", "pid": 1, "map": "FR-V", "log": "", "container": "", "ts": int(old), "beat": int(old)}, open(os.path.join(S, "lanes", "gone.json"), "w"))
    Q(S, "release-stale"); assert Q(S, "claim", "other", "host-a", "40")[1].startswith("FR-V")

@case
def watch_scales_down_and_up():
    import time as _t
    S = S_(); base = tempfile.mkdtemp(); LD = os.path.join(base, "work-mapport", "batch59", "auto-lanes"); os.makedirs(LD)
    conf = os.path.join(base, "lanes.conf")
    put(conf, "#h\n" + "".join("w%d\thost-a\tlocal\t%d\t%s\tlocal\t1\t/\t0\t-\tSTEP_MEM=1g;BAKE_MEM=1g;RESERVE_GB=1\n" % (i, i, base) for i in (1, 2, 3)))
    sl = [subprocess.Popen(["sleep", "60"]) for _ in range(2)]
    try:
        for i, p in enumerate(sl): put(os.path.join(LD, "w%d.pid" % (i + 1)), "%d\n" % p.pid)
        Q(S, "add", "3", "full", "FR-X", "host-a", "1", "t")
        now = int(_t.time()); os.makedirs(os.path.join(S, "hosts"))
        def rep(v): json.dump({"host": "host-a", "seen": now, "cpu": v, "free_gb": 30, "lanes_run": 2, "lanes_conf": 3, "tests": 0, "hist": [[now - 60 * (10 - i), v] for i in range(11)]}, open(os.path.join(S, "hosts", "host-a.json"), "w"))
        env = dict(os.environ, AUTO_S=S, AUTO_LANES_CONF=conf, WATCH_BASE=base, WATCH_BQ="local", WATCH_MAX_LANES="3", WATCH_CPU_SECS="0", AUTO_RAM_GB="64", LANE_SLEEP="1", LANE_JOB_CMD="true", AUTO_FREE_GB="50", AUTO_FREE_DISK_GB="500")
        run = lambda: subprocess.run(["bash", os.path.join(HERE, "watch.sh"), "host-a", "once"], env=env, capture_output=True, text=True, timeout=60)
        rep(98); run()
        assert os.path.exists(os.path.join(LD, "w2.stop")) and open(os.path.join(LD, "w2.stopwhy")).read().strip() == "scale" and not os.path.exists(os.path.join(LD, "w1.stop"))   # the newest ends after its job
        os.remove(os.path.join(LD, "scale.last")); rep(40); run()
        assert os.path.exists(os.path.join(LD, "w3.pid")) or os.path.exists(os.path.join(LD, "watch.log"))
        log = open(os.path.join(LD, "watch.log")).read(); assert "scale down" in log and "scale up" in log and "starting" not in log.split("scale up")[0][-1:]
        assert not os.path.exists(os.path.join(LD, "w2.stop")) or "scale up" in log                                                   # (w2 is still alive: w3 or w2 takes the new slot)
    finally:
        for p in sl: p.kill()

@case
def remote_test_claim_done_vanish():
    import time as _t, hashlib
    S = S_(); d = tempfile.mkdtemp()
    def pak(m, body):
        p = os.path.join(d, m + ".pak"); open(p, "wb").write(body); return p, hashlib.sha256(body).hexdigest()
    pa, sa = pak("FR-A", b"aaa"); pb, sb = pak("FR-B", b"bbb"); pc, sc_ = pak("FR-C", b"ccc")
    for m, p, s in (("FR-A", pa, sa), ("FR-B", pb, sb), ("FR-C", pc, sc_)):
        A.append_line(os.path.join(S, "test.queue"), [m, p, s, "c0ffee", "2026-12-25T10:00:0%dZ" % "ABC".index(m[-1])])
    A.append_line(os.path.join(S, "test.pushed"), ["FR-B", sb, "pushed", A.utc()])                       # host-c's runner has FR-B (just pushed): not offered
    rc, o = Q(S, "test-claim", "host-d-t1"); assert rc == 0 and o.split("\t")[0] == "FR-A", o
    rc, o = Q(S, "test-claim", "host-d-t2"); assert rc == 0 and o.split("\t")[0] == "FR-C", o            # one test, one runner
    assert Q(S, "test-claim", "host-d-t3")[0] == 1
    assert Q(S, "test-beat", "host-d-t1", "FR-A", sa)[0] == 0 and Q(S, "test-beat", "host-d-t2", "FR-A", sa)[0] == 1
    # done: the runner's lines reach route.py, the pak is marked handled so sync_tests never pushes it
    js = json.dumps({"phase3": [["FR-A", sa, "PASS", "pass", "2026-12-25T11:00:00Z"]], "trouble": [], "headless": [["FR-A", "PASS"]]})
    r = subprocess.run(["python3", os.path.join(HERE, "bq.py"), "--state", S, "test-done", "host-d-t1", "FR-A", sa], input=js, capture_output=True, text=True); assert r.returncode == 0, r.stdout + r.stderr
    import route; route.route(S)
    assert [x[0] for x in A.read_tsv(os.path.join(S, "phase3.list"), 4)] == ["FR-A"]
    assert A.read_tsv(os.path.join(S, "pull", "remote_phase3.tsv"), 5)[0][-1] == "host-d"
    assert any(x[0] == "FR-A" and x[2].startswith("remote:") for x in A.read_tsv(os.path.join(S, "test.pushed"), 3))
    # the vanish case: t2 stops beating for 20 minutes: its test goes back, to another runner
    p = os.path.join(S, "tclaims", "FR-C-%s.json" % sc_[:12]); c = json.load(open(p)); c["beat"] -= 1200; json.dump(c, open(p, "w"))
    rc, o = Q(S, "test-claim", "host-d-t3"); assert rc == 0 and o.split("\t")[0] == "FR-C", o
    assert json.load(open(p))["fails"] == 1 and json.load(open(p))["runner"] == "host-d-t3"
    Q(S, "test-fail", "host-d-t3", "FR-C", sc_, "no image"); assert json.load(open(p))["fails"] == 2
    assert Q(S, "test-claim", "host-d-t1")[0] == 1                                                      # two failures on remote runners: host-c's runner keeps it (sync pushes it)
    assert Q(S, "wants-test")[0] == 1
    # host-c pushed FR-B 40 minutes ago and has no verdict: a remote runner may take it
    L = open(os.path.join(S, "test.pushed")).read().replace("FR-B\t%s\tpushed\t" % sb, "FR-B\t%s\tpushed\t2026-12-25T00:00:00Z\tX" % sb) if False else None
    rows = A.read_tsv(os.path.join(S, "test.pushed"), 3); A.write_tsv(os.path.join(S, "test.pushed"), [[r[0], r[1], r[2], "2020-01-01T00:00:00Z" if r[0] == "FR-B" else r[3]] for r in rows])
    assert Q(S, "wants-test")[0] == 0 and Q(S, "test-claim", "host-d-t1")[1].startswith("FR-B")
    # sync_tests leaves a live claim alone
    import sync_tests
    class R:
        puts = []
        def free_gb(self): return 500
        def put(self, src, dst): R.puts.append(os.path.basename(src)); return True
        def sh(self, *a): return subprocess.CompletedProcess([], 0)
        def append(self, *a): return True
    sync_tests.push(S, R()); assert R.puts == ["FR-C.pak"], R.puts                                       # FR-C (2 remote failures) goes to host-c; FR-B is claimed, FR-A done

@case
def tlane_runs_a_test_end_to_end():
    import hashlib
    S = S_(); base = tempfile.mkdtemp(); d = tempfile.mkdtemp()
    p = os.path.join(d, "FR-T.pak"); open(p, "wb").write(b"tt"); sha = hashlib.sha256(b"tt").hexdigest()
    A.append_line(os.path.join(S, "test.queue"), ["FR-T", p, sha, "c0ffee", "2026-12-25T10:00:00Z"])
    conf = os.path.join(base, "lanes.conf"); put(conf, "#h\nn1\thost-d\trootless\t78\t%s\tlocal\t1\t/\t0\t-\tRESERVE_GB=1\n" % base)
    cmd = 'mkdir -p "$HOME_DIR/routing"; printf "%s\\t%s\\tPASS\\tpass\\t2026-12-25T11:00:00Z\\n" "$MAP" "$SHA" > "$HOME_DIR/routing/phase3.tsv"; test -f "$HOME_DIR/inbox/$MAP-${SHA:0:12}.pak"'
    env = dict(os.environ, AUTO_S=S, AUTO_LANES_CONF=conf, BASE=base, BQ="local", TLANE_CMD=cmd)
    r = subprocess.run(["bash", os.path.join(HERE, "tlane.sh"), "host-d", "1", "run"], env=env, capture_output=True, text=True, timeout=60)
    log = open(os.path.join(base, "work-mapport", "batch59", "auto-lanes", "t1.log")).read()
    assert "DONE FR-T" in log, log
    rows_ = A.read_tsv(os.path.join(S, "pull", "remote_phase3.tsv"), 5); assert rows_ and rows_[0][:3] == ["FR-T", sha, "PASS"]
    # paused by the guard's soft stage: no test is taken
    A.append_line(os.path.join(S, "test.queue"), ["FR-U", p, sha, "c0ffee", "2026-12-25T10:01:00Z"])
    open(os.path.join(base, "TESTS_PAUSED"), "w").write(str(int(__import__("time").time())))
    subprocess.run(["bash", os.path.join(HERE, "tlane.sh"), "host-d", "1", "run"], env=env, capture_output=True, text=True, timeout=60)
    assert Q(S, "wants-test")[0] == 0 or not os.path.exists(os.path.join(S, "tclaims", "FR-U-%s.json" % sha[:12]))

os.environ["AUTO_NO_FETCH"] = "1"      # no test asks the network


@case
def unpublished_counts_the_release_not_the_archive():
    """a map pulled from the release is not public although its pak is in the archive; every map gets one line with its next step"""
    import unpublished as U
    S = S_(); d = tempfile.mkdtemp(); B = os.path.dirname(S.rstrip("/")); asked = []
    def get(u):
        asked.append(u); return {"id": 7} if "tags" in u else [{"name": "FR-Heist%s-Recovered-LinuxNoEditor.pak" % x, "digest": "sha256:aa", "updated_at": "t"} for x in ("", "+")] if "page=1" in u else []
    U.fetch(S, get); assert set(U.public(S)) == {"FR-Heist", "FR-Heist+"} and bq.published_maps(S) == {"FR-Heist", "FR-Heist+"}
    n = len(asked); U.fetch(S, get); assert len(asked) == n                                             # not again within 20 minutes
    put(os.path.join(S, "universe.txt"), "FR-Heist FR-Pulled FR-Author FR-Queued FR-Stuck\n"); put(os.path.join(S, "never.tsv"), "FR-Author\tan author's test\n")
    Q(S, "add", "1", "full", "FR-Queued", "host-a", "14", "old stair rule"); bq.trouble_add(S, "FR-Stuck", "s" * 64, "stuck", "3 bots stand", "log")
    p = os.path.join(d, "x.pak"); put(p, "x")
    for m, c in (("FR-Stuck", "s"), ("FR-Pulled", "p")): A.append_line(os.path.join(S, "test.queue"), [m, p, c * 64, "c0", "2026-12-25T10:00:00Z"])
    U.write(S, handoff=d); o = open(os.path.join(S, "UNPUBLISHED.md")).read(); row = {l.split(" | ")[0][2:]: l for l in o.splitlines() if l.startswith("| FR-")}
    assert set(row) == {"FR-Pulled", "FR-Author", "FR-Queued", "FR-Stuck"} and "Linux 1," in o and "of 4 to be published" in o, o
    assert "closed" in row["FR-Author"] and "old stair rule" in row["FR-Queued"] and "bot test" in row["FR-Pulled"], o
    put(os.path.join(S, "cookfail.tsv"), "FR-Heist\tmac\tFATAL: only 6 GB free on the scratch disk\t2026-12-26T11:05:00Z\n")      # a failed Mac cook is named with its reason
    put(os.path.join(S, "release", "mac.tsv"), "FR-Other-Recovered-MacNoEditor.pak\tbb\tt\n")
    U.write(S, handoff=d); o = open(os.path.join(S, "UNPUBLISHED.md")).read()
    assert "public on Linux but not on mac: FR-Heist because: FATAL: only 6 GB free" in o, o
    os.makedirs(os.path.join(B, "..", "ready"), exist_ok=True)                                              # a ready record the publisher skips (cook FAILED) is named with its field
    put(os.path.join(B, "..", "ready", "FR-Skipped.json"), json.dumps({"map": "FR-Skipped", "status": "ready", "paks": {"linux": {"cook": "FAILED", "pak": "OK"}}}))
    U.write(S, handoff=d); o = open(os.path.join(S, "UNPUBLISHED.md")).read()
    assert "FR-Skipped because: paks.linux.cook FAILED in the record" in o, o


@case
def a_pull_hold_beats_a_ready_record():
    """2026-12-26: two maps taken offline still said ready in their records; the lists must follow the hold"""
    import unpublished as U
    S = S_(); d = tempfile.mkdtemp(); sha = "a" * 64; os.environ["AUTO_READY_DIR"] = d
    try:
        put(os.path.join(d, "FR-X.json"), json.dumps({"status": "ready", "paks": {"linux": {"sha256": sha}}}))
        h = os.path.join(S, "..", "claims", "FR-X", "hold"); rec = {"status": "ready"}
        assert bq.released(S, "FR-X", sha) and "released" in U.step("FR-X", None, None, rec, sha, "PASS", "", "", None, d)[0]
        os.makedirs(os.path.dirname(h), exist_ok=True)
        for t in ("PULL 2026-12-26: no floor", "half of the map has no ground\nPULL 2026-12-26: x"):
            put(h, t); assert not bq.released(S, "FR-X", sha), t
            miss, who = U.step("FR-X", None, None, rec, sha, "PASS", t, "", None, d); assert who == "reviewer" and "hold: " in miss and "\n" not in miss, miss
        put(h, "WAIT: a look"); assert bq.released(S, "FR-X", sha)                                      # only a pull overrides the record
    finally: os.environ.pop("AUTO_READY_DIR", None)


@case
def phase3_prep_queue_and_lane():
    import time as _t
    S = S_(); d = tempfile.mkdtemp(); pub = tempfile.mkdtemp(); os.environ["AUTO_PUBLISHED_DIR"] = pub
    try:
        open(os.path.join(pub, "FR-Pub-Recovered-LinuxNoEditor.pak"), "w").write("x")
        for i, m in enumerate(("FR-Pub", "FR-New", "FR-Building", "FR-Old")):
            p = os.path.join(d, m + ".pak"); open(p, "wb").write(m.encode())
            A.append_line(os.path.join(S, "test.queue"), [m, p, "%064x" % i, "c0", "2026-12-25T10:00:0%dZ" % i])
        A.write_tsv(os.path.join(S, "phase3.list"), [[m, "%064x" % i, "pass", "t"] for i, m in enumerate(("FR-Pub", "FR-New", "FR-Building"))])
        Q(S, "add", "3", "full", "FR-Building", "host-a", "14", "t")                                  # in build.queue: no preparation for it
        rc, o = Q(S, "p3-claim", "host-b-p1", "look,drop,walk"); f = o.split("\t")
        assert rc == 0 and f[:2] == ["FR-New", "look"], o                                             # unpublished first
        assert [Q(S, "p3-claim", "host-b-p1", "drop,walk")[1].split("\t")[:2] for _ in range(2)] == [["FR-New", "drop"], ["FR-New", "walk"]]
        assert Q(S, "p3-claim", "host-b-p2", "look")[1].split("\t")[:2] == ["FR-Pub", "look"]            # the kinds a host may run
        assert Q(S, "p3-claim", "host-a-p1", "look")[0] == 1                                          # nothing left of that kind (FR-Building and FR-Old never)
        rows = {(r["map"], r["kind"]): r for r in bq.A.table(os.path.join(S, "p3prep.tsv"), bq.P3_COLS, 5)}
        assert ("FR-Building", "look") not in rows and ("FR-Old", "look") not in rows
        assert Q(S, "p3-done", "host-b-p1", "FR-New", "look", "0", "ok")[0] == 0 and Q(S, "p3-done", "host-b-p1", "FR-New", "drop", "1", "boom")[0] == 0
        assert Q(S, "p3-claim", "host-b-p1", "drop")[1].split("\t")[:2] == ["FR-New", "drop"]           # one retry after a failure
        # a vanished client: no beat for 20 minutes, the job goes back
        rs = bq.A.table(os.path.join(S, "p3prep.tsv"), bq.P3_COLS, 5)
        for r in rs:
            if r["runner"] == "host-b-p2": r["beat"] = str(int(_t.time()) - 1200)
        bq.p3_save(S, rs)
        assert Q(S, "p3-claim", "host-a-p1", "look")[1].split("\t")[:2] == ["FR-Pub", "look"]
        assert Q(S, "p3-claim", "host-b-p9", "walk")[0] in (0, 1)
        rs = bq.A.table(os.path.join(S, "p3prep.tsv"), bq.P3_COLS, 5); w = next((r for r in rs if r["runner"] == "host-b-p9"), None)
        if w:
            assert Q(S, "p3-done", "host-b-p9", w["map"], "walk", "79", "later")[0] == 0 and Q(S, "p3-claim", "host-b-p9", "walk")[1].split("\t")[:2] == [w["map"], "walk"]
            tries = [r["tries"] for r in bq.A.table(os.path.join(S, "p3prep.tsv"), bq.P3_COLS, 5) if r["runner"] == "host-b-p9"]; assert tries == ["1"], tries                  # 79: the try is not counted
            assert Q(S, "p3-done", "host-b-p9", w["map"], "walk", "78", "no spec")[0] == 0
            assert [r["state"] for r in bq.A.table(os.path.join(S, "p3prep.tsv"), bq.P3_COLS, 5) if r["map"] == w["map"] and r["kind"] == "walk"] == ["skipped"]
        # the lane end to end with a stand-in command; host-a = looks only
        S2 = S_(); base = tempfile.mkdtemp(); p = os.path.join(d, "FR-New.pak")
        A.append_line(os.path.join(S2, "test.queue"), ["FR-New", p, "%064x" % 1, "c0", "2026-12-25T10:00:00Z"]); A.write_tsv(os.path.join(S2, "phase3.list"), [["FR-New", "%064x" % 1, "pass", "t"]])
        conf = os.path.join(base, "lanes.conf"); hc = os.path.join(base, "hosts.conf"); pc = os.path.join(base, "p3.conf")
        put(conf, "#h\nn3\thost-a\tlocal\t1\t%s\tlocal\t1\t/\t0\t-\t-\n" % base); put(hc, "host-a\t4\t0\t1\tlook,drop\t85\n"); put(pc, "look\techo look-$P3_MAP-$P3_EVIDENCE > $P3_OUT/pic.txt\ndrop\texit 3\n")
        env = dict(os.environ, AUTO_S=S2, AUTO_LANES_CONF=conf, AUTO_HOSTS_CONF=hc, AUTO_P3_CONF=pc, BASE=base, BQ="local", P3_FAST_S="0")
        subprocess.run(["bash", os.path.join(HERE, "p3lane.sh"), "host-a", "1", "run"], env=env, capture_output=True, text=True, timeout=60)
        out = os.path.join(base, "work-mapport", "batch59", "p3prep", "FR-New-%s" % ("%064x" % 1)[:12])
        assert open(os.path.join(out, "look", "pic.txt")).read().strip() == "look-FR-New-looks-only"
        assert "looks only" in open(os.path.join(out, "look", "RESULT.txt")).read() and "rc=3" in open(os.path.join(out, "drop", "RESULT.txt")).read()
        st = {(r["kind"]): r["state"] for r in bq.A.table(os.path.join(S2, "p3prep.tsv"), bq.P3_COLS, 5)}
        assert st["look"] == "done" and st["drop"] == "failed" and "walk" not in st or st.get("walk") == "queued", st      # drop: 2 tries then failed; walk has no command: never claimed
    finally:
        os.environ.pop("AUTO_PUBLISHED_DIR", None)

@case
def tlane_without_tools_claims_nothing():
    import hashlib
    S = S_(); base = tempfile.mkdtemp(); d = tempfile.mkdtemp()
    p = os.path.join(d, "FR-T.pak"); open(p, "wb").write(b"tt"); sha = hashlib.sha256(b"tt").hexdigest()
    A.append_line(os.path.join(S, "test.queue"), ["FR-T", p, sha, "c0ffee", "2026-12-25T10:00:00Z"])
    conf = os.path.join(base, "lanes.conf"); put(conf, "#h\nn1\thost-d\trootless\t78\t%s\tlocal\t1\t/\t0\t-\tRESERVE_GB=1\n" % base)
    env = dict(os.environ, AUTO_S=S, AUTO_LANES_CONF=conf, BASE=base, BQ="local"); env.pop("TLANE_CMD", None)
    subprocess.run(["bash", os.path.join(HERE, "tlane.sh"), "host-d", "1", "run"], env=env, capture_output=True, text=True, timeout=60)
    assert not os.path.isdir(os.path.join(S, "tclaims")) or not os.listdir(os.path.join(S, "tclaims"))                      # nothing claimed, so no failed test
    assert "gametest" in open(os.path.join(S, "alerts", "tests-tools-host-d")).read()

@case
def old_converter_takes_no_job():
    """S/required.tsv: a lane whose installed files lack a required fix claims nothing and goes on by itself after the install"""
    import signal
    S = S_(); base = tempfile.mkdtemp(); bd = tempfile.mkdtemp(); conf = os.path.join(base, "lanes.conf")
    put(conf, "#h\nlt5\thost-a\tlocal\t8\t%s\tlocal\t1\t/\t0\t-\t-\n" % base); put(os.path.join(base, "work-mapport", "nav_editor_build.py"), "old\n")
    Q(S, "add", "3", "full", "FR-W", "host-a", "1", "t"); put(os.path.join(S, "required.tsv"), "nav_editor_build.py\t2 * specs()\n")
    env = dict(os.environ, AUTO_S=S, AUTO_LANES_CONF=conf, AUTO_FREE_GB="50", AUTO_FREE_DISK_GB="500", LANE_SLEEP="1", LANE_BD=bd, LANE_BH="x",
               LANE_JOB_CMD='mkdir -p "%s/recovered/$MAP/paks"; echo x > "%s/recovered/$MAP/paks/$MAP-Recovered-LinuxNoEditor.pak"' % (bd, bd))
    p = subprocess.Popen(["bash", os.path.join(HERE, "lane.sh"), "lt5", "run"], env=env, start_new_session=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        f = os.path.join(S, "alerts", "lane-old-host-a")
        for _ in range(60):
            if os.path.exists(f): break
            time.sleep(0.5)
        assert os.path.exists(f) and rows(S)[0]["state"] == "queued"
    finally: os.killpg(p.pid, signal.SIGKILL)
    put(os.path.join(base, "work-mapport", "nav_editor_build.py"), "need = 2 * specs() + 100\n")
    subprocess.run(["bash", os.path.join(HERE, "lane.sh"), "lt5", "run"], env=env, capture_output=True, timeout=60); assert A.current_paks(S).get("FR-W")

@case
def status_nav_graph_column_and_void():
    import status
    S = S_(); rec = tempfile.mkdtemp(); tool = os.path.join(tempfile.mkdtemp(), "nav.py"); cnt = os.path.join(rec, "calls.txt")
    open(tool, "w").write("import sys\nopen(%r,'a').write(sys.argv[1]+'\\n')\nprint('NAV-LINKS-CHECK FAIL doors=1 the graph was saved before it was finished' if 'FR-Half' in sys.argv[1] else ('NAV-LINKS-CHECK NA x' if 'FR-Odd' in sys.argv[1] else 'NAV-LINKS-CHECK OK doors=1'))\n" % cnt)
    for m in ("FR-Full", "FR-Half", "FR-Odd"):
        os.makedirs(os.path.join(rec, m)); open(os.path.join(rec, m, m + ".umap"), "wb").write(b"x")
    d = tempfile.mkdtemp()
    for i, m in enumerate(("FR-Full", "FR-Half", "FR-Odd", "FR-NoUmap")):
        p = os.path.join(d, m + ".pak"); open(p, "wb").write(m.encode()); A.append_line(os.path.join(S, "test.queue"), [m, p, "%064x" % i, "c0", "2026-12-25T10:00:0%dZ" % i])
    A.write_tsv(os.path.join(S, "phase3.list"), [[m, "%064x" % i, "pass", "t"] for i, m in enumerate(("FR-Full", "FR-Half", "FR-Odd"))])
    os.environ["AUTO_RECOVERED"] = rec; os.environ["AUTO_NAVCHECK"] = tool
    try:
        txt, _a = status.build(S)
        assert "full 1, unfinished 1, unknown 2" in txt, txt
        row = {l.split("|")[1].strip(): l for l in txt.splitlines() if l.startswith("| FR-")}
        assert "void (graph)" in row["FR-Half"] and "| unfinished |" in row["FR-Half"] and "| full |" in row["FR-Full"] and "void" not in row["FR-Full"] and "| unknown |" in row["FR-NoUmap"], row
        n = len(open(cnt).read().split()); status.build(S); assert len(open(cnt).read().split()) == n, "the checker ran again for an unchanged file"          # cached by file time and size
        time_ = os.path.join(rec, "FR-Full", "FR-Full.umap"); open(time_, "wb").write(b"xx"); status.build(S); assert len(open(cnt).read().split()) == n + 1, open(cnt).read()   # only FR-Full again (a changed file); FR-Odd stays cached
    finally:
        os.environ.pop("AUTO_RECOVERED", None); os.environ.pop("AUTO_NAVCHECK", None)

@case
def claims_carried_both_ways():
    import hashlib, sync_tests, time as _t
    S = S_(); d = tempfile.mkdtemp(); hl = tempfile.mkdtemp(); C = os.path.join(hl, "claims"); os.makedirs(C)
    sync_tests.HL_DIR = hl; os.environ["HL_LOCAL"] = "1"
    try:
        rem = sync_tests.Remote()
        def pak(m, i):
            p = os.path.join(d, m + ".pak"); open(p, "wb").write(m.encode()); sha = hashlib.sha256(m.encode()).hexdigest()
            A.append_line(os.path.join(S, "test.queue"), [m, p, sha, "c0", "2026-12-25T10:00:0%dZ" % i]); return sha
        sa, sb, sc_ = pak("FR-A", 1), pak("FR-B", 2), pak("FR-C", 3)
        open(os.path.join(C, "FR-A-" + sa[:12]), "w").write("host-c 2026-12-25T10:00:00Z\n")                      # host-c's daemon runs FR-A
        open(os.path.join(C, "FR-B-" + sb[:12]), "w").write("host-e-1 2026-12-25T10:00:00Z\n")                 # a host-e slot has FR-B
        sync_tests.claims(S, rem)
        rc, o = Q(S, "test-claim", "host-d-t1"); assert rc == 0 and o.split("\t")[0] == "FR-C", o                  # neither FR-A nor FR-B: host-c and host-e have them
        assert Q(S, "wants-test")[0] == 1
        sync_tests.claims(S, rem)                                                                                  # our claim reaches host-c's directory
        f = os.path.join(C, "FR-C-" + sc_[:12]); assert open(f).read().split()[0] == "host-d-t1", os.listdir(C)
        old = _t.time() - 600; os.utime(f, (old, old)); sync_tests.claims(S, rem); assert _t.time() - os.path.getmtime(f) < 60          # renewed by touch
        # a claim that ended: its file goes away, a foreign file stays
        Q(S, "test-fail", "host-d-t1", "FR-C", sc_, "x"); sync_tests.claims(S, rem)
        assert not os.path.exists(f) and os.path.exists(os.path.join(C, "FR-A-" + sa[:12]))
        # the vanish case, both sides: the runner stops beating: the claim file is deleted here, the test goes back
        p = os.path.join(S, "tclaims", "FR-C-%s.json" % sc_[:12]); c = json.load(open(p)); c["fails"] = 0; json.dump(c, open(p, "w"))
        assert Q(S, "test-claim", "host-d-t2")[0] == 0; sync_tests.claims(S, rem); assert os.path.exists(f)
        c = json.load(open(p)); c["beat"] -= 1200; json.dump(c, open(p, "w")); sync_tests.claims(S, rem); assert not os.path.exists(f)
        # host-c got the pak first (race): our claim is dropped
        c = json.load(open(p)); c["fails"] = 2; json.dump(c, open(p, "w"))
        os.remove(os.path.join(C, "FR-B-" + sb[:12])); sync_tests.claims(S, rem); rc, o = Q(S, "test-claim", "host-d-t3"); assert o.split("\t")[0] == "FR-B", o            # FR-B is free now (host-e finished)
        open(os.path.join(C, "FR-B-" + sb[:12]), "w").write("host-c 2026-12-25T11:00:00Z\n"); sync_tests.claims(S, rem)
        assert json.load(open(os.path.join(S, "tclaims", "FR-B-%s.json" % sb[:12])))["runner"] == "" and Q(S, "test-beat", "host-d-t3", "FR-B", sb)[0] == 1
        # a stale foreign claim (31 minutes) does not hold the pak
        open(os.path.join(C, "FR-A-" + sa[:12]), "w").write("host-c x\n"); old = _t.time() - 1900; os.utime(os.path.join(C, "FR-A-" + sa[:12]), (old, old)); sync_tests.claims(S, rem)
        assert Q(S, "test-claim", "host-d-t4")[1].split("\t")[0] == "FR-A"
    finally:
        os.environ.pop("HL_LOCAL", None)

@case
def p3_finding_of_a_provisional_host_goes_to_another():
    S = S_(); d = tempfile.mkdtemp(); os.environ["AUTO_PUBLISHED_DIR"] = tempfile.mkdtemp()
    p = os.path.join(d, "FR-Ash.pak"); open(p, "wb").write(b"x"); A.append_line(os.path.join(S, "test.queue"), ["FR-Ash", p, "%064x" % 1, "c0", "2026-12-25T10:00:00Z"])
    A.write_tsv(os.path.join(S, "phase3.list"), [["FR-Ash", "%064x" % 1, "pass", "t"]])
    assert Q(S, "p3-claim", "host-d-p1", "walk")[0] == 0 and Q(S, "p3-done", "host-d-p1", "FR-Ash", "walk", "76", "finding on host-d (walk)")[0] == 0
    assert Q(S, "p3-claim", "host-d-p2", "walk")[0] == 1 and Q(S, "p3-claim", "host-b-p1", "walk")[1].split("\t")[:2] == ["FR-Ash", "walk"]
    t = open(os.path.join(HERE, "p3cmds_rl.sh")).read(); assert t.index("exit 76") < t.index("floor3/$LOGF\" < ") and "host=$P3_HOST/" in t


@case
def p3_first_and_walks_last():
    S = S_(); d = tempfile.mkdtemp(); pub = tempfile.mkdtemp(); os.environ["AUTO_PUBLISHED_DIR"] = pub
    ms = ("FR-Ash", "FR-Eight", "FR-Oak")
    for i, m in enumerate(ms):
        p = os.path.join(d, m + ".pak"); open(p, "wb").write(m.encode()); A.append_line(os.path.join(S, "test.queue"), [m, p, "%064x" % i, "c0", "2026-12-25T10:00:0%dZ" % i])
    A.write_tsv(os.path.join(S, "phase3.list"), [[m, "%064x" % i, "pass", "t"] for i, m in enumerate(ms)])
    c = lambda: tuple(Q(S, "p3-claim", "host-b-p1", "drop,walk")[1].split("\t")[:2])
    assert Q(S, "p3-first", "FR-Oak")[1].strip() == "FR-Oak"
    assert [c() for _ in range(6)] == [("FR-Oak", "drop"), ("FR-Oak", "walk"), ("FR-Ash", "drop"), ("FR-Eight", "drop"), ("FR-Ash", "walk"), ("FR-Eight", "walk")]
    assert "empty" in Q(S, "p3-first", "none")[1] and "empty" in Q(S, "p3-first")[1]


@case
def p3_claim_all_kinds_of_one_map():
    S = S_(); d = tempfile.mkdtemp(); pub = tempfile.mkdtemp(); os.environ["AUTO_PUBLISHED_DIR"] = pub
    ms = ("FR-Ash", "FR-Oak")
    for i, m in enumerate(ms):
        p = os.path.join(d, m + ".pak"); open(p, "wb").write(m.encode()); A.append_line(os.path.join(S, "test.queue"), [m, p, "%064x" % i, "c0", "2026-12-25T10:00:0%dZ" % i])
    A.write_tsv(os.path.join(S, "phase3.list"), [[m, "%064x" % i, "pass", "t"] for i, m in enumerate(ms)])
    rc, o = Q(S, "p3-claim", "host-b-p1", "look,drop,walk", "--all-kinds"); f = o.split("\t")
    assert rc == 0 and f[0] == "FR-Ash" and f[1] == "look,drop,walk" and f[3] == "%064x" % 0, o                       # one claim, one map, every kind in order
    rows = bq.A.table(os.path.join(S, "p3prep.tsv"), bq.P3_COLS, 5)
    assert {(r["kind"], r["state"], r["runner"]) for r in rows if r["map"] == "FR-Ash"} == {(k, "running", "host-b-p1") for k in ("look", "drop", "walk")}
    assert all(r["state"] == "queued" for r in rows if r["map"] == "FR-Oak")                                          # nothing of the other map
    assert Q(S, "p3-claim", "host-b-p2", "drop,walk", "--all-kinds")[1].split("\t")[:2] == ["FR-Oak", "drop,walk"]       # only the kinds this slot may run
    assert Q(S, "p3-done", "host-b-p1", "FR-Ash", "drop", "1", "boom")[0] == 0 and Q(S, "p3-done", "host-b-p1", "FR-Ash", "look", "0", "ok")[0] == 0   # each kind ends on its own
    assert Q(S, "p3-claim", "host-b-p1", "look,drop,walk", "--all-kinds")[1].split("\t")[:2] == ["FR-Oak", "look"]       # a host with looks: the open look comes before a drop
    assert Q(S, "p3-claim", "host-b-p1", "look,drop,walk", "--all-kinds")[1].split("\t")[:2] == ["FR-Ash", "drop"]       # the failed drop is the only open row of FR-Ash


@case
def p3_found_look_settles_the_row_and_status_counts_everything():
    import p3stats, status, time as _t
    S = S_(); d = tempfile.mkdtemp(); pub = tempfile.mkdtemp(); os.environ["AUTO_PUBLISHED_DIR"] = pub
    ms = ("FR-Ash", "FR-Oak", "FR-Elm")
    for i, m in enumerate(ms):
        p = os.path.join(d, m + ".pak"); open(p, "wb").write(m.encode()); A.append_line(os.path.join(S, "test.queue"), [m, p, "%064x" % i, "c0", "2026-12-25T10:00:0%dZ" % i])
    A.write_tsv(os.path.join(S, "phase3.list"), [[m, "%064x" % i, "pass", "t"] for i, m in enumerate(ms)])
    now = _t.time(); u = lambda ago: _t.strftime("%Y-%m-%dT%H:%M:%SZ", _t.gmtime(now - ago))
    res = os.path.join(d, "results.tsv"); hd = "map\tverdict\tloaded\tmissing\tunbuilt\tdark_max\tdark_mean\tstatus\tchecked_utc\texe\t-\thost\t-\t-\n"
    open(res, "w").write(hd + "FR-Ash\tPASS\t1\t0\t0\t0\t0\tpending\t%s\tx\t-\thost-a\t-\t-\n" % u(600)          # newer than the pak: counts
                         + "FR-Oak\tPASS\t1\t0\t0\t0\t0\tpending\t2025-12-25T09:00:00Z\tx\t-\thost-a\t-\t-\n"           # older than the pak: does not
                         + "FR-Elm\tFAIL\t0\t0\t0\t0\t0\tpending\t%s\tx\t-\thost-a\t-\t-\n" % u(300))                  # did not load: does not
    assert "FR-Oak" not in p3stats.found_looks(S, A.current_paks(S))
    open(res, "a").write("FR-Oak\tWARN\t1\t1\t0\t0\t0\tpending\t%s\tx\t-\thost-a\t-\t-\n" % u(100))                 # newer than the pak but one thing missing: release_map would reject it, the job stays queued
    assert "FR-Oak" not in p3stats.found_looks(S, A.current_paks(S))
    dq = os.path.join(d, "dropq.log"); wq = os.path.join(d, "walkq.log")
    open(dq, "w").write("== %s FR-Ash v1 pak=aa host=host-a looks-and-drops\nVOLUME-CLIENT OK\n== %s FR-Oak rp-1 pak=bb\n" % (u(1200), "2025-12-25T09:00:00Z"))
    open(wq, "w").write("== %s FR-Ash v1 pak=aa host=host-a looks-and-walks\n" % u(900))
    os.environ.update(CHECK_RESULTS="host-a=" + res, CHECK_DROPQ=dq, CHECK_WALKQ=wq)
    try:
        assert Q(S, "p3-claim", "host-b-p1", "look")[1].split("\t")[:2] == ["FR-Oak", "look"]                          # FR-Ash's look is settled, the claim goes to the next map
        st = {(r["map"], r["kind"]): r for r in bq.A.table(os.path.join(S, "p3prep.tsv"), bq.P3_COLS, 5)}
        assert st[("FR-Ash", "look")]["state"] == "done" and "found" in st[("FR-Ash", "look")]["note"] and st[("FR-Elm", "look")]["state"] == "queued"
        cur = A.current_paks(S)
        t = p3stats.per_hour(S, now)
        assert t[("host-a", "look")] == [3, 3] and t[("host-a", "drop")] == [1, 1] and t[("host-a", "walk")] == [1, 1], t
        L = "\n".join(p3stats.section(S, now, {"FR-Elm"}, list(ms), cur))
        assert "look: 1 of 2 lack it: FR-Oak" in L and "drop: 1 of 2 lack it: FR-Oak" in L and "walk: 1 of 2 lack it: FR-Oak" in L, L     # FR-Elm has a build queue row: left out
        assert "| host-a | look | 3 | 3 |" in L
    finally:
        for k in ("CHECK_RESULTS", "CHECK_DROPQ", "CHECK_WALKQ"): os.environ.pop(k, None)


@case
def p3lane_stops_after_three_fast_failures():
    S = S_(); base = tempfile.mkdtemp(); d = tempfile.mkdtemp(); ms = ("FR-A1", "FR-A2", "FR-A3", "FR-A4")
    for i, m in enumerate(ms):
        A.append_line(os.path.join(S, "test.queue"), [m, os.path.join(d, m + ".pak"), "%064x" % i, "c0", "2026-12-25T10:00:0%dZ" % i])
    A.write_tsv(os.path.join(S, "phase3.list"), [[m, "%064x" % i, "pass", "t"] for i, m in enumerate(ms)])
    conf = os.path.join(base, "lanes.conf"); hc = os.path.join(base, "hosts.conf"); pc = os.path.join(base, "p3.conf")
    put(conf, "#h\nn3\thost-b\tlocal\t1\t%s\tlocal\t1\t/\t0\t-\t-\n" % base); put(hc, "host-b\t4\t0\t1\tdrop\t100\n"); put(pc, "drop\techo 'unbound variable' >&2; exit 1\n")
    env = dict(os.environ, AUTO_S=S, AUTO_LANES_CONF=conf, AUTO_HOSTS_CONF=hc, AUTO_P3_CONF=pc, BASE=base, BQ="local")
    subprocess.run(["bash", os.path.join(HERE, "p3lane.sh"), "host-b", "1", "run"], env=env, capture_output=True, text=True, timeout=60)
    rows = [r for r in bq.A.table(os.path.join(S, "p3prep.tsv"), bq.P3_COLS, 5) if r["kind"] == "drop"]
    assert sum(1 for r in rows if r["state"] == "failed") == 0 and all(r["tries"] == "0" for r in rows if r["state"] == "queued"), rows       # no try burnt, nothing failed
    assert sum(1 for r in rows if r["state"] == "queued") == 4, rows
    assert "P3-LANE-STOP" in open(os.path.join(S, "events.log")).read()
    assert "STOPPED" in open(os.path.join(S, "alerts", "p3lane-host-b-p1")).read()                                            # a stopped lane shows in STATUS.md
    assert Q(S, "p3-claim", "host-b-p9", "drop")[1].split("\t")[0] == "FR-A4" and Q(S, "p3-claim", "host-b-p9", "drop")[0] == 1, "the three that failed without a client start are in a cool-down: only the fourth map is claimed"
    os.environ["AUTO_P3_COOL_S"] = "0"
    assert os.path.exists(os.path.join(base, "work-mapport", "batch59", "auto-lanes", "p1.stop"))                                            # stays off until somebody looks
    # a swapped script ends a running lane: the signature of p3lane.sh / p3.conf / p3cmds*.sh is compared before every claim
    t = open(os.path.join(HERE, "p3lane.sh")).read(); assert 'SIG0=$(sig)' in t and '"$(sig)" = "$SIG0"' in t


@case
def p3_held_map_gets_no_job_unless_named():
    S = S_(); d = tempfile.mkdtemp(); os.environ["AUTO_PUBLISHED_DIR"] = tempfile.mkdtemp()
    for i, m in enumerate(("FR-Held", "FR-Free")):
        A.append_line(os.path.join(S, "test.queue"), [m, os.path.join(d, m + ".pak"), "%064x" % i, "c0", "2026-12-25T10:00:0%dZ" % i])
    A.write_tsv(os.path.join(S, "phase3.list"), [[m, "%064x" % i, "pass", "t"] for i, m in enumerate(("FR-Held", "FR-Free"))])
    bq.save(S, [bq.new_row(1, "full", "FR-Held", "n3", 10, "held", "", "held for a fault")])
    assert Q(S, "p3-claim", "host-b-p1", "look")[1].split("\t")[:2] == ["FR-Free", "look"]
    rows = bq.A.table(os.path.join(S, "p3prep.tsv"), bq.P3_COLS, 5); assert not [r for r in rows if r["map"] == "FR-Held"], rows
    A.write_tsv(os.path.join(S, "p3first.list"), [["FR-Held"]])                                                          # a reviewer asks for it by name
    assert Q(S, "p3-claim", "host-b-p2", "look")[1].split("\t")[:2] == ["FR-Held", "look"]


@case
def p3lane_missing_tool_never_burns_a_job():
    S = S_(); base = tempfile.mkdtemp(); d = tempfile.mkdtemp(); ms = ("FR-B1", "FR-B2", "FR-B3")
    for i, m in enumerate(ms):
        A.append_line(os.path.join(S, "test.queue"), [m, os.path.join(d, m + ".pak"), "%064x" % i, "c0", "2026-12-25T10:00:0%dZ" % i])
    A.write_tsv(os.path.join(S, "phase3.list"), [[m, "%064x" % i, "pass", "t"] for i, m in enumerate(ms)])
    conf = os.path.join(base, "lanes.conf"); hc = os.path.join(base, "hosts.conf"); pc = os.path.join(base, "p3.conf")
    put(conf, "#h\nn3\thost-b\tlocal\t1\t%s\tlocal\t1\t/\t0\t-\t-\n" % base); put(hc, "host-b\t4\t0\t1\tdrop\t100\n"); put(pc, "drop\techo 'no p3run.sh in /x'; sleep 31; exit 2\n")
    env = dict(os.environ, AUTO_S=S, AUTO_LANES_CONF=conf, AUTO_HOSTS_CONF=hc, AUTO_P3_CONF=pc, BASE=base, BQ="local")
    subprocess.run(["bash", os.path.join(HERE, "p3lane.sh"), "host-b", "1", "run"], env=env, capture_output=True, text=True, timeout=120)      # slow (31 s) so it is the rc, not the speed
    rows = [r for r in bq.A.table(os.path.join(S, "p3prep.tsv"), bq.P3_COLS, 5) if r["kind"] == "drop"]
    assert [r["state"] for r in rows].count("queued") == 3 and all(r["tries"] == "0" for r in rows), rows           # two ran, both went back without a try
    assert "no p3run.sh" in open(os.path.join(S, "alerts", "p3lane-host-b-p1")).read()                              # STATUS.md shows alerts
    t = open(os.path.join(HERE, "p3lane.sh")).read(); assert "P3_SELFTEST=1" in t and "self-test failed" in t


@case
def p3_hold_with_open_cause_is_not_claimed():
    """FR-BrokenStreet (hold: attackers die at spawn, open cause) is not claimed by the phase 3 lane; FR-Emberstorm (hold says it waits for a repaired pak's checks) is; a map ordered by a reviewer (p3-first) is claimed whatever its hold says; the skip is written once"""
    S = S_(); d = tempfile.mkdtemp(); os.environ["AUTO_PUBLISHED_DIR"] = tempfile.mkdtemp()
    ms = ("FR-BrokenStreet", "FR-Emberstorm", "FR-Hand")
    for i, m in enumerate(ms):
        A.append_line(os.path.join(S, "test.queue"), [m, os.path.join(d, m + ".pak"), "%064x" % i, "c0", "2026-12-25T10:00:0%dZ" % i])
    A.write_tsv(os.path.join(S, "phase3.list"), [[m, "%064x" % i, "pass", "t"] for i, m in enumerate(ms)])
    C = os.path.join(os.path.dirname(S), "claims"); texts = {"FR-BrokenStreet": "attackers die at spawn: the author kill volume covers the red spawn room; remove only after a client probe at the red starts and a bot match",
                                                          "FR-Emberstorm": "PULL: Remove after a repaired pak with the author kill height has a bot verdict, clean look, volume check and drop", "FR-Hand": "open cause: water volume grown"}
    for m, t in texts.items():
        os.makedirs(os.path.join(C, m), exist_ok=True); open(os.path.join(C, m, "hold"), "w").write(t)
    pk = os.path.join(d, "FR-Emberstorm.pak"); open(pk, "wb").write(b"x"); os.utime(pk, (time.time() + 100, time.time() + 100))      # its pak is newer than the hold
    try:
        got = []
        for _ in range(4):
            rc, o = Q(S, "p3-claim", "host-b-p1", "look")
            if rc: break
            got.append(o.split("\t")[0])
        assert got == ["FR-Emberstorm"], got                                                       # BrokenStreet and Hand: open cause, not claimed
        assert open(os.path.join(S, "events.log")).read().count("P3-HOLD-SKIP FR-BrokenStreet") == 1, "the skip is written once"
        # the same hold text: the old pak (the checksum it names) is skipped, a pak with another checksum is claimed
        for m, sh in (("FR-OldPak", "a" * 64), ("FR-NewPak", "b" * 64)):
            os.makedirs(os.path.join(C, m), exist_ok=True); open(os.path.join(C, m, "hold"), "w").write("PULL: Remove after a repaired pak (%s) has a bot verdict" % ("a" * 12))
            A.append_line(os.path.join(S, "test.queue"), [m, os.path.join(d, m + ".pak"), sh, "c0", "2026-12-25T10:00:09Z"])
        A.write_tsv(os.path.join(S, "phase3.list"), [[m, "%064x" % i, "pass", "t"] for i, m in enumerate(ms)] + [["FR-OldPak", "a" * 64, "pass", "t"], ["FR-NewPak", "b" * 64, "pass", "t"]])
        got = []
        for _ in range(4):
            rc, o = Q(S, "p3-claim", "host-b-p1", "look")
            if rc: break
            got.append(o.split("\t")[0])
        assert got == ["FR-NewPak"], got
        Q(S, "p3-first", "FR-Hand")                                                                # ordered by a reviewer
        assert Q(S, "p3-claim", "host-b-p1", "look")[1].split("\t")[0] == "FR-Hand"
    finally:
        shutil.rmtree(C, ignore_errors=True)


@case
def p3_add_forces_rows_for_a_released_map():
    """a released map gets no phase 3 rows from p3_fill; p3-add makes them for its current pak (note 'forced: ...'), p3_fill keeps them, a second call adds nothing, a new pak drops them"""
    S = S_(); d = tempfile.mkdtemp(); pub = tempfile.mkdtemp(); os.environ["AUTO_PUBLISHED_DIR"] = pub
    A.append_line(os.path.join(S, "test.queue"), ["FR-Rel", os.path.join(d, "FR-Rel.pak"), "%064x" % 5, "c0", "2026-12-25T10:00:00Z"])
    A.write_tsv(os.path.join(S, "phase3.list"), [["FR-Rel", "%064x" % 5, "pass", "t"]])
    Q(S, "add", "3", "full", "FR-Rel", "host-a", "14", "t")                                    # in build.queue: p3_fill makes no rows for it (the same for a released map)
    assert Q(S, "p3-claim", "host-b-p1", "walk")[0] == 1
    assert Q(S, "p3-add", "walk", "FR-Rel", "--note", "no floor table before")[1].startswith("1 rows")
    assert Q(S, "p3-add", "walk", "FR-Rel")[1].startswith("0 rows")
    rows = bq.p3_fill(S, bq.p3_load(S)); w = [r for r in rows if r["map"] == "FR-Rel" and r["kind"] == "walk"]
    assert len(w) == 1 and w[0]["note"].startswith("forced: no floor table"), rows
    assert Q(S, "p3-claim", "host-b-p1", "walk")[1].split("\t")[:2] == ["FR-Rel", "walk"]


@case
def p3_first_list_map_gets_rows_though_the_build_queue_holds_it():
    """FR-HighRoad-UC 2026-12-26: on p3first.list, a build row (gate FAIL) and not on phase3.list: no phase 3 row for its current pak.  Now every map of p3first.list with a current pak gets rows; one without a pak is logged"""
    S = S_(); d = tempfile.mkdtemp(); os.environ["AUTO_PUBLISHED_DIR"] = tempfile.mkdtemp()
    A.append_line(os.path.join(S, "test.queue"), ["FR-Hr", os.path.join(d, "FR-Hr.pak"), "%064x" % 9, "c0", "2026-12-25T10:00:00Z"])
    A.write_tsv(os.path.join(S, "phase3.list"), [])
    Q(S, "add", "3", "full", "FR-Hr", "host-a", "14", "t")
    assert Q(S, "p3-claim", "host-b-p1", "drop")[0] == 1, "without the list: no row"
    Q(S, "p3-first", "--force", "FR-Hr", "FR-NoPak")
    assert Q(S, "p3-claim", "host-b-p1", "drop")[1].split("\t")[:2] == ["FR-Hr", "drop"]
    assert "P3-FIRST-NOROW FR-NoPak" in open(os.path.join(S, "events.log")).read()


def p3_first_list_order_beats_the_look_preference():
    """FR-HighRoad-UC and FR-Honeycomb 2026-12-26: on p3first.list with their looks done, they were passed over for hours by every map whose look was still queued (looks before drops).  Now the maps of p3first.list come first in their order, all kinds; and an ended 'look requested' (rc 78) is logged as handed to the picture loop, not as a failure"""
    S = S_(); d = tempfile.mkdtemp(); os.environ["AUTO_PUBLISHED_DIR"] = tempfile.mkdtemp()
    ms = ("FR-Other", "FR-Listed")
    for i, m in enumerate(ms):
        A.append_line(os.path.join(S, "test.queue"), [m, os.path.join(d, m + ".pak"), "%064x" % i, "c0", "2026-12-25T10:00:0%dZ" % i])
    A.write_tsv(os.path.join(S, "phase3.list"), [[m, "%064x" % i, "pass", "t"] for i, m in enumerate(ms)])
    Q(S, "p3-first", "FR-Listed")
    rs = bq.p3_fill(S, bq.p3_load(S))
    for r in rs:
        if r["map"] == "FR-Listed" and r["kind"] == "look": r["state"] = "done"
    bq.p3_save(S, rs)
    rc, o = Q(S, "p3-claim", "host-b-p1", "look,drop,walk"); assert o.split("\t")[:2] == ["FR-Listed", "drop"], o          # not FR-Other's look
    rc, o = Q(S, "p3-claim", "host-b-p2", "look,drop,walk"); assert o.split("\t")[:2] == ["FR-Listed", "walk"], o
    rc, o = Q(S, "p3-claim", "host-b-p3", "look,drop,walk"); assert o.split("\t")[:2] == ["FR-Other", "look"], o
    assert Q(S, "p3-done", "host-b-p3", "FR-Other", "look", "78", "look: requested (checkq/FR-Other touched)")[0] == 0
    ev = open(os.path.join(S, "events.log")).read(); assert "P3-HANDED-TO-LOOP FR-Other look" in ev and "P3-FAIL FR-Other" not in ev, ev


@case
def p3_first_refuses_dash_names_and_maps_without_a_pak():
    """2026-12-26: 'p3-first --help' wrote '--help' as the whole list.  Help only prints help; a name with '-' in front, or a map without a current pak, is refused and the list stays as it was"""
    S = S_(); d = tempfile.mkdtemp()
    A.append_line(os.path.join(S, "test.queue"), ["FR-P", os.path.join(d, "P.pak"), "%064x" % 1, "c0", "2026-12-25T10:00:01Z"])
    assert Q(S, "p3-first", "FR-P")[0] == 0
    for bad in (["--help"], ["-h"], ["--bogus", "FR-P"], ["FR-NoPak"], ["--add", "FR-NoPak"], ["--add", "--help"]):
        rc, o = Q(S, "p3-first", *bad)
        if bad[0] in ("--help", "-h"): assert rc == 0 and "usage" in o, (bad, o)
        else: assert rc == 2 and "refused" in o, (bad, rc, o)
        assert open(os.path.join(S, "p3first.list")).read().split() == ["FR-P"], bad
    assert Q(S, "p3-first", "--add", "--force", "FR-NoPak")[0] == 0
    assert open(os.path.join(S, "p3first.list")).read().split() == ["FR-P", "FR-NoPak"]
    rc, o = Q(S, "p3-add", "--help"); assert rc == 0 and "usage" in o, o
    rc, o = Q(S, "p3-add", "look", "--oops"); assert rc == 2, (rc, o)


@case
def p3_first_add_and_requeue_any():
    S = S_(); d = tempfile.mkdtemp(); os.environ["AUTO_PUBLISHED_DIR"] = tempfile.mkdtemp()
    for i, m in enumerate(("FR-P", "FR-Q")):
        A.append_line(os.path.join(S, "test.queue"), [m, os.path.join(d, m + ".pak"), "%064x" % i, "c0", "2026-12-25T10:00:0%dZ" % i])
    A.write_tsv(os.path.join(S, "phase3.list"), [[m, "%064x" % i, "pass", "t"] for i, m in enumerate(("FR-P", "FR-Q"))])
    assert Q(S, "p3-first", "FR-Q")[1].strip() == "FR-Q" and Q(S, "p3-first", "--add", "FR-P", "FR-Q")[1].strip() == "FR-Q FR-P"       # appended, no duplicate
    assert Q(S, "p3-claim", "host-b-p1", "look")[1].split("\t")[:2] == ["FR-Q", "look"]
    assert Q(S, "p3-done", "host-b-p1", "FR-Q", "look", "0", "ok")[0] == 0
    assert Q(S, "p3-requeue", "--maps", "FR-Q", "--state", "done", "--any")[1].startswith("1 rows")                                    # a fresh look on request
    assert Q(S, "p3-claim", "host-b-p1", "look")[1].split("\t")[:2] == ["FR-Q", "look"]


@case
def testq_compare_queues_every_pak_without_a_verdict():
    S = S_(); d = tempfile.mkdtemp(); rd = tempfile.mkdtemp(); os.environ["AUTO_READY_DIR"] = rd
    paks = {}
    for m, body in (("FR-A", b"aaa"), ("FR-B", b"bbb"), ("FR-C", b"ccc")):
        p = os.path.join(d, m + ".pak"); open(p, "wb").write(body); paks[m] = (p, bq.sha256(p))
        json.dump({"map": m, "paks": {"linux": {"path": p}}}, open(os.path.join(rd, m + ".json"), "w"))
    A.append_line(os.path.join(S, "test.queue"), ["FR-A", paks["FR-A"][0], paks["FR-A"][1], "c0", "2026-12-25T10:00:00Z"])      # already queued
    os.makedirs(os.path.join(S, "pull"), exist_ok=True)
    A.append_line(os.path.join(S, "pull", "phase3.tsv"), ["FR-B", paks["FR-B"][1], "pass", "x", "t"])                                  # already has a verdict
    rc, o = Q(S, "testq-compare"); assert rc == 0 and "UNHASHED FR-C" in o and "WOULD-ADD" not in o, o       # never hashes under the lock
    assert Q(S, "testq-hash")[1].startswith("3 pak(s) hashed")
    rc, o = Q(S, "testq-compare"); assert rc == 0 and "WOULD-ADD FR-C" in o and "FR-A" not in o and "FR-B" not in o and "1 pak(s) would be added" in o, o
    assert "FR-C" not in open(os.path.join(S, "test.queue")).read()                                                                      # dry run writes nothing
    bq.save(S, bq.load(S) + [bq.new_row("2.5", "repair", "FR-C", "host-a", "10", "gate: x", "REPAIR_ONLY=nav")])                          # a repair waits for FR-C: no line yet
    rc, o = Q(S, "testq-compare", "--apply"); assert rc == 0 and "SKIP FR-C" in o and "ADD FR-C" not in o and "FR-C" not in open(os.path.join(S, "test.queue")).read(), o
    bq.save(S, [r for r in bq.load(S) if r["map"] != "FR-C"])
    rc, o = Q(S, "testq-compare", "--apply"); assert rc == 0 and "ADD FR-C" in o, o
    assert A.current_paks(S)["FR-C"]["sha256"] == paks["FR-C"][1]
    rc, o = Q(S, "testq-compare", "--apply"); assert "0 pak(s) added" in o, o                                                           # twice: nothing new
    open(paks["FR-C"][0], "wb").write(b"ccc2")                                                                                          # the pak changed on disk (any builder): a new line
    assert "UNHASHED FR-C" in Q(S, "testq-compare")[1]; Q(S, "testq-hash")
    rc, o = Q(S, "testq-compare", "--apply"); assert "ADD FR-C" in o and A.current_paks(S)["FR-C"]["sha256"] == bq.sha256(paks["FR-C"][0]), o
    os.environ.pop("AUTO_READY_DIR", None)


@case
def p3_rc77_no_point_list_blocks_the_row_without_retry():
    S = S_(); d = tempfile.mkdtemp(); os.environ["AUTO_PUBLISHED_DIR"] = tempfile.mkdtemp()
    A.append_line(os.path.join(S, "test.queue"), ["FR-P", os.path.join(d, "FR-P.pak"), "%064x" % 1, "c0", "2026-12-25T10:00:00Z"])
    A.write_tsv(os.path.join(S, "phase3.list"), [["FR-P", "%064x" % 1, "pass", "t"]])
    Q(S, "p3-first", "FR-P")
    assert Q(S, "p3-claim", "host-b-p1", "drop")[1].split("\t")[:2] == ["FR-P", "drop"]
    assert Q(S, "p3-done", "host-b-p1", "FR-P", "drop", "77", "no point list")[0] == 0
    st = lambda k: [r for r in bq.A.table(os.path.join(S, "p3prep.tsv"), bq.P3_COLS, 5) if r["map"] == "FR-P" and r["kind"] == k][0]
    assert st("drop")["state"] == "blocked" and "no point list" in st("drop")["note"], st("drop")
    assert Q(S, "p3-claim", "host-b-p1", "drop")[0] != 0 or "FR-P" not in Q(S, "p3-claim", "host-b-p1", "drop")[1]     # not claimed again
    assert "P3-BLOCKED-NO-POINT-LIST FR-P drop" in open(os.path.join(S, "events.log")).read()
    fd = tempfile.mkdtemp(); os.environ["AUTO_FLOORDIR"] = fd
    Q(S, "p3-claim", "host-b-p1", "drop"); assert st("drop")["state"] == "blocked"                                                     # no table: stays blocked
    open(os.path.join(fd, "FR-P_floorcheck.tsv"), "w").write("kind\tlabel\n")
    os.utime(os.path.join(fd, "FR-P_floorcheck.tsv"), (time.time() + 5, time.time() + 5))
    assert Q(S, "p3-claim", "host-b-p1", "drop")[1].split("\t")[:2] == ["FR-P", "drop"], "a table appeared: the row is queued by itself and claimed"
    assert st("drop")["state"] == "running"; Q(S, "p3-done", "host-b-p1", "FR-P", "drop", "0", "ok")
    os.environ.pop("AUTO_FLOORDIR", None)
    rr = bq.p3_load(S)
    for r in rr:
        if r["kind"] == "drop": r.update(state="blocked", note="blocked: no point list x", beat="1")
    bq.p3_save(S, rr)
    assert Q(S, "p3-requeue", "--state", "blocked", "--note-contains", "no point list", "--maps", "FR-P")[1].startswith("1 rows")
    assert st("drop")["state"] == "queued"


def _rec(S, m, status, sha):
    rd = os.path.normpath(os.path.join(S, "..", "..", "ready")); os.makedirs(rd, exist_ok=True)
    json.dump({"map": m, "status": status, "paks": {"linux": {"sha256": sha, "path": "/x/%s.pak" % m}}}, open(os.path.join(rd, m + ".json"), "w"))


@case
def released_not_public_pak_gets_no_build_and_sorts_behind():
    S = S_(); ho = tempfile.mkdtemp(); os.environ["AUTO_HANDOFF"] = ho
    for m in ("FR-Rel", "FR-Miss", "FR-First", "FR-Won"):
        Q(S, "add", "1", "full", m, "host-a", "10", "t")
    _rec(S, "FR-Rel", "ready", "a" * 64); _rec(S, "FR-First", "ready", "b" * 64); _rec(S, "FR-Won", "ready", "e" * 64)
    os.makedirs(os.path.join(S, "release"), exist_ok=True)
    A.write_text(os.path.join(S, "release", "linux.tsv"), "FR-Rel-LinuxNoEditor.pak\t%s\tt\nFR-Old-LinuxNoEditor.pak\t%s\tt\nFR-Won-LinuxNoEditor.pak\t%s\tt\n" % ("c" * 64, "d" * 64, "e" * 64))   # FR-Rel public with ANOTHER checksum, FR-Won public with its own
    A.write_text(os.path.join(S, "release", "win.tsv"), "FR-Rel-WindowsNoEditor.pak\t%s\tt\nFR-Won-WindowsNoEditor.pak\t%s\tt\n" % ("c" * 64, "e" * 64))
    rc, o = Q(S, "claim", "l1", "ha", "20"); assert rc == 0 and o.split("\t")[0] in ("FR-Miss", "FR-Won"), o                    # not the locked ones
    rc, o2 = Q(S, "claim", "l2", "ha", "20"); assert rc == 0 and {o.split("\t")[0], o2.split("\t")[0]} == {"FR-Miss", "FR-Won"}, (o, o2)
    rows_ = {r["map"]: r for r in bq.load(S)}
    assert rows_["FR-Rel"]["note"].startswith("waits: released pak aaaaaaaaaaaa not public yet"), rows_["FR-Rel"]["note"]      # lock 1: no build, a note
    assert rows_["FR-First"]["note"].startswith("waits: first release bbbbbbbbbbbb, no win64 hand-off DONE"), rows_["FR-First"]["note"]   # lock 2
    assert Q(S, "claim", "l3", "ha", "20")[0] == 1                                                                              # nothing else to take
    os.makedirs(os.path.join(ho, "FR-First", "win64")); open(os.path.join(ho, "FR-First", "win64", "DONE"), "w").write("x")
    assert Q(S, "claim", "l3", "ha", "20")[0] == 1                                                                              # lock 2 open, lock 1 still holds (not public)
    assert [r for r in bq.load(S) if r["map"] == "FR-First"][0]["note"].startswith("waits: released pak bbbbbbbbbbbb not public yet")
    os.utime(os.path.join(S, "release", "linux.tsv"), (time.time() - 4000, time.time() - 4000))                              # a list older than 30 minutes = not public
    rc, _ = Q(S, "claim", "l3", "ha", "20"); assert rc == 1
    os.environ.pop("AUTO_HANDOFF", None)


@case
def released_while_building_event_and_order():
    S = S_()
    for m in ("FR-A", "FR-B"):
        Q(S, "add", "1", "full", m, "host-a", "10", "t")
    assert Q(S, "claim", "l1", "ha", "20")[1].split("\t")[0] == "FR-A"
    _rec(S, "FR-A", "ready", "a" * 64)                                                                                          # released while it builds
    Q(S, "claim", "l2", "ha", "20"); Q(S, "claim", "l3", "ha", "20")
    ev = open(os.path.join(S, "events.log")).read()
    assert ev.count("RELEASED-WHILE-BUILDING FR-A") == 1, ev                                                                    # once, not at every claim
    r = [dict(x) for x in bq.load(S)]
    assert bq.order_key({"map": "FR-X", "prio": "1", "type": "full", "added": "a"}, "ha", {}, {"FR-X"}) > bq.order_key({"map": "FR-Y", "prio": "50", "type": "full", "added": "a"}, "ha", {}, set())   # a released map behind a missing one whatever the priority


@case
def stop_by_hand_blocks_the_row_without_a_try():
    S = S_()
    Q(S, "add", "1", "full", "FR-S", "host-a", "10", "t")
    assert Q(S, "claim", "l1", "ha", "20")[1].split("\t")[0] == "FR-S"
    os.makedirs(os.path.join(S, "stop-by-hand")); open(os.path.join(S, "stop-by-hand", "FR-S"), "w").write("stopped by hand: the author sent a new level\n")
    p = mkpak(os.path.dirname(S) + "/x" + os.path.basename(S), "FR-S", "zz")
    rc, o = Q(S, "done", "FR-S", "137", "--lane", "l1", "--log", "-", "--secs", "3000"); assert rc == 0 and "stopped by hand" in o, o
    r = [x for x in bq.load(S) if x["map"] == "FR-S"][0]
    assert r["state"] == "blocked" and r["note"].startswith("stopped by hand: the author sent a new level") and r["tries"] == "0", r
    assert "STOPPED-BY-HAND FR-S" in open(os.path.join(S, "events.log")).read() and "OOM FR-S" not in open(os.path.join(S, "events.log")).read()


@case
def p3_rm_removes_the_waiting_rows_of_the_current_pak():
    S = S_(); d = tempfile.mkdtemp(); os.environ["AUTO_PUBLISHED_DIR"] = tempfile.mkdtemp()
    for i, m in enumerate(("FR-P", "FR-Q")):
        A.append_line(os.path.join(S, "test.queue"), [m, os.path.join(d, m + ".pak"), "%064x" % i, "c0", "2026-12-25T10:00:0%dZ" % i])
    A.write_tsv(os.path.join(S, "phase3.list"), [[m, "%064x" % i, "pass", "t"] for i, m in enumerate(("FR-P", "FR-Q"))])
    Q(S, "p3-first", "FR-Q", "FR-P")
    st = lambda m, k: [r for r in bq.A.table(os.path.join(S, "p3prep.tsv"), bq.P3_COLS, 5) if r["map"] == m and r["kind"] == k][0]["state"]
    assert Q(S, "p3-claim", "host-b-p1", "look")[1].split("\t")[:2] == ["FR-Q", "look"]                      # FR-Q's look runs
    rc, o = Q(S, "p3-rm", "FR-Q", "--first"); assert rc == 0 and "2 rows removed" in o and "running, left alone: look" in o, o
    assert st("FR-Q", "drop") == "removed" and st("FR-Q", "walk") == "removed" and st("FR-Q", "look") == "running"
    Q(S, "p3-done", "host-b-p1", "FR-Q", "look", "0", "ok")
    seen = []
    for _ in range(8):                                                                                          # a later p3_fill (every claim) makes no new row for FR-Q, and nobody claims the removed ones
        rc, o = Q(S, "p3-claim", "host-b-p1", "look,drop,walk")
        if not o.strip(): break
        seen.append(o.split("\t")[0]); Q(S, "p3-done", "host-b-p1", o.split("\t")[0], o.split("\t")[1], "0", "ok")
    assert "FR-Q" not in seen and st("FR-Q", "drop") == "removed", seen
    assert "FR-Q" not in Q(S, "p3-first")[1], "taken off p3first.list"
    assert Q(S, "p3-rm", "FR-Nope")[0] == 1 and Q(S, "p3-rm")[0] == 2
    assert Q(S, "p3-requeue", "--maps", "FR-Q", "--state", "removed", "--any")[1].startswith("2 rows")        # and they come back on request
    assert st("FR-Q", "drop") == "queued"


@case
def p3_skipped_is_its_own_state_and_comes_back():
    import time as _t
    S = S_(); d = tempfile.mkdtemp(); pub = tempfile.mkdtemp(); os.environ["AUTO_PUBLISHED_DIR"] = pub
    try:
        for i, m in enumerate(("FR-Ash", "FR-Eight")):
            p = os.path.join(d, m + ".pak"); open(p, "wb").write(m.encode()); A.append_line(os.path.join(S, "test.queue"), [m, p, "%064x" % i, "c0", "2026-12-25T10:00:0%dZ" % i])
        A.write_tsv(os.path.join(S, "phase3.list"), [[m, "%064x" % i, "pass", "t"] for i, m in enumerate(("FR-Ash", "FR-Eight"))])
        rc, o = Q(S, "p3-claim", "host-b-p1", "look"); m1 = o.split("\t")[0]
        Q(S, "p3-done", "host-b-p1", m1, "look", "78", "skipped: looks requested")
        st = lambda m, k: [r for r in bq.A.table(os.path.join(S, "p3prep.tsv"), bq.P3_COLS, 5) if r["map"] == m and r["kind"] == k][0]
        assert st(m1, "look")["state"] == "skipped" and "looks requested" in st(m1, "look")["note"]
        assert Q(S, "p3-claim", "host-b-p1", "look")[1].split("\t")[0] != m1                              # not claimed again at once
        rows = bq.A.table(os.path.join(S, "p3prep.tsv"), bq.P3_COLS, 5)
        for r in rows:
            if r["map"] == m1 and r["kind"] == "look": r["beat"] = str(int(_t.time()) - 2000)
        bq.p3_save(S, rows)
        assert Q(S, "p3-claim", "host-b-p1", "look")[1].split("\t")[:2] == [m1, "look"]                      # the reason may be gone: tried again, with no try counted
        # the false FAIL rows of an older lane (exit 78 recorded as failed): one command puts them back
        rows = bq.A.table(os.path.join(S, "p3prep.tsv"), bq.P3_COLS, 5)
        for r in rows:
            if r["kind"] == "drop": r.update(state="failed", note="skipped: no dropq.list line", tries="2", runner="")
            if r["kind"] == "walk": r.update(state="failed", note="real error: client died", tries="2", runner="")
        bq.p3_save(S, rows)
        rc, o = Q(S, "p3-requeue", "--maps", "FR-Ash"); assert "1 rows" in o, o
        assert st("FR-Ash", "drop")["state"] == "queued" and st("FR-Eight", "drop")["state"] == "failed" and st("FR-Ash", "walk")["state"] == "failed"      # only the named map, only skipped notes
        assert "1 rows" in Q(S, "p3-requeue")[1] and st("FR-Eight", "drop")["state"] == "queued" and st("FR-Eight", "walk")["state"] == "failed"
    finally:
        os.environ.pop("AUTO_PUBLISHED_DIR", None)

@case
def not_on_keeps_a_map_off_one_host():
    """FR-TheObservatory: a terrain step needs 16 GB, one host only gives 12, and the retry could have gone there again"""
    import tempfile
    S = tempfile.mkdtemp()
    assert Q(S, "add", "1", "full", "FR-X", "host-a", "10", "t")[0] == 0 and Q(S, "not-on", "FR-X", "host-c", "needs 16 GB")[0] == 0
    mem = ["60", "--ram", "60", "--step", "7", "--bake", "12"]
    assert Q(S, "claim", "l1", "host-c", *mem)[0] == 1
    rc, o = Q(S, "claim", "l2", "host-a", *mem); assert rc == 0 and o.startswith("FR-X"), o
    assert Q(S, "not-on", "FR-X", "host-c", "x")[0] == 1      # running: left alone

@case
def matfree_claim_takes_only_maps_without_new_materials():
    """a lent host with a read-only content tree (claim --mat-free): a map that needs materials written, or one nobody has checked, stays for the other hosts; an unchecked one is computed first when nothing else is left"""
    import tempfile
    S = tempfile.mkdtemp(); base = tempfile.mkdtemp(); os.environ["MATFIX_BASE"] = base; os.environ["MATFIX_CONTENT"] = os.path.join(base, "Content"); os.makedirs(os.environ["MATFIX_CONTENT"])
    try:
        for m in ("FR-Need", "FR-Free", "FR-Unknown", "FR-Computed"): assert Q(S, "add", "1", "full", m, "host-a", "10", "t")[0] == 0
        put(os.path.join(S, "matfix.tsv"), "FR-Need\t4\t2026-12-26\nFR-Free\t0\t2026-12-26\n")
        os.makedirs(os.path.join(base, "mapsrc-out", "FR-Computed", "mapsrc", "materials"))             # a source with no material at all: nothing to write
        import gzip, tarfile, io                                                                          # ... and no BSP surface on a missing material (an empty level model)
        d = os.path.join(base, "mapsrc-out", "FR-Computed"); put(os.path.join(d, "mapsrc", "bundle.json"), json.dumps({"file": "b.tar.gz"})); raw = gzip.compress(b'{"objects": []}')
        with tarfile.open(os.path.join(d, "b.tar.gz"), "w:gz") as t:
            ti = tarfile.TarInfo("level/bsp.json.gz"); ti.size = len(raw); t.addfile(ti, io.BytesIO(raw))
        put(os.path.join(base, "tree.txt"), ""); os.environ["MATFIX_TREELIST"] = os.path.join(base, "tree.txt")
        mem = ["60", "--ram", "60", "--step", "7", "--bake", "12", "--mat-free"]
        rc, o = Q(S, "claim", "l1", "host-c", *mem); assert rc == 0 and o.startswith("FR-Free"), o      # the known map without new materials
        rc, o = Q(S, "claim", "l2", "host-c", *mem); assert rc == 0 and o.startswith("FR-Computed"), o  # nothing known is left: the unchecked one is computed first (0)
        assert Q(S, "claim", "l3", "host-c", *mem)[0] == 1                                              # FR-Need needs 4 materials, FR-Unknown cannot be computed here: not for this host
        assert Q(S, "claim", "l4", "host-a", "60", "--ram", "60", "--step", "7", "--bake", "12")[0] == 0   # another host takes them
        import matfix_table; assert matfix_table.known(S)["FR-Computed"] == 0
    finally:
        os.environ.pop("MATFIX_BASE", None); os.environ.pop("MATFIX_CONTENT", None); os.environ.pop("MATFIX_TREELIST", None)

@case
def matfree_count_includes_bsp_surfaces_on_materials_the_tree_lacks():
    """2026-12-26 CTF-Beatitude-UT99_metal-4 on the lent laptop: no stand-in material to repair, but 100 percent of its BSP surfaces named materials the tree does not have (BSP-MATERIAL-CHECK 11719 of
    11719).  The count of a map is the stand-ins to repair PLUS 1 when more than 2 percent of its surfaces name a material that neither the tree nor the base pak has; such a map is not for the laptop (--mat-free)"""
    import tempfile, gzip, tarfile, io
    S = tempfile.mkdtemp(); base = tempfile.mkdtemp(); cr = os.path.join(base, "Content"); os.makedirs(cr)
    os.environ["MATFIX_BASE"] = base; os.environ["MATFIX_CONTENT"] = cr; tl = os.path.join(base, "tree.txt"); os.environ["MATFIX_TREELIST"] = tl
    put(tl, "/Game/Stock/M_Stone\n"); os.makedirs(os.path.join(base, "work-mapport")); put(os.path.join(base, "work-mapport", "basepak-mac.list"), "UnrealTournament/Content/Stock/M_Base.uasset\n")
    try:
        def mk(m, mats):
            d = os.path.join(base, "mapsrc-out", m); os.makedirs(os.path.join(d, "mapsrc", "materials"))
            put(os.path.join(d, "mapsrc", "bundle.json"), json.dumps({"file": m + ".tar.gz"}))
            surfs = [{"Material": {"$asset": a + "." + a.rsplit("/", 1)[1]}} for a in mats]
            nodes = [{"NumVertices": 4, "iSurf": k % len(surfs)} for k in range(100)]
            raw = gzip.compress(json.dumps({"objects": [{"class": "/Script/Engine.Model", "data": {"Surfs": surfs, "Nodes": nodes}}]}).encode())
            with tarfile.open(os.path.join(d, m + ".tar.gz"), "w:gz") as t:
                ti = tarfile.TarInfo("level/bsp.json.gz"); ti.size = len(raw); t.addfile(ti, io.BytesIO(raw))
        mk("CTF-Beat", ["/Game/Maps/WIP/CTF-Beat/Ancient_Mat", "/Game/Maps/WIP/CTF-Beat/Wall_Mat"])           # both surfaces on author materials nobody has
        mk("CTF-Fine", ["/Game/Stock/M_Stone", "/Game/Stock/M_Base"])                                          # one in the tree, one in the base pak
        import matfix_table
        assert abs(matfix_table.bsp_share(S, "CTF-Beat") - 100.0) < 0.01 and matfix_table.bsp_share(S, "CTF-Fine") == 0.0
        assert matfix_table.count(S, "CTF-Beat") == 1 and matfix_table.count(S, "CTF-Fine") == 0
        for m in ("CTF-Beat", "CTF-Fine"): assert Q(S, "add", "1", "first", m, "host-a", "10", "t")[0] == 0
        mem = ["60", "--ram", "60", "--step", "7", "--bake", "12", "--mat-free"]
        rc, o = Q(S, "claim", "l1", "host-c", *mem); assert rc == 0 and o.startswith("CTF-Fine"), o
        assert Q(S, "claim", "l2", "host-c", *mem)[0] == 1                                                    # CTF-Beat stays for the hosts that can write materials
        os.environ.pop("MATFIX_TREELIST"); assert matfix_table.count(S, "CTF-Fine") is None                     # no tree list: cannot be told, not for this host
    finally:
        for k in ("MATFIX_BASE", "MATFIX_CONTENT", "MATFIX_TREELIST"): os.environ.pop(k, None)

@case
def catalog_columns_add_up_to_the_catalog():
    """STATUS.md "Catalog": every map of the catalog (index + Blitz list + left out) is in exactly one column; LEFTOUT.md lists the left out and the blocked"""
    import catalog
    S = S_()
    put(os.path.join(S, "catalog.tsv"), "map\tstatus\tgametype\nDM-A\tready\tDeathmatch\nDM-B\tready\tDeathmatch\nDM-C\tready\tDuel\nCTF-D\tready\tCTF\nAS-E\tready\tAssault\nDM-F\tready\tDeathmatch\nCTF-G\tready\tCTF\n")
    put(os.path.join(S, "universe.txt"), "FR-Fort\nFR-Heist+\nFR-Lost\n")
    put(os.path.join(S, "leftout.tsv"), "map\ttype\treason\nDM-Gone\tDeathmatch\tno download\naaa\t\tno prefix, no download\n")
    put(os.path.join(S, "catalog_blocked.tsv"), "AS-E\tgame mode content missing (/Game/Assault/UTASGameMode)\n")
    assert Q(S, "add", "5", "full", "DM-A", "host-a", "5", "t")[0] == 0 and Q(S, "add", "5", "full", "DM-B__utcc12", "host-a", "5", "t")[0] == 0     # DM-B under its alias
    put(os.path.join(S, "phase3.list"), "CTF-D\tx\tPASS\tz\n"); put(os.path.join(S, "test.queue"), "")
    mkpak(S, "FR-Fort"); put(os.path.join(S, "test.queue"), "FR-Fort\tt\t%s\tx\t%s\n" % ("a" * 64, A.utc()))
    maps = {"DM-A": ("queued", "x"), "DM-B__utcc12": ("building", "x"), "CTF-D": ("phase3", "x"), "FR-Fort": ("testing", "pak"), "DM-F": ("blocked", "blocked: note")}
    cat, left, blk = catalog.load(S)
    assert cat["DM-Gone"] == "Deathmatch" and cat["aaa"] == "Misc" and cat["FR-Heist+"] == "FlagRun" and len(cat) == 12, (len(cat), cat)
    t, where = catalog.table(cat, maps, {"FR-Heist+"}, set(), left, blk)
    assert where["DM-A"] == "queued" and where["DM-B"] == "building" and where["CTF-D"] == "tested" and where["FR-Fort"] == "built", where
    assert where["FR-Heist+"] == "public" and where["DM-F"] == "blocked" and where["AS-E"] == "blocked" and where["DM-Gone"] == "left out" and where["aaa"] == "left out", where
    assert where["CTF-G"] == "no list" and where["FR-Lost"] == "no list", where
    assert sum(sum(r.values()) for r in t.values()) == len(cat)                                           # the columns add up
    for g, r in t.items(): assert sum(r.values()) == sum(1 for m in cat if cat[m] == g), g
    L = "\n".join(catalog.lines(cat, t)); assert "| **total** | 12 | " in L and "| FlagRun | 3 |" in L, L
    status.AUTO_NO_FETCH = True; os.environ["AUTO_NAV"] = "0"
    L2 = catalog.write(S, maps, {"FR-Heist+"}); assert L2 and "LEFTOUT.md" in "\n".join(L2)
    md = open(os.path.join(S, "LEFTOUT.md")).read()
    assert "| DM-Gone | Deathmatch | no download |" in md and "| AS-E | Assault | game mode content missing (/Game/Assault/UTASGameMode) |" in md and "| DM-F | Deathmatch | blocked: note |" in md, md
    assert "| Assault | /Game/Assault/UTASGameMode | 1 |" in md, md

@case
def repair_is_claimed_only_by_its_home_host_unless_a_push_lane_and_the_row_allows():
    """2026-12-26: a repair with home X is claimed only by lanes of host X.  A push lane (claim --push, --types repair) takes another home's repair only when the row's env carries REPAIR_ALLOW=push;
    full and first builds are not bound to a host; a repair row of the lane's own host is taken as before"""
    import tempfile
    S = tempfile.mkdtemp()
    assert Q(S, "add", "1", "repair", "FR-Home-A", "host-a", "10", "t", "--env", "REPAIR_ONLY=nav")[0] == 0
    assert Q(S, "add", "2", "repair", "FR-Allow", "host-a", "10", "t", "--env", "REPAIR_ONLY=nav;REPAIR_ALLOW=push")[0] == 0
    assert Q(S, "add", "3", "full", "FR-Any", "host-a", "10", "t")[0] == 0
    mem = ["60", "--ram", "60", "--step", "7", "--bake", "12"]
    rc, o = Q(S, "claim", "l1", "host-b", *mem); assert rc == 0 and o.startswith("FR-Any"), o                       # a full build of another home: as before
    assert Q(S, "claim", "l2", "host-b", *mem)[0] == 1                                                               # both repairs belong to host-a
    assert Q(S, "claim", "l3", "host-b", *mem, "--types", "repair")[0] == 1                                          # types alone no longer opens another home
    rc, o = Q(S, "claim", "l4", "host-b", *mem, "--types", "repair", "--push"); assert rc == 0 and o.startswith("FR-Allow"), o   # push lane + REPAIR_ALLOW=push
    assert Q(S, "claim", "l5", "host-b", *mem, "--types", "repair", "--push")[0] == 1                                # FR-Home-A has no REPAIR_ALLOW=push
    rc, o = Q(S, "claim", "l6", "host-a", *mem); assert rc == 0 and o.startswith("FR-Home-A"), o                     # its own host takes it

def main():
    bad = 0
    for f in CASES:
        try: f(); print("PASS %s" % f.__name__)
        except Exception: bad += 1; print("FAIL %s\n%s" % (f.__name__, traceback.format_exc()))
    print("%d of %d passed" % (len(CASES) - bad, len(CASES)))
    return 1 if bad else 0

if __name__ == "__main__":
    sys.exit(main())
