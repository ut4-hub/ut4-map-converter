"""test_mem_gate.py -- python3 tools/batch59/test_mem_gate.py   (the memory gate, mem_gate.py: no docker, no root; fake host totals and a fake container list)"""
import json, os, subprocess, sys, tempfile, time
HERE = os.path.dirname(os.path.abspath(__file__)); GATE = os.path.join(HERE, "..", "..", "mem_gate.py")
fail = []
def check(c, what):
    if not c: fail.append(what); print("FAIL " + what)

def env(d, total=40000, avail=40000, docker=None, **kw):
    e = dict(os.environ, MEMGATE_DIR=d, MEMGATE_FAKE_TOTAL_MB=str(total), MEMGATE_FAKE_AVAIL_MB=str(avail), MEMGATE_POLL_S="0.2", MEMGATE_MAX_WAIT_S="2")
    if docker is not None: e["MEMGATE_FAKE_DOCKER"] = docker
    e.update(kw); return e
def gate(e, *a):
    return subprocess.run([sys.executable, GATE] + list(a), capture_output=True, text=True, env=e)
sleepers = []
def holder():
    p = subprocess.Popen(["sleep", "120"]); sleepers.append(p); return p.pid

try:
    # limit = 40000 - 8192 = 31808 MB
    # 1. two simultaneous starts that cannot both fit: exactly one goes, the other waits and times out; the lock makes them see each other
    d = tempfile.mkdtemp(); e = env(d); h1, h2 = holder(), holder()
    p1 = subprocess.Popen([sys.executable, GATE, "reserve", "--mb", "20000", "--step", "bake", "--pid", str(h1), "--wait", "2"], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=e)
    p2 = subprocess.Popen([sys.executable, GATE, "reserve", "--mb", "20000", "--step", "bake", "--pid", str(h2), "--wait", "2"], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=e)
    r = sorted([p1.wait(), p2.wait()]); check(r == [0, 4], "two simultaneous starts of 20000 MB on 31808: exactly one goes, one waits out (got %s)" % r)
    ev = open(os.path.join(d, "events.log")).read(); check("WAIT" in ev and "TIMEOUT" in ev, "the wait and the timeout are events, with the holders named (%r)" % ev[:200])
    check("holders" not in ev and "bake=20000" in ev.replace(":", "=") or "-:bake=20000" in ev, "the wait line says who holds how much (%r)" % ev[:300])
    # 2. a starter that died leaves nothing behind
    d = tempfile.mkdtemp(); e = env(d); dead = subprocess.Popen(["true"]); dead.wait()
    rc = gate(e, "reserve", "--mb", "30000", "--step", "bake", "--pid", str(dead.pid)).returncode; check(rc == 0, "reserve for a pid that is gone works once (first)")
    r2 = gate(e, "reserve", "--mb", "30000", "--step", "bake", "--pid", str(holder()), "--wait", "1"); check(r2.returncode == 0, "a dead starter's reservation does not block the next start (rc %d)" % r2.returncode)
    # 3. a job with several steps does not block itself, a stranger counts
    d = tempfile.mkdtemp(); e = env(d); hj = holder()
    check(gate(e, "reserve", "--mb", "20000", "--step", "job", "--job", "J", "--kind", "job", "--pid", str(hj)).returncode == 0, "the job reserves 20000")
    s1 = gate(e, "reserve", "--mb", "12000", "--step", "prep", "--job", "J", "--pid", str(hj)); check(s1.returncode == 0, "step 1 (12000) takes over the job's reservation, not adds to it")
    s2 = gate(e, "reserve", "--mb", "18000", "--step", "bake", "--job", "J", "--pid", str(hj), "--wait", "1")
    check(s2.returncode == 0, "step 2 (18000) while step 1 still counts: 30000 <= 31808 (the job's 20000 is not added)")
    st = gate(e, "status").stdout; check("30000" in st or "ours hold 30000" in st, "status: the job counts max(job, steps) = 30000 (%r)" % st)
    gate(e, "release", s1.stdout.strip()); gate(e, "release", s2.stdout.strip())
    s3 = gate(e, "reserve", "--mb", "31000", "--step", "cook", "--job", "J", "--pid", str(hj), "--wait", "1"); check(s3.returncode == 0, "after both steps ended, a bigger step goes")
    gate(e, "release", s3.stdout.strip())
    other = gate(e, "reserve", "--mb", "15000", "--step", "view", "--pid", str(holder()), "--wait", "1"); check(other.returncode == 4, "another job's 15000 next to the job's 20000 does not fit (rc %d)" % other.returncode)
    # 4. refused without a cap
    r = gate(env(tempfile.mkdtemp()), "reserve", "--step", "x", "--pid", str(holder())); check(r.returncode == 3, "no cap: refused (rc %d)" % r.returncode)
    r = gate(env(tempfile.mkdtemp()), "reserve", "--mb", "0", "--step", "x", "--pid", str(holder())); check(r.returncode == 3, "cap 0: refused")
    # 5. can never fit
    r = gate(env(tempfile.mkdtemp()), "reserve", "--mb", "35000", "--step", "x", "--pid", str(holder())); check(r.returncode == 5, "bigger than RAM minus 8 GB: refused at once (rc %d)" % r.returncode)
    # 6. a running container of ours counts once (its entry or its cap, not both); an uncapped one counts heavy; others are never looked at
    d = tempfile.mkdtemp(); dk = os.path.join(d, "docker.txt"); open(dk, "w").write("ut4-mapport-w1 20000\nsomething-else 30000\nut4-view-x 0\n")
    e = env(d, docker=dk, MEMGATE_UNCAPPED_MB="5000")
    st = gate(e, "status").stdout; check("something-else" not in st and "ut4-mapport-w1" in st and "25000" in st, "status lists only our containers: 20000 + uncapped 5000 (%r)" % st)
    hh = holder(); r = gate(e, "reserve", "--mb", "20000", "--step", "bake", "--name", "ut4-mapport-w1", "--pid", str(hh), "--wait", "1")
    check(r.returncode == 4, "a start named like a visible container: the container counts once (20000) and the entry replaces its cap: 25000 + 20000 does not fit")
    # 7. foreign memory: MemAvailable must hold the new peak
    r = gate(env(tempfile.mkdtemp(), avail=5000), "reserve", "--mb", "9000", "--step", "x", "--pid", str(holder()), "--wait", "1"); check(r.returncode == 4, "MemAvailable 5000 < peak 9000: waits (rc %d)" % r.returncode)
    # 8. measured peaks: conservative with few values, never above the cap
    d = tempfile.mkdtemp(); e = env(d)
    check(gate(e, "peak", "--step", "nav", "--size", "big", "--cap", "18000").stdout.strip() == "18000", "no value: the cap")
    gate(e, "record", "--step", "nav", "--size", "big", "--peak", "10000"); check(gate(e, "peak", "--step", "nav", "--size", "big", "--cap", "18000").stdout.strip() == "15000", "one value: x1.5")
    for v in (10000, 11000): gate(e, "record", "--step", "nav", "--size", "big", "--peak", str(v))
    check(gate(e, "peak", "--step", "nav", "--size", "big", "--cap", "18000").stdout.strip() == "12650", "three values: x1.15 of the max")
    check(gate(e, "peak", "--step", "nav", "--size", "big", "--cap", "9000").stdout.strip() == "9000", "never above the cap")
    # 9. run: reserves for the command and drops it afterwards
    d = tempfile.mkdtemp(); e = env(d)
    check(gate(e, "run", "--mb", "30000", "--step", "x", "--", "true").returncode == 0 and gate(e, "run", "--mb", "30000", "--step", "x", "--", "true").returncode == 0, "run twice in a row: the reservation was dropped after the first")
    # 10. containers WITHOUT a reservation (old frozen jobs, clients, hand probes): counted with their cap, or the measured peak of their step name
    d = tempfile.mkdtemp(); dk = os.path.join(d, "docker.txt"); open(dk, "w").write("ut4-oldjob-w3 20000\n"); e = env(d, docker=dk)
    st = gate(e, "status").stdout; check("ut4-oldjob-w3 (no reservation) 20000" in st, "a running container without a reservation counts with its cap (%r)" % st)
    check(gate(e, "reserve", "--mb", "15000", "--step", "x", "--pid", str(holder()), "--wait", "1").returncode == 4, "so a 15000 start next to it (20000 of 31808) waits")
    for v in (8000, 8000, 8000): gate(e, "record", "--step", "ut4-oldjob", "--peak", str(v))
    st = gate(e, "status").stdout; check("ut4-oldjob-w3 (no reservation) 9200" in st, "with 3 measured peaks of its step name it counts 9200 (%r)" % st)
    check(gate(e, "reserve", "--mb", "15000", "--step", "x", "--pid", str(holder()), "--wait", "1").returncode == 0, "and the same 15000 start now goes")
    # 11. a named reservation is dropped when its container was seen and is gone, although the starter process lives on; or when it never showed up
    d = tempfile.mkdtemp(); dk = os.path.join(d, "docker.txt"); open(dk, "w").write(""); e = env(d, docker=dk, MEMGATE_PENDING_S="30"); hh = holder()
    r = gate(e, "reserve", "--mb", "25000", "--step", "client", "--name", "ut4view-a", "--pid", str(hh)); check(r.returncode == 0, "named reservation made")
    check(gate(e, "reserve", "--mb", "10000", "--step", "x", "--pid", str(holder()), "--wait", "1").returncode == 4, "while its container is pending it counts")
    open(dk, "w").write("ut4view-a 25000\n"); gate(e, "status")
    open(dk, "w").write(""); st = gate(e, "status").stdout; check("ut4view-a" not in st and "ours hold 0 " in st, "seen and gone again: dropped although its starter lives (%r)" % st)
    d = tempfile.mkdtemp(); dk = os.path.join(d, "docker.txt"); open(dk, "w").write(""); e = env(d, docker=dk, MEMGATE_PENDING_S="1")
    gate(e, "reserve", "--mb", "25000", "--step", "client", "--name", "ut4view-b", "--pid", str(holder())); time.sleep(1.5)
    check("ours hold 0 " in gate(e, "status").stdout, "never seen within MEMGATE_PENDING_S: dropped")
    # 12. a 30 GB host (a smaller host): one job holds 18 GB, a second job (16 GB) cannot start: it WAITS (rc 4 after its wait), it consumes nothing and leaves only WAIT events (no failure)
    d = tempfile.mkdtemp(); e = env(d, total=30720)
    check(gate(e, "reserve", "--mb", "18432", "--step", "job", "--kind", "job", "--job", "A", "--pid", str(holder())).returncode == 0, "first job holds 18 GB of 22528")
    r = gate(e, "reserve", "--mb", "16384", "--step", "job", "--kind", "job", "--job", "B", "--pid", str(holder()), "--wait", "1"); ev = open(os.path.join(d, "events.log")).read()
    check(r.returncode == 4 and "WAIT B" in ev.replace("-:", "B:") or ("WAIT" in ev and r.returncode == 4), "second job waits (rc %d) and says WAIT with the holders (%r)" % (r.returncode, ev[:200]))
    check(gate(e, "reserve", "--mb", "4096", "--step", "small", "--pid", str(holder())).returncode == 0, "a small start (4 GB) still fits in the 4 GB left")
    # 13. per STEP, not per job: on a 30 GB host job A's bake (18 GB) and job B's small step (4 GB) share the memory; nothing is held between the steps of a job
    d = tempfile.mkdtemp(); e = env(d, total=30720)
    ra = gate(e, "reserve", "--mb", "18432", "--step", "bake", "--job", "A", "--pid", str(holder()))
    check(ra.returncode == 0 and gate(e, "reserve", "--mb", "4096", "--step", "import", "--job", "B", "--pid", str(holder())).returncode == 0, "one bake (18 GB) plus one small step (4 GB) of another job fit together")
    check(gate(e, "reserve", "--mb", "18432", "--step", "bake", "--job", "B", "--pid", str(holder()), "--wait", "1").returncode == 4, "two bakes wait for each other")
    gate(e, "release", ra.stdout.strip())
    check(gate(e, "reserve", "--mb", "18432", "--step", "bake", "--job", "B", "--pid", str(holder()), "--wait", "1").returncode == 0, "after A's bake ended (between two steps of A) B's bake starts: nothing is held for A's job")
    # 14. whoever has waited longest gets the next free memory: a bake is not starved by small steps that would each fit
    d = tempfile.mkdtemp(); e = env(d, total=30720)
    big = gate(e, "reserve", "--mb", "18432", "--step", "bake", "--job", "A", "--pid", str(holder()))           # holds 18 of 22.5 GB
    w = subprocess.Popen([sys.executable, GATE, "reserve", "--mb", "18432", "--step", "bake", "--job", "B", "--pid", str(os.getpid()), "--wait", "20"], env=e, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    time.sleep(2.5)                                                                                              # the bake of B is now queued
    s1 = gate(e, "reserve", "--mb", "2048", "--step", "small", "--job", "C", "--pid", str(holder()), "--wait", "2")
    check(s1.returncode == 4, "a small step that fits by the numbers still stands back for the older waiter (rc %d)" % s1.returncode)
    ev = open(os.path.join(d, "events.log")).read(); check("behind B:bake" in ev, "its WAIT event names the waiter it stands behind (%r)" % ev[-300:])
    gate(e, "release", big.stdout.strip()); out, _ = w.communicate(timeout=30)
    check(w.returncode == 0, "the older bake starts as soon as the memory is free (rc %d)" % w.returncode)
    check(not os.listdir(os.path.join(d, "wait")), "no ticket is left behind")
    # 15. a waiter whose process died does not block the queue
    d = tempfile.mkdtemp(); e = env(d, total=30720)
    big = gate(e, "reserve", "--mb", "18432", "--step", "bake", "--pid", str(holder()))
    dead = subprocess.Popen(["sleep", "0"]); dead.wait(); os.makedirs(os.path.join(d, "wait"), exist_ok=True)
    json.dump({"pid": dead.pid, "mb": 18432, "label": "X:bake", "t": 1}, open(os.path.join(d, "wait", "1.%d.1" % dead.pid), "w"))
    check(gate(e, "reserve", "--mb", "2048", "--step", "small", "--pid", str(holder())).returncode == 0, "a ticket of a dead waiter is ignored")
    # 16. backfill: an old waiter that cannot fit (long-running holders) does not stop smaller starts for ever, but a new start may not keep it from starting once it would fit without the backfilled ones
    d = tempfile.mkdtemp(); e = env(d, total=30720, MEMGATE_BACKFILL_S="3")                                      # limit 22528
    L = gate(e, "reserve", "--mb", "8000", "--step", "long", "--pid", str(holder()))
    w = subprocess.Popen([sys.executable, GATE, "reserve", "--mb", "18432", "--step", "bake", "--job", "W", "--pid", str(os.getpid()), "--wait", "30"], env=e, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    time.sleep(0.5)
    s0 = gate(e, "reserve", "--mb", "1000", "--step", "small", "--pid", str(holder()), "--wait", "1")
    check(s0.returncode == 4, "before the old waiter has waited BACKFILL_S a small start stands back (rc %d)" % s0.returncode)
    time.sleep(1.5)
    b1 = gate(e, "reserve", "--mb", "5000", "--step", "small", "--pid", str(holder()), "--wait", "3")
    check(b1.returncode == 0, "after BACKFILL_S the small start that fits passes the old waiter that cannot fit (rc %d)" % b1.returncode)
    check(json.load(open(os.path.join(d, "res", b1.stdout.strip()))).get("bf") is True, "the passing start is marked as backfill")
    gate(e, "release", L.stdout.strip())                                                                        # now the old waiter would fit without the backfilled 5000
    s2 = gate(e, "reserve", "--mb", "1000", "--step", "small", "--pid", str(holder()), "--wait", "2")
    check(s2.returncode == 4, "no further start passes once the old waiter would fit without the backfilled ones (rc %d)" % s2.returncode)
    gate(e, "release", b1.stdout.strip()); out, _ = w.communicate(timeout=30)
    check(w.returncode == 0, "the old waiter starts when the backfilled start is gone (rc %d)" % w.returncode)
    # 17. a long-running service counts its measured use plus a margin, not its cap
    d = tempfile.mkdtemp(); dk = os.path.join(d, "docker.txt"); us = os.path.join(d, "usage.txt")
    open(dk, "w").write("ut4t-hubf 8192\nut4p-mongo 1024\nut4-mapport-w1 8192\n"); open(us, "w").write("ut4t-hubf 640\nut4p-mongo 300\nut4-mapport-w1 100\n")
    st = gate(env(d, docker=dk, MEMGATE_FAKE_USAGE=us), "status").stdout
    check("ours hold %d of" % (640 + 512 + 300 + 512 + 8192) in st and "ut4t-hubf (service, measured + margin) 1152" in st, "services count measured use + 512, a normal container keeps its cap (%r)" % st)
    st = gate(env(d, docker=dk), "status").stdout
    check("ours hold %d of" % (8192 + 1024 + 8192) in st, "without a measurement a service counts its cap (%r)" % st)
    # 18. a waiter older than ALERT_S: ALERT event, file, and a line in status
    d = tempfile.mkdtemp(); e = env(d, total=30720, MEMGATE_ALERT_S="1")
    big = gate(e, "reserve", "--mb", "18432", "--step", "bake", "--pid", str(holder()))
    w = subprocess.Popen([sys.executable, GATE, "reserve", "--mb", "18432", "--step", "bake", "--job", "W", "--pid", str(os.getpid()), "--wait", "6"], env=e, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    time.sleep(2.5)
    st = gate(e, "status").stdout; check("ALERT" in st and "oldest waiter W:bake" in st, "status shows the ALERT of a waiter older than ALERT_S (%r)" % st)
    check(os.path.exists(os.path.join(d, "ALERT")) and "ALERT" in open(os.path.join(d, "events.log")).read(), "ALERT file and event")
    gate(e, "release", big.stdout.strip()); w.communicate(timeout=30)
    gate(e, "status"); check(not os.path.exists(os.path.join(d, "ALERT")), "the ALERT file goes when nobody waits that long")
    # 19. --prio high: does not stand back for an older waiter, still needs the memory to fit
    d = tempfile.mkdtemp(); e = env(d, total=30720)
    big = gate(e, "reserve", "--mb", "18432", "--step", "bake", "--pid", str(holder()))
    w = subprocess.Popen([sys.executable, GATE, "reserve", "--mb", "18432", "--step", "bake", "--job", "W", "--pid", str(os.getpid()), "--wait", "4"], env=e, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    time.sleep(1.5)
    hi = gate(e, "reserve", "--mb", "2048", "--step", "bots", "--prio", "high", "--pid", str(holder()), "--wait", "2"); check(hi.returncode == 0, "prio high passes the older waiter (rc %d)" % hi.returncode)
    hi2 = gate(e, "reserve", "--mb", "9000", "--step", "bots", "--prio", "high", "--pid", str(holder()), "--wait", "1"); check(hi2.returncode == 4, "prio high still needs the memory to fit (rc %d)" % hi2.returncode)
    gate(e, "release", big.stdout.strip()); w.communicate(timeout=30)
finally:
    for p in sleepers: p.kill()
print("PASS" if not fail else "FAILED %d" % len(fail)); sys.exit(1 if fail else 0)
