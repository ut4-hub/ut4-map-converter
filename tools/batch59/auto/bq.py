#!/usr/bin/env python3
"""bq.py - the one build queue (S/build.queue), every access under one flock.  Run it on host-a; remote lanes call it by ssh.

  bq.py [--state S] add PRIO TYPE MAP HOME MINGB REASON [--env K=V;K=V] [--blocked REASON]
        a map is in the queue (queued, running or blocked) only once: a second add is refused (exit 3)
        PRIO: 1 no pak ever, 2 failed without pak, 3 full, 4 repair; a decimal (3.1) orders named maps inside a class
        TYPE: first | full | repair      HOME: host-a | host-b | host-d | host-c (repair runs only there)
  bq.py claim LANE HOST FREE_GB [--ram GB --step GB --bake GB --reserve GB]      prints "MAP<TAB>TYPE<TAB>ENV<TAB>PRIO<TAB>TRIES<TAB>HOME"; exit 0 job, 1 nothing this host can ever take
                                     (the lane ends), 4 jobs wait but none fits the free memory (the lane waits), 6 the lane has a job already
  bq.py done MAP RC --lane L [--pak P] [--commit C] [--log F] [--secs N] [--host H]
        rc 0 + a pak: the job leaves the queue; a new pak gets a line in S/test.queue.  rc != 0: ONE automatic retry for infrastructure causes
        (ssh, mount, killed container; rc 254 = the build host vanished: requeued every time, no retry used), otherwise the map goes to S/trouble.tsv.  Exit 5: LANE does not own the job (it was released): nothing changes.
  bq.py requeue-class CLASS [--type repair|full] [--prio N] [--dry]   trouble maps of the class back into the queue (2 automatic rebuilds per map and class, then mark LIMIT)
  bq.py release-stale [--hb-max S] [--log-max S]   running jobs whose lane stopped reporting, or whose log did not change for 2 h and no container runs, go back to queued
  bq.py heartbeat LANE HOST PID MAP|- LOG|- LOGMTIME CONTAINER(0|1)      lane liveness (S/lanes/<lane>.json)
  bq.py lane-end LANE REASON | block MAP REASON | unblock MAP | wants HOST | list [--json]
  bq.py rm MAP     take a queued/blocked map out (not a running one)
Exit 2 = bad arguments.  All tables are rewritten atomically; a half-written line is ignored."""
import calendar
import glob, json, os, re, sys, time, hashlib, subprocess

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import autolib as A
import pak_gate
import matfix_table

COLS = ["prio", "type", "map", "home", "mingb", "reason", "tries", "added", "state", "lane", "host", "since", "env", "infra", "note", "step_gb", "bake_gb"]
TYPES = ("first", "full", "repair")
HOSTS_NEVER_REPAIR_ELSEWHERE = True
INFRA_RC = {3, 4, 137, 143, 255}
QUICK_SECS = float(os.environ.get("AUTO_QUICK_SECS", "120"))
SICK_SECS = float(os.environ.get("AUTO_SICK_SECS", "60"))      # a job that fails within this many seconds of its claim, for a host reason, did not start
SICK_PAUSE = float(os.environ.get("AUTO_SICK_PAUSE", "300"))   # the lane claims nothing for this long after two such failures in a row
SICK_MAX = int(os.environ.get("AUTO_SICK_MAX", "3"))           # pauses, then the lane stops
PREFLIGHT_RC = 253    # the build host's own preflight refused before the build started: a state of the HOST, the row goes back untouched (tries as before the claim)
AWAY_RC = 254        # a push lane's job ends with it when its build host vanished: requeued WITHOUT using the infrastructure retry
INFRA_RX = re.compile(r"KILLED-LOWMEM|LIGHTING FAILED rc=(137|143)|bake stopped by the watchdog|Connection (refused|timed out|reset)|ssh: |Input/output error|Transport endpoint|Stale file handle|mount preflight failed|"
                      r"mapport_mounts|cannot copy|could not copy|No space left|Cannot connect to the Docker daemon|docker: Error|OOM", re.I)
OOM_FREE = 3
OOM_RX = re.compile(r"KILLED-LOWMEM|oom-kill|Out of memory: Killed|\bKilled\b\s*(?:\n|$)|exit(?:ed)? (?:with )?(?:code|status) 137|rc=137", re.I)
ENV_OK = re.compile(r"^(FINISH|MAPPORT|RECONVERT|REPAIR)_[A-Z0-9_]+=[A-Za-z0-9_./:+,=@%-]*$")
EVENTS = "events.log"


def load(S):
    rows = A.table(os.path.join(S, "build.queue"), COLS, 9)
    return rows


def save(S, rows):
    A.write_tsv(os.path.join(S, "build.queue"), [[r[c] for c in COLS] for r in rows], COLS)


def event(S, msg):
    A.append_line(os.path.join(S, EVENTS), [A.utc(), msg])


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def num(x, d=99.0):
    try:
        return float(x)
    except Exception:
        return d


def check_env(env):
    out = []
    for kv in [x for x in (env or "").split(";") if x]:
        if not ENV_OK.match(kv):
            return None, kv
        out.append(kv)
    return ";".join(out), None


def new_row(prio, typ, m, home, mingb, reason, env="", blocked=""):
    return {"prio": str(prio), "type": typ, "map": m, "home": home, "mingb": str(mingb), "reason": reason, "tries": "0", "added": A.utc(),
            "state": "blocked" if blocked else "queued", "lane": "", "host": "", "since": "", "env": env, "infra": "0", "note": blocked, "step_gb": "", "bake_gb": ""}


def trouble_rows(S):
    return A.table(os.path.join(S, "trouble.tsv"), TROUBLE_COLS, 3)


TROUBLE_COLS = ["map", "sha256", "class", "reason", "log", "utc", "mark", "replay"]


def trouble_add(S, m, sha, cls, reason, log, mark="", replay=""):
    rows = [r for r in trouble_rows(S) if not (r["map"] == m and r["class"] == cls)]
    rows.append({"map": m, "sha256": sha, "class": cls, "reason": reason, "log": log, "utc": A.utc(), "mark": mark, "replay": replay})
    A.write_tsv(os.path.join(S, "trouble.tsv"), [[r[c] for c in TROUBLE_COLS] for r in rows], TROUBLE_COLS)


def homes(S):
    return {r[0]: r[1] for r in A.read_tsv(os.path.join(S, "homes.tsv"), 2, False)}


def set_home(S, m, h):
    d = homes(S)
    d[m] = h
    A.write_tsv(os.path.join(S, "homes.tsv"), sorted(d.items()))


def opt(args, name, default=None, flag=False):
    if name in args:
        i = args.index(name)
        if flag:
            args.pop(i)
            return True
        v = args[i + 1]
        del args[i:i + 2]
        return v
    return False if flag else default


def run(S, argv, out=print):
    """returns the exit code"""
    if not argv:
        out(__doc__)
        return 2
    cmd, args = argv[0], list(argv[1:])
    if cmd == "testq-hash":                                      # hashes paks: never under the queue lock
        return c_testq_hash(S, args, out)
    with A.lock(S):
        return COMMANDS[cmd](S, args, out) if cmd in COMMANDS else (out("unknown command %s" % cmd) or 2)


def c_add(S, args, out):
    env = opt(args, "--env", "")
    blocked = opt(args, "--blocked", "")
    if len(args) != 6:
        out("usage: add PRIO TYPE MAP HOME MINGB REASON")
        return 2
    prio, typ, m, home, mingb, reason = args
    if not A.MAP_RX.match(m):
        out("REFUSED: bad map name %r" % m)
        return 2
    if typ not in TYPES or num(prio, None) is None or num(mingb, None) is None:
        out("REFUSED: bad prio/type/mingb")
        return 2
    env, bad = check_env(env)
    if env is None:
        out("REFUSED: setting %r is not allowed (FINISH_/MAPPORT_/RECONVERT_/REPAIR_ names, plain values)" % bad)
        return 2
    rows = load(S)
    if any(r["map"] == m for r in rows):
        out("REFUSED: %s is already in the queue (%s)" % (m, [r["state"] for r in rows if r["map"] == m][0]))
        return 3
    if typ == "repair" and home in ("any", "-", ""):                # a repair only runs on its home host: a row without one waited for ever at the head of the queue (six rows, 2026-12-26)
        home = homes(S).get(m, "")
        if not home:
            out("REFUSED: a repair needs its home host (the one that built the handed-off level); none is known for %s" % m)
            return 2
    if typ == "repair" and home in {r[0] for r in A.read_tsv(os.path.join(S, "no_repair_hosts"), 1, warn=False)}:      # hosts whose lane only pushes jobs away and has no editor assets: a repair ended there after 0 s with rc 64 (2026-12-26)
        out("REFUSED: %s's home %s cannot run repairs; queue a full build" % (m, home))
        return 2
    rows.append(new_row(prio, typ, m, home, mingb, reason, env, blocked))
    save(S, rows)
    out("added %s %s prio %s%s" % (m, typ, prio, " (blocked: %s)" % blocked if blocked else ""))
    return 0


def quick_lane(r):
    """the lane on which this job failed within two minutes, or "" """
    n = r["note"].split()
    return n[3] if r["note"].startswith("quick failure on ") and len(n) > 3 else ""


def host_lists(S):
    """map -> host from S/hostlist.tsv (map, host, type).  A list is a reservation, not a wall: see order_key"""
    return {r[0]: r[1] for r in A.read_tsv(os.path.join(S, "hostlist.tsv"), 2, False)}


RELEASE_FRESH_S = int(os.environ.get("AUTO_RELEASE_FRESH_S", "1800"))


def release_info(S, m):
    """None when the map's ready record is not released (status ready, no PULL hold); else (sha256 of the released linux pak, public_ok, first).
    public_ok: the release's own file list (S/release/linux.tsv, written by the unlocked unpublished.fetch step, never fetched here) names exactly that checksum for the map
    and the list is not older than RELEASE_FRESH_S (a missing or older list = not public, for these maps only).  first: no pak of the map is in that list."""
    import unpublished
    if unpublished.pulled(unpublished.rd(os.path.join(S, "..", "claims", m, "hold"))): return None
    p = os.path.join(os.environ.get("AUTO_READY_DIR", os.path.normpath(os.path.join(S, "..", "..", "ready"))), m + ".json")
    try:
        j = json.load(open(p))
        if j.get("status") != "ready": return None
        sha = (((j.get("paks") or {}).get("linux") or {}).get("sha256")) or ""
    except (OSError, ValueError):
        return None
    lf = os.path.join(S, "release", "linux.tsv")
    try:
        fresh = time.time() - os.path.getmtime(lf) <= RELEASE_FRESH_S
    except OSError:
        fresh = False
    pub = (unpublished.public(S) or {}) if fresh else {}
    return sha, bool(fresh and sha and pub.get(m) == sha), (m not in pub)


def lock_note(S, m):
    """'' or the reason this map gets no new build now: (1) its released pak is not public yet; (2) a FIRST release (the map is not in the release's windows list: no pak of it was
    public before) whose win64 hand-off level (handoff/<Map>/win64/DONE) is not there: a new build would replace the level the Windows cook needs"""
    import unpublished
    ri = release_info(S, m)
    if not ri:
        return ""
    sha, public_ok, _ = ri
    ho = os.environ.get("AUTO_HANDOFF", "/mnt/ut4-ddc/handoff")
    wf = os.path.join(S, "release", "win.tsv")
    try:
        wfresh = time.time() - os.path.getmtime(wf) <= RELEASE_FRESH_S
    except OSError:
        wfresh = False
    win = (unpublished.public(S, "win") or {}) if wfresh else {}
    if m not in win and not os.path.exists(os.path.join(ho, m, "win64", "DONE")):
        return "waits: first release %s, no win64 hand-off DONE for the released level" % sha[:12]
    if not public_ok:
        return "waits: released pak %s not public yet" % sha[:12]
    return ""


def released_maps(S, rows):
    return {r["map"] for r in rows if release_info(S, r["map"])}


def order_key(r, host, hl, rel=()):
    """which job a host takes next.
    A map whose record is released goes behind every map without a public pak, whatever its priority (2026-12-26: Thatcher_003, released, was claimed ahead of nine missing maps).
    Host lists are ignored for Blitz altogether (outdated reservations ranked missing maps lower): every Blitz job (FR-*, or priority under 20; first, full, repair) comes before CTF/DM,
    the lists only order the CTF/DM work after that: this host's own list, then CTF/DM on no list, then the other lists' CTF/DM"""
    h, own = hl.get(r["map"], ""), host in hl.values()
    blitz = r["map"].startswith("FR-") or num(r["prio"]) < 20
    mine = own and (h == host or r["type"] == "repair")
    if blitz:
        rank = 0
    else:
        rank = 3 if mine else (4 if h == "" else 5)
    return (1 if r["map"] in rel else 0, rank, num(r["prio"]), r["added"], r["map"])


def candidates(rows, host, lane=None, types=None, push=False):
    """a repair belongs to its home host: only that host's lanes claim it (2026-12-26: a host with an older level in its live content would have repaired from the wrong state).
    The one exception is a PUSH lane (claim --push: a lent host that stages the level from the hand-off itself) that takes repairs (claim --types repair), and only for a row that
    allows it: its env carries REPAIR_ALLOW=push.  Default off.  Full and first builds are not bound to a host (home any / the host that is preferred)."""
    def repair_ok(r):
        return r["home"] == host or (push and bool(types) and "repair" in types and "REPAIR_ALLOW=push" in (r["env"] or "").split(";"))
    return [r for r in rows if r["state"] == "queued" and (not types or r["type"] in types) and (r["type"] != "repair" or repair_ok(r))
            and not (lane and quick_lane(r) == lane) and not r["note"].startswith("not-on %s:" % host)]


def gb(x, d=0.0):
    """'10g' / '34G' / '12' -> 10.0"""
    m = re.match(r"^\s*([0-9.]+)\s*[gG]?\s*$", str(x or ""))
    return float(m.group(1)) if m else d


def job_caps(r, step, bake):
    """(step cap, bake cap) of a job in GB.  Its own settings win over the lane's caps: FINISH_MEM (34g for FR-Mars) holds for every step and the bake;
    FINISH_STEP_MEM / FINISH_BAKE_MEM set one of the two (2026-12-26: TheObservatory carried FINISH_STEP_MEM=16g, the claim counted the lane's 7 GB, and it
    went to a host where 16 GB did not fit)."""
    kv = dict(x.split("=", 1) for x in (r.get("env") or "").split(";") if "=" in x)
    both = gb(kv.get("FINISH_MEM", ""), 0.0)
    st = gb(kv.get("FINISH_STEP_MEM", ""), 0.0) or both or step
    bk = gb(kv.get("FINISH_BAKE_MEM", ""), 0.0) or both or bake
    return st, bk


def really_free(rows, host, step, bake, ram, reserve, free, over=1.35):
    """The caps are ceilings the jobs hardly reach (host-a 2026-12-26: four jobs with 50 GB of caps used 8 of 61 GB and two lanes stood still).  A job may also start
    when the memory that IS free holds it, one whole bake and the reserve; the sum of the caps stays under 1.35 x RAM.  Every container keeps its own cap."""
    ok, steps, bk = budget_ok(rows, host, step, bake, ram, reserve)
    return free >= step + bk + reserve and steps + bk <= over * ram


def budget_ok(rows, host, cand_step, cand_bake, ram, reserve, default_step=10.0, default_bake=16.0):
    """sum of the non-bake caps of the jobs running on the host (with the new one) + ONE bake cap (the largest) must fit RAM minus the reserve"""
    steps, bakes = [cand_step], [cand_bake]
    for r in rows:
        if r["state"] == "running" and r["host"] == host:
            steps.append(gb(r.get("step_gb"), default_step) or default_step)
            bakes.append(gb(r.get("bake_gb"), default_bake) or default_bake)
    return sum(steps) + max(bakes) <= ram - reserve, sum(steps), max(bakes)


def c_claim(S, args, out):
    ram = gb(opt(args, "--ram", ""), 0.0)
    lstep = gb(opt(args, "--step", ""), 10.0)
    lbake = gb(opt(args, "--bake", ""), 16.0)
    reserve = gb(opt(args, "--reserve", ""), 6.0)
    types = [t for t in opt(args, "--types", "").split(",") if t]
    if any(t not in TYPES for t in types):
        out("--types: %s" % ",".join(TYPES))
        return 2
    matfree = opt(args, "--mat-free", flag=True)
    push = opt(args, "--push", flag=True)
    if len(args) != 3:
        out("usage: claim LANE HOST FREE_GB [--ram GB --step GB --bake GB --reserve GB --types T[,T]]")
        return 2
    lane, host, free = args[0], args[1], num(args[2], -1)
    rows = load(S)
    if any(r["state"] == "running" and r["lane"] == lane for r in rows):
        out("lane %s has a job already" % lane)
        return 6
    try: pause_until = float(open(os.path.join(S, "lane-pause", lane)).read().strip())
    except (OSError, ValueError): pause_until = 0.0
    if pause_until > time.time():
        return 1                                       # LANE-SICK: the lane claims nothing until its pause is over
    cand = candidates(rows, host, lane, types, push)
    rw = os.path.join(S, "rwr")                                                       # a running build whose record was released meanwhile: one event at once
    for rr in rows:
        if rr["state"] == "running":
            ri = release_info(S, rr["map"])
            if ri and not os.path.exists(os.path.join(rw, "%s-%s" % (rr["map"], ri[0][:12]))):
                os.makedirs(rw, exist_ok=True); A.write_text(os.path.join(rw, "%s-%s" % (rr["map"], ri[0][:12])), A.utc())
                event(S, "RELEASED-WHILE-BUILDING %s: released pak %s, a %s build runs on %s (lane %s) since %s" % (rr["map"], ri[0][:12], rr["type"], rr["host"], rr["lane"], rr["since"]))
    kept, changed = [], False
    for rr in cand:                                                                   # lock on claim: a released map whose pak is not public yet (or a first release without its win64 hand-off) gets no new build
        why = lock_note(S, rr["map"])
        if why:
            if rr["note"] != why and (not rr["note"] or rr["note"].startswith("waits:")):
                rr["note"] = why; changed = True
            continue
        kept.append(rr)
    if changed:
        save(S, rows)
    cand = kept
    if matfree:                           # a lent host with a read-only content tree: only maps that need no new material (S/matfix.tsv, matfix_table.py); unknown = not for it,
        kn = matfix_table.known(S)                     # except when nothing else is left: then the map is computed first
        okc = [r for r in cand if kn.get(r["map"]) == 0]
        if not okc:
            for r in [r for r in cand if r["map"] not in kn][:20]:
                if matfix_table.ensure(S, r["map"]) == 0: okc.append(r)
        cand = okc
    if not cand:
        return 1
    def fits_row(r):
        if not ram:                                    # the old rule: the job's minimum memory against the free memory
            return num(r["mingb"], 0) <= free
        st, bk = job_caps(r, lstep, lbake)
        if st + bk + reserve > ram:                    # never, whatever else runs: this host's budget cannot hold the job (its step cap, one bake cap, the reserve)
            return False
        return st <= free and (budget_ok(rows, host, st, bk, ram, reserve)[0] or really_free(rows, host, st, bk, ram, reserve, free))
    fits = [r for r in cand if fits_row(r)]
    if not fits:
        return 4
    hl = host_lists(S)
    rel = released_maps(S, fits)
    r = sorted(fits, key=lambda r: order_key(r, host, hl, rel))[0]
    st, bk = job_caps(r, lstep, lbake)
    r.update(state="running", lane=lane, host=host, since=A.utc(), tries=str(int(num(r["tries"], 0)) + 1), step_gb="%g" % st, bake_gb="%g" % bk)
    save(S, rows)
    event(S, "CLAIM %s %s by %s on %s (try %s, caps %g/%g GB)" % (r["map"], r["type"], lane, host, r["tries"], st, bk))
    out("\t".join([r["map"], r["type"], r["env"] or "-", r["prio"], r["tries"], r["home"]]))
    return 0


def last_test_sha(S, m):
    c = A.current_paks(S).get(m)
    return c["sha256"] if c else ""


def gate_late(S, m, pak):
    """the same gate for a pak that did not come through c_done (loops from before the queue, a line added by hand): sync_tests.py asks before the push.
    "" = to the test; otherwise the class: the graph repair is queued (once) or the map is in trouble, and the pak gets no bot test."""
    gcls, gwhy, _ = pak_gate.gate(S, m, pak)
    if not gcls:
        return ""
    with A.lock(S):
        rows = load(S)
        hist = os.path.join(S, "build.done.tsv")
        again = any(h[1] == m and h[8] == "gate nav-links" for h in A.read_tsv(hist, 9, False)[-400:])
        A.append_line(hist, [A.utc(), m, "-", "-", "-", "0", "0", "-", "gate " + gcls])
        if any(r["map"] == m for r in rows):
            event(S, "GATE %s %s: no bot test; its next build waits already" % (m, gcls))
        elif gcls == "nav-links" and not again and homes(S).get(m):
            rows.append(new_row("2.5", "repair", m, homes(S)[m], "10", "gate: " + gwhy[:120].replace("\t", " "), "REPAIR_ONLY=nav"))
            save(S, rows)
            event(S, "GATE %s %s: graph repair queued, no bot test" % (m, gcls))
        else:
            trouble_add(S, m, "-", gcls, gwhy, "-")
            event(S, "TROUBLE %s %s (gate, no bot test)" % (m, gcls))
    return gcls


def _sick_state(S, lane):
    p = os.path.join(S, "lane-sick", lane + ".json")
    try: return json.load(open(p))
    except (OSError, ValueError): return {"streak": [], "pauses": 0}


def _sick_save(S, lane, st):
    os.makedirs(os.path.join(S, "lane-sick"), exist_ok=True)
    A.write_text(os.path.join(S, "lane-sick", lane + ".json"), json.dumps(st))


def lane_sick(S, rows, row, lane, m, rc, secs, tail, why_arg, out):
    snap = dict(row); snap.update(state="queued", lane="", host="", since="", step_gb="", bake_gb="", tries=str(max(0, int(num(row["tries"], 1)) - 1)))
    err = (why_arg or "").strip()
    if not err:
        ls = [l.strip() for l in tail.splitlines() if re.search(r"FAIL|REFUS|PREFLIGHT|Error|error|mounts", l)]
        err = ls[-1] if ls else "rc %d, no error line" % rc
    err = err[:300]
    hist = os.path.join(S, "build.done.tsv")
    st = _sick_state(S, lane)
    st["streak"] = st["streak"] + [snap]
    for i, r in enumerate(rows):
        if r["map"] == m: rows[i] = snap; break
    A.append_line(hist, [A.utc(), m, row["type"], lane, "-", str(rc), secs, "-", "host-refused"])
    if len(st["streak"]) < 2:
        _sick_save(S, lane, st); save(S, rows)
        event(S, "HOST-REFUSED %s rc=%d on %s after %s s, back in the queue, no try: %s" % (m, rc, lane, secs, err))
        out("requeued: host refused, no try")
        return 0
    # the second in a row: every row of the streak is back as it was (also one that another lane took meanwhile and sent to trouble), the lane pauses
    maps = [x["map"] for x in st["streak"]]
    tr = [r for r in trouble_rows(S) if r["map"] not in maps]
    A.write_tsv(os.path.join(S, "trouble.tsv"), [[r[c] for c in TROUBLE_COLS] for r in tr], TROUBLE_COLS)
    for x in {y["map"]: y for y in st["streak"]}.values():
        rows[:] = [r for r in rows if r["map"] != x["map"]] + [x]
    save(S, rows)
    st["pauses"] = int(st.get("pauses", 0)) + 1; st["streak"] = []
    _sick_save(S, lane, st)
    os.makedirs(os.path.join(S, "lane-pause"), exist_ok=True)
    A.write_text(os.path.join(S, "lane-pause", lane), "%d\n" % int(time.time() + SICK_PAUSE))
    event(S, "LANE-SICK %s pause %d of %d (%d s): %s" % (lane, st["pauses"], SICK_MAX, SICK_PAUSE, err))
    if st["pauses"] >= SICK_MAX:
        os.makedirs(os.path.join(S, "alerts"), exist_ok=True)
        A.write_text(os.path.join(S, "alerts", "lane-" + lane), "lane %s stopped: its host refused %d times (%s)\n" % (lane, SICK_MAX * 2, err))
        out("lane sick: stops")
        return 8
    out("lane sick: pauses %d s, no try counted" % SICK_PAUSE)
    return 0


def c_done(S, args, out):
    secs_given = "--secs" in args                       # a done line without the job's duration (tests, hand calls) is never "within SICK_SECS of its claim"
    lane = opt(args, "--lane", "")
    pak = opt(args, "--pak", "")
    commit = opt(args, "--commit", "-")
    log = opt(args, "--log", "-")
    secs = opt(args, "--secs", "0")
    why_arg = opt(args, "--why", "")
    notrun = opt(args, "--notrun", "")                # steps that ran but did not finish (no done marker): the build is TROUBLE, also with rc 0
    notrun_infra = opt(args, "--notrun-infra", "")    # steps the host refused or could not start (memory gate, docker 125-127): no try, back in the queue
    if len(args) != 2 or not lane:
        out("usage: done MAP RC --lane L [--pak P] [--commit C] [--log F] [--secs N] [--why TEXT] [--notrun a,b] [--notrun-infra a,b]")
        return 2
    m, rc = args[0], int(args[1])
    rows = load(S)
    row = next((r for r in rows if r["map"] == m and r["state"] == "running" and r["lane"] == lane), None)
    if row is None:
        out("NOT OWNER: %s is not running on lane %s (released meanwhile?); nothing changed" % (m, lane))
        event(S, "DONE-IGNORED %s rc=%s lane=%s (not the owner)" % (m, rc, lane))
        return 5
    hist = os.path.join(S, "build.done.tsv")
    if not (rc == PREFLIGHT_RC or (rc in INFRA_RC and secs_given and num(secs, 1e9) < SICK_SECS)):           # anything else ends a run of host refusals
        _st = _sick_state(S, lane)
        if _st["streak"] or (rc == 0 and _st.get("pauses")):
            _st["streak"] = []; _st["pauses"] = 0 if rc == 0 else _st.get("pauses", 0); _sick_save(S, lane, _st)
    ok = rc == 0 and bool(pak) and os.path.isfile(pak) and os.path.getsize(pak) > 0
    if (notrun or notrun_infra) and rc not in (PREFLIGHT_RC, AWAY_RC):
        # a build step that did not run is never DONE (notrun.py): the pak is not handed on as new, no test row is made, the build ends as TROUBLE with the step's name
        if notrun_infra and not notrun:
            mo = re.search(r"notrun=(\d+)", row.get("note") or ""); n_nr = int(mo.group(1)) if mo else 0
            if n_nr < OOM_FREE:      # the host refused or could not start a step: not the map's fault, no try used (three in a row on one row end the free passes)
                row.update(state="queued", lane="", host="", since="", step_gb="", bake_gb="", tries=str(max(0, int(num(row.get("tries"), 1)) - 1)),
                           note="notrun=%d: step not started on the host (%s), back in the queue (no try used)" % (n_nr + 1, notrun_infra))
                save(S, rows)
                A.append_line(hist, [A.utc(), m, row["type"], lane, row["host"], str(rc), secs, "-", "notrun-infra"])
                event(S, "NOT-RUN %s step refused or not started: %s; back in the queue (no try used, %d of %d)" % (m, notrun_infra, n_nr + 1, OOM_FREE))
                out("requeued: step refused by the host, no try consumed")
                return 0
        names = ",".join(x for x in (notrun, notrun_infra) if x)
        rows.remove(row); save(S, rows)
        A.append_line(hist, [A.utc(), m, row["type"], lane, row["host"], str(rc if rc else 1), secs, "-", "fail"])
        try:
            import shutil as _sh
            if log and os.path.exists(log): _sh.copyfile(log, log + ".failed-" + A.utc().replace(":", "").replace("-", ""))
        except Exception: pass
        trouble_add(S, m, "-", "step-not-run", "step not run: " + names + (" (build rc=%d)" % rc if rc else " (build rc=0)"), log)
        event(S, "TROUBLE %s step-not-run: %s rc=%d" % (m, names, rc))
        out("trouble: %s step-not-run %s" % (m, names))
        return 0
    why = ""
    if rc == 0 and not ok:
        why = "the job reported success but there is no pak at %s" % (pak or "(none given)")
    tail = ""
    if log and log != "-":
        try:
            tail = "".join(open(log, errors="replace").readlines()[-200:])
        except OSError:
            pass
    if ok:
        sha = sha256(pak)
        new = sha != last_test_sha(S, m)
        gcls, gwhy, gnotes = pak_gate.gate(S, m, pak)                      # before a bot test is spent: graph finished? floor under every player start?
        for x in gnotes:
            event(S, "GATE-NOTE %s %s" % (m, x))
        if gcls:
            host = row["host"] or row["home"]
            tr = [r for r in trouble_rows(S) if r["map"] != m]
            A.write_tsv(os.path.join(S, "trouble.tsv"), [[r[c] for c in TROUBLE_COLS] for r in tr], TROUBLE_COLS)
            set_home(S, m, host)
            rows.remove(row)
            again = any(h[1] == m and h[8] == "gate nav-links" for h in A.read_tsv(hist, 9, False)[-400:]) or "REPAIR_ONLY=nav" in row["env"]
            A.append_line(hist, [A.utc(), m, row["type"], lane, row["host"], "0", secs, sha, "gate " + gcls])
            if gcls == "nav-links" and not again:
                rows.append(new_row("2.5", "repair", m, host, "10", "gate: " + gwhy[:120].replace("\t", " "), "REPAIR_ONLY=nav"))
                save(S, rows)
                event(S, "GATE %s %s: graph repair queued, no bot test" % (m, gcls))
                out("gate: unfinished graph, repair queued")
                return 0
            save(S, rows)
            trouble_add(S, m, sha, gcls, gwhy, log)
            event(S, "TROUBLE %s %s (gate, no bot test)" % (m, gcls))
            out("trouble: %s %s" % (m, gcls))
            return 0
        if new:
            A.append_line(os.path.join(S, "test.queue"), [m, pak, sha, commit, A.utc()])
            tr = [r for r in trouble_rows(S) if r["map"] != m]            # a new pak is to be tested: the old verdict is no longer the map's
            A.write_tsv(os.path.join(S, "trouble.tsv"), [[r[c] for c in TROUBLE_COLS] for r in tr], TROUBLE_COLS)
        set_home(S, m, row["host"] or row["home"])
        rows.remove(row)
        save(S, rows)
        A.append_line(hist, [A.utc(), m, row["type"], lane, row["host"], "0", secs, sha, "new pak" if new else "same pak"])
        event(S, "DONE %s rc=0 %s" % (m, "new pak " + sha[:12] if new else "same pak"))
        out("ok %s %s" % (m, "new pak, test queued" if new else "pak unchanged, not queued again"))
        return 0
    if rc == PREFLIGHT_RC or (rc in INFRA_RC and secs_given and num(secs, 1e9) < SICK_SECS):
        # the job ended within SICK_SECS of its claim for a reason of the HOST (its own preflight refused = 253, or an infrastructure code before anything was built): the map did
        # nothing, so no try and no trouble: the row goes back as it was (priority, note, not-on).  Two such failures in a row on one lane = the lane is sick: it pauses
        # SICK_PAUSE seconds (claim answers nothing), ONE LANE-SICK event with the last error line; after SICK_MAX pauses the lane stops (exit 8) with an alert.
        return lane_sick(S, rows, row, lane, m, rc, secs, tail, why_arg, out)
    if rc == AWAY_RC:          # the build host vanished (laptop taken away): not the map's fault and not the retry's either
        row.update(state="queued", lane="", host="", since="", step_gb="", bake_gb="", note="host away (rc %d): back in the queue" % AWAY_RC)
        save(S, rows)
        A.append_line(hist, [A.utc(), m, row["type"], lane, row["host"], str(rc), secs, "-", "away"])
        event(S, "AWAY %s back in the queue (%s; no retry counted)" % (m, "too hot to start" if "AWAY: CPU" in tail[-3000:] else "build host vanished"))
        out("requeued: too hot to start, no retry consumed" if "AWAY: CPU" in tail[-3000:] else "requeued: build host away, no retry consumed")
        return 0
    sbh = os.path.join(S, "stop-by-hand", m)                                         # a build someone stopped by hand: not a kill for memory, no try, the row is blocked with the text of the file
    if rc != 0 and os.path.isfile(sbh):
        txt = " ".join(open(sbh, errors="replace").read().split())[:190] or "stopped by hand"
        row.update(state="blocked", lane="", host="", since="", step_gb="", bake_gb="", tries=str(max(0, int(num(row.get("tries"), 1)) - 1)), note=txt)
        save(S, rows)
        A.append_line(hist, [A.utc(), m, row["type"], lane, row["host"], str(rc), secs, "-", "stopped by hand"])
        event(S, "STOPPED-BY-HAND %s rc=%d: %s (no try used, row blocked)" % (m, rc, txt))
        out("blocked: stopped by hand, no try consumed")
        return 0
    # a kill for memory (the global OOM killer took the container: rc 137, "Killed", "oom-kill", KILLED-LOWMEM) says something about the HOST's memory at that moment, not about the map:
    # back in the queue without a try (FR-FudgeFactory 2026-12-26 10:44:43Z went to trouble as build-fail).  Three in a row on one row end the free passes (note "oom=3").
    if rc != 0 and (rc == 137 or OOM_RX.search(tail[-6000:])):
        mo = re.search(r"oom=(\d+)", row.get("note") or ""); n_oom = int(mo.group(1)) if mo else 0
        if n_oom < OOM_FREE:
            row.update(state="queued", lane="", host="", since="", step_gb="", bake_gb="", tries=str(max(0, int(num(row.get("tries"), 1)) - 1)),
                       note="oom=%d: killed for memory on the host, back in the queue (no try used)" % (n_oom + 1))
            save(S, rows)
            A.append_line(hist, [A.utc(), m, row["type"], lane, row["host"], str(rc), secs, "-", "oom"])
            event(S, "OOM %s rc=%d killed for memory, back in the queue (no try used, %d of %d)" % (m, rc, n_oom + 1, OOM_FREE))
            out("requeued: killed for memory, no try consumed")
            return 0
    wrong_host = "FATAL: WRONG-HOST" in tail[-6000:]
    infra = (rc in INFRA_RC) or wrong_host or bool(INFRA_RX.search(tail[-6000:]))
    # a job that ends with an error within 2 minutes built nothing: the host is not set up, or the map's input is wrong.  Back in the queue for the OTHER lanes;
    # a second lane failing the same way = the map's own fault (trouble).  Two such failures in a row on one lane: the lane must stop (exit 8) and an alert
    # stands, so one broken host cannot send the whole queue to trouble (host-d 2026-12-25: 39 jobs in 40 s).
    if rc not in (0, AWAY_RC) and not infra and num(secs, 1e9) < QUICK_SECS and quick_lane(row) in ("", lane):
        mine = [h for h in A.read_tsv(hist, 9, False) if h[3] == lane]
        again = bool(mine) and mine[-1][8] == "quick"
        row.update(state="queued", lane="", host="", since="", note="quick failure on %s rc=%d" % (lane, rc))
        save(S, rows)
        A.append_line(hist, [A.utc(), m, row["type"], lane, "-", str(rc), secs, "-", "quick"])
        event(S, "QUICK-FAIL %s rc=%d on %s after %s s: back in the queue%s" % (m, rc, lane, secs, "; the lane stops" if again else ""))
        if again:
            os.makedirs(os.path.join(S, "alerts"), exist_ok=True)
            A.write_text(os.path.join(S, "alerts", "lane-" + lane), "lane %s stopped: two jobs failed at once (%s rc=%d); its host is not set up right\n" % (lane, m, rc))
        out("quick failure: requeued for another lane")
        return 8 if again else 7
    reason = why or "build failed rc=%d" % rc
    A.append_line(hist, [A.utc(), m, row["type"], lane, row["host"], str(rc if rc else 1), secs, "-", "infra" if infra else "fail"])
    if infra and row["infra"] == "0":
        lhost = row["host"]
        row.update(state="queued", lane="", host="", since="", step_gb="", bake_gb="", infra="1", note="retry after infrastructure failure: " + reason)
        if "bake stopped by the watchdog" in tail and row["type"] != "repair":
            row["note"] = "not-on %s: its light bake hung there" % (lhost or "-")
        if wrong_host: row.update(infra="0", note="not-on %s: its content is read-only and this map has meshes to repair there" % (lhost or "-"))      # not a try
        save(S, rows)
        try:      # the second run writes the same log file: keep the first run's log under its own name
            import shutil as _sh
            if log and os.path.exists(log): _sh.copyfile(log, log + ".failed-" + A.utc().replace(":", "").replace("-", ""))
        except Exception: pass
        event(S, "RETRY %s (infrastructure) rc=%d" % (m, rc))
        out("requeued once: infrastructure cause")
        return 0
    try:
        import shutil as _sh
        if log and os.path.exists(log): _sh.copyfile(log, log + ".failed-" + A.utc().replace(":", "").replace("-", ""))
    except Exception: pass
    cls = "build-infra" if infra else "build-fail"
    rows.remove(row)
    save(S, rows)
    trouble_add(S, m, "-", cls, reason + (" [%s]" % INFRA_RX.search(tail).group(0) if infra and INFRA_RX.search(tail) else ""), log)
    event(S, "TROUBLE %s %s rc=%d" % (m, cls, rc))
    out("trouble: %s %s" % (m, cls))
    return 0


def c_requeue(S, args, out):
    typ = opt(args, "--type", "")
    prio = opt(args, "--prio", "")
    dry = opt(args, "--dry", flag=True)
    if len(args) != 1 or typ not in ("", "repair", "full"):
        out("usage: requeue-class CLASS [--type repair|full] [--prio N] [--dry]")
        return 2
    cls = args[0]
    tab = A.classes().get(cls)
    if tab is None and cls not in ("build-fail", "build-infra", "step-not-run"):
        out("unknown class %s (classes.tsv)" % cls)
        return 2
    default = tab["rebuild"] if tab else "full"
    if default == "none" and not typ:
        out("class %s has no automatic rebuild (%s): use --type to force one" % (cls, (tab or {}).get("mark") or (tab or {}).get("note")))
        return 0
    rb_path = os.path.join(S, "rebuilds.tsv")
    rb = {(r[0], r[1]): int(r[2]) for r in A.read_tsv(rb_path, 3, False) if r[2].isdigit()}
    rows, tr, n, lim, skip = load(S), trouble_rows(S), 0, 0, 0
    hm = homes(S)
    keep = []
    for t in tr:
        if t["class"] != cls or t["mark"] == "LIMIT":
            keep.append(t)
            continue
        m = t["map"]
        if any(r["map"] == m for r in rows):
            skip += 1
            keep.append(t)
            continue
        if rb.get((m, cls), 0) >= 2:
            t["mark"] = "LIMIT"
            keep.append(t)
            lim += 1
            continue
        want = typ or default
        home = hm.get(m, "")
        if want == "repair" and not home:
            want = "full"
        p = prio or ("4" if want == "repair" else "3")
        if dry:
            out("would requeue %s as %s prio %s" % (m, want, p))
            keep.append(t)
            continue
        rb[(m, cls)] = rb.get((m, cls), 0) + 1
        rows.append(new_row(p, want, m, home or A.local_env(("ID_BATCH",))["ID_BATCH"], 14 if want == "full" else 10, "requeue %s (rebuild %d)" % (cls, rb[(m, cls)])))
        n += 1
    if not dry:
        save(S, rows)
        A.write_tsv(os.path.join(S, "trouble.tsv"), [[t[c] for c in TROUBLE_COLS] for t in keep], TROUBLE_COLS)
        A.write_tsv(rb_path, [[m, c, str(v)] for (m, c), v in sorted(rb.items())])
        event(S, "REQUEUE-CLASS %s requeued=%d limit=%d already-queued=%d" % (cls, n, lim, skip))
    out("class %s: %d requeued, %d at the rebuild limit (LIMIT), %d already in the queue" % (cls, n, lim, skip))
    return 0


def lanes(S):
    d = {}
    ld = os.path.join(S, "lanes")
    for f in os.listdir(ld) if os.path.isdir(ld) else []:
        if f.endswith(".json"):
            try:
                d[f[:-5]] = json.load(open(os.path.join(ld, f)))
            except Exception:
                pass
    return d


def c_heartbeat(S, args, out):
    if len(args) != 7:
        out("usage: heartbeat LANE HOST PID MAP|- LOG|- LOGMTIME CONTAINER")
        return 2
    lane, host, pid, m, log, lm, ct = args
    os.makedirs(os.path.join(S, "lanes"), exist_ok=True)
    A.write_text(os.path.join(S, "lanes", lane + ".json"), json.dumps({"lane": lane, "host": host, "pid": int(pid), "map": "" if m == "-" else m, "log": log,
                 "logmtime": int(float(lm)), "container": ct == "1", "seen": int(time.time()), "state": "job" if m != "-" else "idle", "ended": ""}))
    return 0


def c_alert(S, args, out):
    """alert NAME TEXT... | alert-clear NAME : S/alerts/NAME (status.py shows every file there)"""
    os.makedirs(os.path.join(S, "alerts"), exist_ok=True)
    if len(args) < 1 or not re.match(r"^[A-Za-z0-9_.-]+$", args[0]):
        out("usage: alert NAME TEXT")
        return 2
    A.write_text(os.path.join(S, "alerts", args[0]), " ".join(args[1:]) + "\n")
    return 0


def c_alert_clear(S, args, out):
    try:
        os.remove(os.path.join(S, "alerts", args[0]))
    except OSError:
        pass
    return 0


def c_host_report(S, args, out):
    """host-report HOST CPU_PCT FREE_GB LANES_RUNNING LANES_CONFIGURED TESTS: S/hosts/<host>.json, with the last 30 minutes of cpu samples (for the 10-minute rules)"""
    if len(args) != 6:
        out("usage: host-report HOST CPU FREE_GB LANES_RUN LANES_CONF TESTS")
        return 2
    h = args[0]
    os.makedirs(os.path.join(S, "hosts"), exist_ok=True)
    p = os.path.join(S, "hosts", h + ".json")
    try:
        d = json.load(open(p))
    except Exception:
        d = {}
    now = int(time.time())
    hist = [x for x in d.get("hist", []) if now - x[0] <= 1800] + [[now, float(args[1])]]
    d = {"host": h, "seen": now, "cpu": float(args[1]), "free_gb": float(args[2]), "lanes_run": int(args[3]), "lanes_conf": int(args[4]), "tests": int(args[5]), "hist": hist}
    A.write_text(p, json.dumps(d))
    warn_no_lane(S, now)
    return 0


def warn_no_lane(S, now, wait=1200):
    """one NO-LANE event per queued repair that waits longer than <wait> seconds although no living lane is on its home host"""
    alive = set()
    for f in glob.glob(os.path.join(S, "lanes", "*.json")):
        try: d = json.load(open(f))
        except Exception: continue
        if d.get("state") != "ended" and now - float(d.get("seen") or 0) < 900: alive.add(d.get("host"))
    p = os.path.join(S, "nolane.seen")
    seen = {tuple(r[:2]) for r in A.read_tsv(p, 2, False)}
    for r in load(S):
        if r["state"] != "queued" or r["type"] != "repair" or r["home"] in alive or (r["map"], r["added"]) in seen: continue
        try: age = now - calendar.timegm(time.strptime(r["added"], "%Y-%m-%dT%H:%M:%SZ"))
        except ValueError: continue
        if age < wait: continue
        event(S, "NO-LANE %s repair prio %s: no running lane on its home host %s" % (r["map"], r["prio"], r["home"]))
        A.append_line(p, [r["map"], r["added"]])


def c_lane_end(S, args, out):
    lane, reason = args[0], " ".join(args[1:])
    os.makedirs(os.path.join(S, "lanes"), exist_ok=True)
    p = os.path.join(S, "lanes", lane + ".json")
    try:
        d = json.load(open(p))
    except Exception:
        d = {"lane": lane}
    d.update(state="ended", ended=reason, map="", seen=int(time.time()), endedat=A.utc())
    A.write_text(p, json.dumps(d))
    return 0


def c_lane_why(S, args, out):
    """lane-why <lane> <reason | ->: why this lane waits although jobs are queued; status.py shows it instead of an alert while it is fresh"""
    os.makedirs(os.path.join(S, "lanes"), exist_ok=True); p = os.path.join(S, "lanes", args[0] + ".why"); r = " ".join(args[1:])
    if r in ("", "-"):
        if os.path.exists(p): os.remove(p)
    else: A.write_text(p, r)
    return 0


def since_epoch(r):
    try: return calendar.timegm(time.strptime(r["since"], "%Y-%m-%dT%H:%M:%SZ"))
    except (ValueError, KeyError): return 0


def c_release(S, args, out):
    hb = int(opt(args, "--hb-max", "1800"))
    lm = int(opt(args, "--log-max", "7200"))
    rows, ln, now, n = load(S), lanes(S), time.time(), 0
    for r in rows:
        if r["state"] != "running":
            continue
        l = ln.get(r["lane"])
        why = ""
        if l is None or now - l.get("seen", 0) > hb:
            why = "owner dead: no heartbeat from lane %s for %s min" % (r["lane"], "?" if l is None else int((now - l.get("seen", 0)) / 60))
        elif l.get("map") != r["map"]:
            if now - since_epoch(r) < 300: continue      # just claimed: the lane's report is still the one of its last job (a1-1 2026-12-26: a claim taken away in the same second)
            if l.get("container"):
                out("NOT released %s: lane %s reports no such job but a container of its worker id still runs" % (r["map"], r["lane"]))
                continue
            why = "owner dead: lane %s works on %s now" % (r["lane"], l.get("map") or "nothing")
        elif not l.get("container") and l.get("logmtime", 0) and now - max(l["logmtime"], since_epoch(r)) > lm:      # a fresh claim still shows the map's old log
            why = "log unchanged for %d min and no container runs" % int((now - max(l["logmtime"], since_epoch(r))) / 60)
        if why:
            r.update(state="queued", lane="", host="", since="", step_gb="", bake_gb="", note="released: " + why)
            n += 1
            out("released %s: %s" % (r["map"], why))
            event(S, "RELEASE %s: %s" % (r["map"], why))
    if n:
        save(S, rows)
    return 0


def c_block(S, args, out):
    rows = load(S)
    r = next((r for r in rows if r["map"] == args[0]), None)
    if not r or r["state"] == "running":
        out("no queued row for %s" % args[0])
        return 1
    r.update(state="blocked", note=" ".join(args[1:]))
    save(S, rows)
    return 0


def c_not_on(S, args, out):
    """not-on MAP HOST REASON: a queued job that this host cannot do (memory, read-only content); the other hosts still take it"""
    rows = load(S)
    r = next((r for r in rows if len(args) > 1 and r["map"] == args[0] and r["state"] == "queued"), None)
    if not r:
        out("not queued, or usage: not-on MAP HOST REASON")
        return 1
    r["note"] = "not-on %s: %s" % (args[1], " ".join(args[2:]) or "set by hand")
    save(S, rows)
    return 0


def c_unblock(S, args, out):
    rows = load(S)
    r = next((r for r in rows if r["map"] == args[0] and r["state"] == "blocked"), None)
    if not r:
        out("%s is not blocked" % args[0])
        return 1
    r.update(state="queued", note="")
    save(S, rows)
    return 0


def c_rm(S, args, out):
    rows = load(S)
    r = next((r for r in rows if r["map"] == args[0]), None)
    if not r or r["state"] == "running":
        out("nothing to remove (or it is running)")
        return 1
    rows.remove(r)
    save(S, rows)
    return 0


def c_required(S, args, out):
    """required -> the lines of S/required.tsv: <file in work-mapport>\\t<text it must contain>.  A lane whose installed files lack one claims nothing."""
    for r in A.read_tsv(os.path.join(S, "required.tsv"), 2, False):
        out("\t".join(r[:2]))
    return 0


def c_req_sums(S, args, out):
    """req-sums -> the lines of S/required.sums (the release in force: commit, repository path, sha256), rc 3 when the file is missing or unreadable.
    A first line "#armed" says the file was written once (marker required.sums.written, made by req_sums.py write): from then on a missing or broken file
    stops the lanes (no claim, one event); before that the check is off and they build on.  A lane compares its installed scripts with it before every claim."""
    p = os.path.join(S, "required.sums")
    if os.path.exists(p + ".written"):
        out("#armed")
    try:
        with open(p) as f:
            for l in f.read().splitlines():
                out(l)
    except OSError:
        return 3
    return 0


def c_scale(S, args, out):
    """scale HOST MAX RUNNING LAST_ACTION_EPOCH [--ram GB --step GB --bake GB --reserve GB] -> `up|down|hold <why>`
    up: a job waits for the host, RUNNING < MAX, the host was below 80 % busy for 10 minutes (samples since the last scale action only) and one more lane fits the memory rule
    (non-bake caps + one bake cap <= RAM - reserve; running lanes counted by their claimed caps, the new one by the lane caps).  RUNNING == 0 and a job waits: up.
    down: more than one lane runs and the host was above 95 % busy for 10 minutes (same window): the caller lets the newest lane end after its job."""
    ram = gb(opt(args, "--ram", ""), 0.0)
    lstep = gb(opt(args, "--step", ""), 10.0)
    lbake = gb(opt(args, "--bake", ""), 16.0)
    reserve = gb(opt(args, "--reserve", ""), 6.0)
    up_below = num(opt(args, "--up-below", "80"), 80)
    down_above = num(opt(args, "--down-above", "95"), 95)
    if len(args) != 4:
        out("usage: scale HOST MAX RUNNING LAST_ACTION [--ram ..]")
        return 2
    host, mx, run, last = args[0], int(num(args[1], 1)), int(num(args[2], 0)), int(num(args[3], 0))
    rows = load(S)
    waits = bool(candidates(rows, host))
    if run == 0:
        out("up no lane runs" if waits else "hold nothing waits")
        return 0
    try:
        d = json.load(open(os.path.join(S, "hosts", host + ".json")))
    except Exception:
        out("hold no cpu report of the host")
        return 0
    now = int(time.time())
    t0 = max(now - 600, last)
    w = [x for x in d.get("hist", []) if x[0] >= t0]
    if now - d.get("seen", 0) > 300:
        out("hold the cpu report is %d s old" % (now - d.get("seen", 0)))
    elif len(w) < 3 or max(x[0] for x in w) - min(x[0] for x in w) < 540:
        out("hold fewer than 10 minutes of samples since the last change")
    else:
        m = sum(x[1] for x in w) / len(w)
        if run > max(1, mx // 2) and m > down_above:          # a full host is what we want: never below half of its lanes
            out("down host %.0f %% busy for 10 minutes (> %g)" % (m, down_above))
        elif not waits:
            out("hold nothing waits")
        elif run >= mx:
            out("hold %d of %d lanes run" % (run, mx))
        elif m >= up_below:
            out("hold host %.0f %% busy (>= %g)" % (m, up_below))
        elif ram and not budget_ok(rows, host, lstep, lbake, ram, reserve)[0]:
            out("hold one more lane does not fit the memory rule (ram %g, reserve %g)" % (ram, reserve))
        else:
            out("up host %.0f %% busy for 10 minutes (< %g), %d of %d lanes, memory fits" % (m, up_below, run, mx))
    return 0


TCLAIM_S = int(os.environ.get("AUTO_TCLAIM_S", "900"))          # a test claim without a beat for this long = the runner vanished: the test goes back
PUSHED_WAIT_S = int(os.environ.get("AUTO_PUSHED_WAIT_S", "1800"))  # a pak pushed to the host-c runner is left to it this long before another runner may take the test
REMOTE_FAILS_MAX = 2


def tkey(m, sha):
    return "%s-%s" % (m, sha[:12])


def tclaim_read(S, m, sha):
    try:
        return json.load(open(os.path.join(S, "tclaims", tkey(m, sha) + ".json")))
    except Exception:
        return None


RCLAIM_STALE_S = 1800        # host-c's rule: a claim file nobody touched for 30 minutes is stale
RCLAIM_SEEN_S = int(os.environ.get("AUTO_RCLAIM_SEEN_S", "240"))     # sync_tests.py refreshes S/rclaims every cycle; older than this and it is not trusted


def my_runners(S):
    """every runner name that ever claimed here (the 'who' of claim files that are ours)"""
    d = os.path.join(S, "tclaims")
    out = set()
    for f in os.listdir(d) if os.path.isdir(d) else []:
        try:
            c = json.load(open(os.path.join(d, f)))
        except Exception:
            continue
        out.update(x for x in (c.get("runner"), c.get("last_runner")) if x)
    return out


def rclaim_live(S, m, sha, mine=None):
    """a claim file on host-c's daemon/claims (pulled by sync_tests.py) for this pak, made by someone else (host-c's daemon, host-e's driver ...), still fresh"""
    p = os.path.join(S, "rclaims", tkey(m, sha) + ".json")
    try:
        d = json.load(open(p))
    except Exception:
        return False
    now = time.time()
    if now - d.get("seen", 0) > RCLAIM_SEEN_S or d.get("age", 0) + (now - d.get("seen", 0)) >= RCLAIM_STALE_S:
        return False
    return d.get("who", "") not in (mine if mine is not None else my_runners(S))


def tests_known(S):
    """(map, sha) with a verdict: host-c's pulled routing files and the remote runners' files"""
    k = set()
    for f, n in (("pull/phase3.tsv", 5), ("pull/trouble.tsv", 4), ("pull/remote_phase3.tsv", 5), ("pull/remote_trouble.tsv", 4)):
        for r in A.read_tsv(os.path.join(S, f), 2, False):
            k.add((r[0], r[1]))
    return k


def _ready_paks(S):
    """(map, linux pak path) of every ready record, whoever built it and on whichever host (AUTO_READY_DIR, default S/../../ready)"""
    d = os.environ.get("AUTO_READY_DIR", os.path.normpath(os.path.join(S, "..", "..", "ready")))
    out_ = []
    for f in sorted(glob.glob(os.path.join(d, "*.json"))):
        try:
            j = json.load(open(f))
            p = ((j.get("paks") or {}).get("linux") or {}).get("path") or ""
        except Exception:
            continue
        if p:
            out_.append((j.get("map") or os.path.basename(f)[:-5], p))
    return out_


def _testq_cache(S):
    c = {}
    for r in A.read_tsv(os.path.join(S, "testq_sha.cache"), 4, False):
        c[r[0]] = r                                                  # the last line of a path wins
    return c


def _sig(p):
    st = os.stat(p)
    return "%d:%d" % (st.st_size, int(st.st_mtime)), st.st_mtime


def c_testq_hash(S, args, out):
    """testq-hash : runs WITHOUT the queue lock (hashing a pak takes seconds): sha256 of every ready record's linux pak that is not in S/testq_sha.cache
    with the pak's present size and mtime; appends the lines.  testq-compare reads only this cache."""
    cache = _testq_cache(S); n = 0
    for m, p in _ready_paks(S):
        if not os.path.isfile(p):
            continue
        sig, _ = _sig(p)
        c = cache.get(p)
        if c and c[1] == sig:
            continue
        A.append_line(os.path.join(S, "testq_sha.cache"), [p, sig, sha256(p), A.utc()]); n += 1
        cache[p] = [p, sig, "", ""]
    out("%d pak(s) hashed" % n)
    return 0


def c_testq_compare(S, args, out):
    """testq-compare [--apply] : the test queue by comparison, not by event: every pak (of a ready record, any host, any builder) whose sha256 has no
    verdict row (tests_known) and no line in test.queue gets a line in test.queue (built_utc = the pak's mtime).  Without --apply it only lists them.
    Holds the queue lock only for reading small files: it NEVER hashes a pak, it takes the sha256 from S/testq_sha.cache (testq-hash fills it, unlocked);
    a pak without a cache line for its present size and mtime is listed as UNHASHED and skipped."""
    apply_ = "--apply" in args
    known = tests_known(S)
    queued = {(r["map"], r["sha256"]) for r in A.table(os.path.join(S, "test.queue"), A.TEST_COLS, 5)}
    cache = _testq_cache(S)
    busy = {r["map"] for r in load(S) if r["type"] == "repair" or r["state"] in ("queued", "running")}       # a map with a repair (or any build row) waiting or running in build.queue is not tested yet: its pak is about to change
    add, seen, unh = [], set(), 0
    for m, p in _ready_paks(S):
        if not os.path.isfile(p) or (m, p) in seen:
            continue
        seen.add((m, p))
        sig, mt = _sig(p)
        c = cache.get(p)
        if not c or c[1] != sig:
            unh += 1; out("UNHASHED %s %s" % (m, p)); continue
        sha = c[2]
        if (m, sha) in known or (m, sha) in queued:
            continue
        if m in busy:
            out("SKIP %s %s: a build or repair row is waiting or running" % (m, sha[:12])); continue
        add.append((m, p, sha, A.utc(mt)))
    for m, p, sha, bu in add:
        out("%s %s %s %s" % ("ADD" if apply_ else "WOULD-ADD", m, sha[:12], p))
        if apply_:
            A.append_line(os.path.join(S, "test.queue"), [m, p, sha, "-", bu])
            event(S, "TESTQ-COMPARE %s %s: no verdict row, put in test.queue" % (m, sha[:12]))
    out("%d pak(s) %s, %d unhashed (run testq-hash)" % (len(add), "added" if apply_ else "would be added", unh))
    return 0


def c_test_claim(S, args, out):
    """test-claim RUNNER : one test of the CURRENT pak of a map that has no verdict, no live claim, was not pushed to host-c's runner recently (or never),
    and failed fewer than 2 times on remote runners.  Prints map, pak, sha256, commit.  The claim needs test-beat every minute; 15 minutes without one
    and the test is free again (a vanished host = the test goes back).  Exit 1 = nothing to take."""
    if len(args) != 1:
        out("usage: test-claim RUNNER")
        return 2
    runner = args[0]
    now = int(time.time())
    mine = my_runners(S)
    known = tests_known(S)
    pushed = {(r[0], r[1]): r for r in A.read_tsv(os.path.join(S, "test.pushed"), 3, False)}
    os.makedirs(os.path.join(S, "tclaims"), exist_ok=True)
    best = None
    for m, r in sorted(A.current_paks(S).items(), key=lambda kv: kv[1]["built_utc"]):
        key = (m, r["sha256"])
        if key in known or not os.path.isfile(r["pak"]):
            continue
        c = tclaim_read(S, m, r["sha256"]) or {}
        if c.get("runner") and now - c.get("beat", 0) <= TCLAIM_S and not c.get("done"):
            continue
        if c.get("fails", 0) >= REMOTE_FAILS_MAX:
            continue
        if rclaim_live(S, m, r["sha256"], mine):                                  # host-c's daemon or another driver has this pak
            continue
        pr = pushed.get(key)
        if pr and pr[2] == "pushed" and (len(pr) < 4 or now - A.parse_utc(pr[3]) < PUSHED_WAIT_S):
            continue
        if pr and pr[2].startswith("remote:") and not (c and c.get("runner")):
            continue
        rank = (1 if pr else 0, r["built_utc"])
        if best is None or rank < best[0]:
            best = (rank, r, c)
    if best is None:
        return 1
    r, c = best[1], best[2]
    if c.get("runner") and not c.get("done") and now - c.get("beat", 0) > TCLAIM_S:        # the earlier runner vanished
        c["fails"] = c.get("fails", 0) + 1
        event(S, "TEST-VANISHED %s (runner %s): the test goes back" % (r["map"], c["runner"]))
        if c["fails"] >= REMOTE_FAILS_MAX:
            A.write_text(os.path.join(S, "tclaims", tkey(r["map"], r["sha256"]) + ".json"), json.dumps(c))
            return 1
    c.update(runner=runner, last_runner=runner, since=now, beat=now, done=0, map=r["map"], sha256=r["sha256"])
    A.write_text(os.path.join(S, "tclaims", tkey(r["map"], r["sha256"]) + ".json"), json.dumps(c))
    event(S, "TEST-CLAIM %s by %s" % (r["map"], runner))
    out("\t".join([r["map"], r["pak"], r["sha256"], r["commit"]]))
    return 0


def c_test_beat(S, args, out):
    c = tclaim_read(S, args[1], args[2]) if len(args) == 3 else None
    if not c or c.get("runner") != args[0]:
        out("no claim of %s on that test" % (args[0] if args else "?"))
        return 1
    c["beat"] = int(time.time())
    A.write_text(os.path.join(S, "tclaims", tkey(args[1], args[2]) + ".json"), json.dumps(c))
    return 0


def c_test_fail(S, args, out):
    """test-fail RUNNER MAP SHA WHY : the runner could not run it (infrastructure): the claim ends, the test is free again (2 such failures: host-c's runner keeps it)"""
    c = tclaim_read(S, args[1], args[2]) if len(args) >= 3 else None
    if not c or c.get("runner") != args[0]:
        return 1
    c.update(runner="", fails=c.get("fails", 0) + 1, note=" ".join(args[3:])[:200])
    A.write_text(os.path.join(S, "tclaims", tkey(args[1], args[2]) + ".json"), json.dumps(c))
    event(S, "TEST-FAIL %s on %s: %s" % (args[1], args[0], c["note"]))
    return 0


def c_test_done(S, args, out):
    """test-done RUNNER MAP SHA  (stdin: JSON {"phase3": [[map, sha, verdict, class, time]], "trouble": [[map, sha, class, reason, replay, log]], "headless": [[...]]})
    appends the runner's routing lines to S/pull/remote_*.tsv (route.py reads them beside host-c's), ends the claim, and marks the pak as handled (test.pushed)."""
    if len(args) != 3:
        out("usage: test-done RUNNER MAP SHA < json")
        return 2
    runner, m, sha = args
    c = tclaim_read(S, m, sha)
    if not c or c.get("runner") != runner:
        out("no claim of %s on that test" % runner)
        return 1
    try:
        d = json.loads(sys.stdin.read())
    except Exception as e:
        out("bad json: %s" % e)
        return 2
    P = os.path.join(S, "pull")
    os.makedirs(P, exist_ok=True)
    for key, f in (("phase3", "remote_phase3.tsv"), ("trouble", "remote_trouble.tsv"), ("headless", "remote_headless.tsv")):
        for row in d.get(key, []):
            if key != "headless" and (str(row[0]), str(row[1])) != (m, sha):
                continue
            A.append_line(os.path.join(P, f), [str(x) for x in row] + ([runner.rsplit("-t", 1)[0]] if key != "headless" else []))      # the host name is the last column
    c.update(done=1, runner=runner, beat=int(time.time()))
    A.write_text(os.path.join(S, "tclaims", tkey(m, sha) + ".json"), json.dumps(c))
    A.append_line(os.path.join(S, "test.pushed"), [m, sha, "remote:" + runner, A.utc()])
    event(S, "TEST-DONE %s by %s" % (m, runner))
    return 0


def c_wants_test(S, args, out):
    """wants-test : exit 0 when test-claim would find a test (nothing is claimed)"""
    known = tests_known(S)
    now = int(time.time())
    pushed = {(r[0], r[1]): r for r in A.read_tsv(os.path.join(S, "test.pushed"), 3, False)}
    for m, r in A.current_paks(S).items():
        if (m, r["sha256"]) in known or not os.path.isfile(r["pak"]):
            continue
        c = tclaim_read(S, m, r["sha256"]) or {}
        if (c.get("runner") and now - c.get("beat", 0) <= TCLAIM_S and not c.get("done")) or c.get("fails", 0) >= REMOTE_FAILS_MAX:
            continue
        if rclaim_live(S, m, r["sha256"]):
            continue
        pr = pushed.get((m, r["sha256"]))
        if pr and (pr[2].startswith("remote:") or (pr[2] == "pushed" and (len(pr) < 4 or now - A.parse_utc(pr[3]) < PUSHED_WAIT_S))):
            continue
        return 0
    return 1


P3_COLS = ["prio", "map", "kind", "sha256", "state", "runner", "since", "beat", "tries", "note"]
P3_KINDS = ("look", "drop", "walk")
P3_COOL_S = int(os.environ.get("AUTO_P3_COOL_S", "900"))
P3_SKIP_RETRY_S = int(os.environ.get("AUTO_P3_SKIP_RETRY_S", "1800"))


def published_maps(S):
    import unpublished
    pub = unpublished.public(S)      # the release's own asset list; the archive only until it was fetched once
    if pub: return set(pub)
    pubdir = os.environ.get("AUTO_PUBLISHED_DIR", os.path.normpath(os.path.join(S, "..", "..", "..", "..", "maps59", "linux")))
    try:
        return {re.sub(r"(-Recovered)?-LinuxNoEditor\.pak$", "", f) for f in os.listdir(pubdir)}
    except OSError:
        return set()


def released(S, m, sha):
    """True when the map's ready record is ready for exactly this pak: nothing left to prepare"""
    import unpublished
    if unpublished.pulled(unpublished.rd(os.path.join(S, "..", "claims", m, "hold"))): return False      # a PULL hold beats a record that still says ready
    p = os.path.join(os.environ.get("AUTO_READY_DIR", os.path.normpath(os.path.join(S, "..", "..", "ready"))), m + ".json")
    try:
        t = open(p).read()
        return json.loads(t).get("status") == "ready" and sha in t
    except (OSError, ValueError):
        return False


def p3_load(S):
    return A.table(os.path.join(S, "p3prep.tsv"), P3_COLS, 5)


def p3_save(S, rows):
    A.write_tsv(os.path.join(S, "p3prep.tsv"), [[r[c] for c in P3_COLS] for r in rows])


P3_NOPAK_LOGGED = set()


def p3_fill(S, rows):
    """phase 3 preparation: every map on phase3.list that is NOT in build.queue (any state) gets one look, one drop and one walk job for its CURRENT pak; unpublished maps first.
    A queued row whose map left phase3.list, went into build.queue or has a new pak is dropped; running and finished rows stay."""
    cur = A.current_paks(S)
    p3 = [r[0] for r in A.read_tsv(os.path.join(S, "phase3.list"), 4, False)]
    first = {r[0] for r in A.read_tsv(os.path.join(S, "p3first.list"), 1, False)}
    inq = {r["map"] for r in load(S) if not (r["state"] == "blocked" and r["map"] in first)}        # a held map (blocked row) gets no job, unless a reviewer named it in p3first.list
    pub = published_maps(S)
    want = {m for m in p3 if m not in inq and m in cur and not released(S, m, cur[m]["sha256"])}
    for m in sorted(first):                                                          # every map on p3first.list whose current pak has no row gets rows, whatever the build queue or phase3.list say; a listed map without a current pak is logged once
        if m in cur:
            want.add(m)
        elif m not in P3_NOPAK_LOGGED:
            P3_NOPAK_LOGGED.add(m); event(S, "P3-FIRST-NOROW %s: on p3first.list but no current pak in test.queue, no rows" % m)
    rows = [r for r in rows if r["state"] != "queued" or r["note"].startswith("forced:") and r["map"] in cur and r["sha256"] == cur[r["map"]]["sha256"] or (r["map"] in want and r["sha256"] == cur[r["map"]]["sha256"])]
    have = {(r["map"], r["kind"], r["sha256"]) for r in rows}
    for m in p3 + sorted(m for m in want if m not in p3):
        if m not in want:
            continue
        for k in P3_KINDS:
            if (m, k, cur[m]["sha256"]) not in have:
                rows.append({"prio": "1" if m in pub else "0", "map": m, "kind": k, "sha256": cur[m]["sha256"], "state": "queued", "runner": "", "since": "", "beat": "", "tries": "0", "note": ""})
    try:                                                                             # a look that loaded and is newer than the current pak settles the look row at once (found in a results.tsv of any host)
        import p3stats
        fl = p3stats.found_looks(S, cur)
        for r in rows:
            if r["state"] == "queued" and r["kind"] == "look" and r["map"] in fl and r["sha256"] == cur[r["map"]]["sha256"]:
                r.update(state="done", runner="found", beat=str(int(time.time())), note="look found: %s at %s" % (fl[r["map"]][1], fl[r["map"]][0]))
    except Exception:                                                                # no local host file or no results files: the rows stay queued
        pass
    fdir = os.environ.get("AUTO_FLOORDIR", os.path.normpath(os.path.join(S, "..", "..")))
    for r in rows:                                                                   # a row blocked for "no point list" is queued again by itself when a floor check table for the map appears (newer than the block)
        if r["state"] == "blocked" and r["note"].startswith("blocked: no point list"):
            try:
                ft = os.path.join(fdir, r["map"] + "_floorcheck.tsv")
                if os.path.getsize(ft) > 0 and os.path.getmtime(ft) >= num(r["beat"], 1e12):
                    r.update(state="queued", runner="", tries="0", beat="", note="requeued: a floor check table exists now")
            except OSError:
                pass
    now = int(time.time())
    for r in rows:                                                                   # skipped for a reason (no picture yet, the worker has the map, no spec ...): looked at again after P3_SKIP_RETRY_S
        if r["state"] == "skipped" and now - int(num(r["beat"], 0)) >= P3_SKIP_RETRY_S:
            r.update(state="queued", tries="0", note="retry after skip: " + r["note"][:150])
    for r in rows:                                                                   # a vanished runner: the job goes back (3 tries, then failed)
        if r["state"] == "running" and now - int(num(r["beat"], 0)) > TCLAIM_S:
            r.update(state="queued" if int(num(r["tries"], 0)) < 3 else "failed", runner="", note="runner %s vanished" % r["runner"])
            event(S, "P3-VANISHED %s %s: %s" % (r["map"], r["kind"], r["state"]))
    return rows


# a map with claims/<Map>/hold (an open cause) is not claimed by the phase 3 lanes: unless a reviewer ordered it (p3first.list, p3-first --add) or the hold only says it WAITS for these checks.
# P3_HOLD_WAIT_WORDS (regex, case-insensitive) is the list of words that count as "waits for checks"; the default covers the wordings of the 2026-12-26 holds.
P3_HOLD_WAIT_WORDS = os.environ.get("P3_HOLD_WAIT_WORDS") or r"waits? for (its |the |these )?checks|waiting for (its |the )?checks|first build|release only by hand after the test"
# these wordings wait for a NEW pak: they count only when the current pak is newer than the hold file, or its checksum is not one the hold names (the bad old pak is not tested again)
P3_HOLD_NEWPAK_WORDS = os.environ.get("P3_HOLD_NEWPAK_WORDS") or r"after a (repaired|rebuilt|new) pak|new checksum"


def hold_open(S, m, first, sha="", pak=""):
    """the text of the hold of map m when it is an open cause for the phase 3 lanes (None: no hold, ordered by a reviewer, the hold waits for checks, or it waits for a new pak and the current pak is newer)"""
    hp = os.path.join(os.path.dirname(S.rstrip("/")), "claims", m, "hold")
    try:
        t = open(hp, errors="replace").read().strip()
    except OSError:
        return None
    if not t or m in first or re.search(P3_HOLD_WAIT_WORDS, t, re.I):
        return None
    if re.search(P3_HOLD_NEWPAK_WORDS, t, re.I):
        named = re.findall(r"\b[0-9a-f]{12}\b", t)
        if named and sha and sha[:12] not in named:
            return None                                              # a pak with another checksum than the ones the hold names
        try:
            if not named and pak and os.path.getmtime(pak) > os.path.getmtime(hp):
                return None                                          # the pak is newer than the hold
        except OSError:
            pass
        if named and sha and sha[:12] in named:
            return t
    return t


def c_p3_claim(S, args, out):
    """p3-claim RUNNER KINDS(comma list) [--all-kinds] : the next phase 3 preparation job of one of these kinds (unpublished maps first, then phase3.list order, look before drop before walk).
    Prints map, kind, pak, sha256.  Exit 1 = none.
    --all-kinds: the same map's other queued rows of these kinds (same pak) are claimed with it, for ONE client start that does looks, drops and walks together; the kind column then lists them
    comma separated (look,drop,walk order); p3-done / p3-beat stay one call per kind."""
    allk = "--all-kinds" in args; args = [a for a in args if a != "--all-kinds"]
    if len(args) != 2:
        out("usage: p3-claim RUNNER look,drop,walk [--all-kinds]")
        return 2
    runner, kinds = args[0], [k for k in args[1].split(",") if k in P3_KINDS]
    cur = A.current_paks(S)
    rows = p3_fill(S, p3_load(S))
    order = {m: i for i, m in enumerate(r[0] for r in A.read_tsv(os.path.join(S, "phase3.list"), 4, False))}
    first = {m: i for i, m in enumerate(r[0] for r in A.read_tsv(os.path.join(S, "p3first.list"), 1, False))}   # p3-first: before everything else
    host = runner.rsplit("-", 1)[0]
    looks = "look" in kinds                                          # a host that can do looks: repeats of another host's finding first, then looks, drops and walks only when no look waits
    cool = lambda r: r["note"].startswith("cool:") and time.time() - num(r["beat"], 0) < P3_COOL_S      # a job that just failed without a client start waits before anybody claims it again
    held = {m: hold_open(S, m, first, r["sha256"], cur[m]["pak"] if m in cur else "") for m, r in {r["map"]: r for r in rows if r["state"] == "queued"}.items()}
    seen_p = os.path.join(S, "p3holdskip.seen"); seen = set(open(seen_p).read().split("\n")) if os.path.exists(seen_p) else set()
    for m, t in sorted(held.items()):                                # printed once per map and hold text
        key = "%s %s" % (m, hashlib.sha1(t.encode()).hexdigest()[:10]) if t else None
        if key and key not in seen:
            event(S, "P3-HOLD-SKIP %s: %s" % (m, t[:160])); seen.add(key); open(seen_p, "a").write(key + "\n")
    cand = sorted((r for r in rows if r["state"] == "queued" and r["kind"] in kinds and r["map"] in cur and not held.get(r["map"]) and "not-on:%s " % host not in r["note"] + " " and not cool(r)),
                  key=lambda r: (looks and "not-on:" not in r["note"], first.get(r["map"], 9999),            # repeats of another host's finding, then the maps of p3first.list in ITS order (all their kinds), only then the look-before-drop-before-walk preference
                                 looks and "not-on:" not in r["note"] and r["kind"] != "look", r["prio"], r["kind"] == "walk", order.get(r["map"], 9999), P3_KINDS.index(r["kind"])))
    if not cand:
        p3_save(S, rows)
        return 1
    r = cand[0]
    take = [r] + ([x for x in cand[1:] if x["map"] == r["map"] and x["sha256"] == r["sha256"]] if allk else [])
    take.sort(key=lambda x: P3_KINDS.index(x["kind"]))
    for x in take:
        x.update(state="running", runner=runner, since=A.utc(), beat=str(int(time.time())), tries=str(int(num(x["tries"], 0)) + 1))
    p3_save(S, rows)
    ks = ",".join(x["kind"] for x in take)
    event(S, "P3-CLAIM %s %s by %s" % (r["map"], ks, runner))
    out("\t".join([r["map"], ks, cur[r["map"]]["pak"], r["sha256"]]))
    return 0


def c_p3_beat(S, args, out):
    rows = p3_load(S)
    for r in rows:
        if len(args) == 3 and (r["map"], r["kind"], r["runner"], r["state"]) == (args[1], args[2], args[0], "running"):
            r["beat"] = str(int(time.time()))
            p3_save(S, rows)
            return 0
    return 1


def c_p3_done(S, args, out):
    """p3-done RUNNER MAP KIND RC [NOTE...] : rc 0 = done, else the job goes back once (infrastructure) and then stays failed"""
    rows = p3_load(S)
    for r in rows:
        if len(args) >= 4 and (r["map"], r["kind"], r["runner"], r["state"]) == (args[1], args[2], args[0], "running"):
            ok = args[3] == "0"
            if args[3] == "78":                                                       # skipped: nothing to run for this map (the note says why); not a failure, not retried for this pak
                r.update(state="skipped", runner="", beat=str(int(time.time())), note=(" ".join(args[4:]) or "skipped")[:200])
            elif args[3] == "76":                                                     # a finding on a lent client slot: another host runs the job again before it counts
                r.update(state="queued", runner="", tries="0", note=("not-on:%s %s" % (args[0].rsplit("-", 1)[0], " ".join(args[4:])))[:200])
            elif args[3] == "74":                                                     # done, with a finding (a walk with falls, dead pawns or steps not judged): the row is finished, the note says so
                r.update(state="done", runner=r["runner"], note=("FINDING: " + " ".join(args[4:]))[:200]); ok = False
            elif args[3] == "77":                                                     # no point list yet (no floor check output for the map): the row is BLOCKED (no retry, no claim) until a floor check table exists
                r.update(state="blocked", runner="", tries=str(max(0, int(num(r["tries"], 1)) - 1)), beat=str(int(time.time())), note="blocked: no point list (no floor check table) until it exists; p3-requeue --state blocked --note-contains 'no point list' --maps MAP")   # no retry, no claim: it does not use up lane claims
            elif args[3] == "79":                                                     # later (a slot or client limit): back in the queue, the try is not counted
                note = (" ".join(args[4:]) or "later")[:200]
                if note.startswith("fast failure"):                                   # failed without a client start (a command list too long, a missing input): not claimed again for P3_COOL_S, by any host
                    r.update(state="queued", runner="", tries=str(max(0, int(num(r["tries"], 1)) - 1)), beat=str(int(time.time())), note="cool: " + note[:190])
                else:
                    r.update(state="queued", runner="", tries=str(max(0, int(num(r["tries"], 1)) - 1)), note=note)
            else:
                r.update(state="done" if ok else ("queued" if int(num(r["tries"], 0)) < 2 else "failed"), runner=r["runner"] if ok else "", note=(" ".join(args[4:]) or "ok")[:200])
            p3_save(S, rows)
            lab = {"74": "FINDING", "0": "DONE", "78": "HANDED-TO-LOOP" if r["kind"] == "look" or "requested" in r["note"] else "SKIPPED", "79": "LATER", "77": "BLOCKED-NO-POINT-LIST", "76": "REPEAT-ELSEWHERE"}.get(args[3], "FAIL")          # 78 'look requested' is no failure: the picture loop takes it
            event(S, "P3-%s %s %s by %s" % (lab, r["map"], r["kind"], args[0]))
            return 0
    return 1


def c_event(S, args, out):
    """event TEXT... : one line in the event log (a lane that stops itself says why)"""
    event(S, " ".join(args)[:300])
    return 0


def c_p3_first(S, args, out):
    """p3-first [--add] MAP ... : these maps, in this order, come before every other phase 3 job (also with a later pak); replaces the list.  "none" empties it, no argument shows it."""
    p = os.path.join(S, "p3first.list")
    if args and args[0] in ("-h", "--help"):                                           # help only prints help, it never writes the list (2026-12-26: '--help' became the whole list)
        out("usage: p3-first [--add] [--force] MAP ... | none | (no argument: show).  A name that starts with '-' or has no current pak in test.queue is refused (--force: the pak check is skipped).")
        return 0
    force = "--force" in args; args = [x for x in args if x != "--force"]
    names = args[1:] if args and args[0] == "--add" else ([] if args == ["none"] else args)
    bad = [m for m in names if m.startswith("-")]
    if bad:
        out("refused: %s starts with '-' (not a map name); the list is unchanged" % " ".join(bad)); return 2
    if not force and names:
        cur_ = A.current_paks(S); nop = [m for m in names if m not in cur_]
        if nop:
            out("refused: no current pak in test.queue for %s; the list is unchanged (--force skips the check)" % " ".join(nop)); return 2
    if args and args[0] == "--add":                                                  # --add MAP ... : these maps go to the END of the list (kept order, no duplicates); a reviewer's way to order a job
        cur = [r[0] for r in A.read_tsv(p, 1, False)]
        A.write_tsv(p, [[m] for m in cur + [m for m in args[1:] if m not in cur]])
    elif args:
        A.write_tsv(p, [] if args == ["none"] else [[m] for m in args])
    out(" ".join(r[0] for r in A.read_tsv(p, 1, False)) or "(empty)")
    return 0


def c_p3_add(S, args, out):
    """p3-add KINDS(comma list) MAP ... [--note TEXT] : phase 3 rows for the CURRENT pak of these maps although p3_fill makes none (released maps, maps on the 'nothing to test' list): a queued row with the note "forced: TEXT" that p3_fill keeps
    while the pak stays the current one.  A kind that already has a row for this pak (any state) is left alone.  Order them with p3-first --add."""
    note = ""
    if args and args[0] in ("-h", "--help"):
        out("usage: p3-add look,drop,walk MAP ... [--note TEXT]"); return 0
    if "--note" in args:
        i = args.index("--note"); note = " ".join(args[i + 1:]); args = args[:i]
    if any(x.startswith("-") for x in args):
        out("refused: a name starts with '-': %s" % " ".join(x for x in args if x.startswith("-"))); return 2
    if len(args) < 2:
        out("usage: p3-add look,drop,walk MAP ... [--note TEXT]")
        return 2
    kinds = [k for k in args[0].split(",") if k in P3_KINDS]; cur = A.current_paks(S)
    rows = p3_fill(S, p3_load(S)); n = 0
    have = {(r["map"], r["kind"], r["sha256"]) for r in rows}
    for m in args[1:]:
        if m not in cur:
            out("%s: no current pak in test.queue" % m); continue
        for k in kinds:
            if (m, k, cur[m]["sha256"]) in have:
                continue
            rows.append({"prio": "0", "map": m, "kind": k, "sha256": cur[m]["sha256"], "state": "queued", "runner": "", "since": "", "beat": "", "tries": "0", "note": ("forced: " + note).strip()[:200]}); n += 1
    p3_save(S, rows)
    out("%d rows added" % n)
    return 0


def c_p3_rm(S, args, out):
    """p3-rm MAP [KINDS(comma list)] [--first] : the phase 3 rows of this map's CURRENT pak that wait (queued or skipped) get the state "removed": nobody claims them and p3_fill makes no new ones for this pak
    (a pak that is not going to be released).  Default kinds: all.  A running row is left alone and named (let it end, or p3-requeue it later).  --first also takes the map off p3first.list.  "removed" rows can be
    brought back with p3-requeue --state removed --any --maps MAP."""
    first = "--first" in args; args = [a for a in args if a != "--first"]
    if not args or args[0] in ("-h", "--help") or args[0].startswith("-"):
        out("usage: p3-rm MAP [look,drop,walk] [--first]"); return 2
    m = args[0]; kinds = [k for k in (args[1].split(",") if len(args) > 1 else P3_KINDS) if k in P3_KINDS]; cur = A.current_paks(S)
    if m not in cur:
        out("%s: no current pak in test.queue" % m); return 1
    rows = p3_fill(S, p3_load(S)); n = 0; busy = []
    for r in rows:
        if r["map"] != m or r["kind"] not in kinds or r["sha256"] != cur[m]["sha256"]:
            continue
        if r["state"] == "running": busy.append(r["kind"])
        elif r["state"] in ("queued", "skipped"):
            r.update(state="removed", runner="", beat="", note=("removed (was %s) %s" % (r["state"], r["note"]))[:200]); n += 1
    p3_save(S, rows)
    if first:
        fl = [x[0] for x in A.read_tsv(os.path.join(S, "p3first.list"), 1, False)]
        if m in fl:
            A.write_tsv(os.path.join(S, "p3first.list"), [[x] for x in fl if x != m])
    out("%d rows removed%s" % (n, ("; running, left alone: " + ",".join(busy)) if busy else ""))
    event(S, "P3-RM %s %s: %d rows" % (m, ",".join(kinds), n))
    return 0


def c_p3_requeue(S, args, out):
    """p3-requeue [--maps A,B] [--note-contains TEXT] [--state failed] : rows of that state (default failed) whose note contains TEXT (default "skipped") go back to queued with 0 tries.
    This clears the false FAIL rows that an older p3lane.sh recorded for exit 78 (skipped): note starts with "skipped"."""
    maps = (opt(args, "--maps", "") or "").split(",") if "--maps" in args else None
    txt = "" if "--any" in args else opt(args, "--note-contains", "skipped")      # --any: every row of that state (e.g. --state done --maps FR-X: a fresh look)
    st = opt(args, "--state", "failed")
    rows = p3_load(S)
    n = 0
    for r in rows:
        if r["state"] == st and txt in r["note"] and (maps is None or r["map"] in maps):
            r.update(state="queued", runner="", tries="0", beat="", note="requeued (was %s: %s)" % (st, r["note"][:120]))
            n += 1
    p3_save(S, rows)
    out("%d rows back in the queue" % n)
    return 0


def c_wants_p3(S, args, out):
    """wants-p3 KINDS : exit 0 when p3-claim would find a job (nothing is claimed)"""
    kinds = [k for k in (args[0] if args else "").split(",") if k in P3_KINDS]
    rows = p3_fill(S, p3_load(S))
    return 0 if any(r["state"] == "queued" and r["kind"] in kinds for r in rows) else 1


def c_wants(S, args, out):
    return 0 if candidates(load(S), args[0]) else 1


def c_list(S, args, out):
    rows = load(S)
    if "--json" in args:
        out(json.dumps(rows))
        return 0
    for r in sorted(rows, key=lambda r: (r["state"] != "running", num(r["prio"]), r["added"])):
        out("%-8s %-4s %-6s %-34s home=%-6s min=%sGB tries=%s %s %s" % (r["state"], r["prio"], r["type"], r["map"], r["home"], r["mingb"], r["tries"],
            ("lane=%s since %s" % (r["lane"], r["since"])) if r["state"] == "running" else r["reason"], ("[blocked: %s]" % r["note"]) if r["state"] == "blocked" else r["note"]))
    out("%d rows: %d queued, %d running, %d blocked" % (len(rows), *[sum(1 for r in rows if r["state"] == s) for s in ("queued", "running", "blocked")]))
    return 0


COMMANDS = {"add": c_add, "claim": c_claim, "done": c_done, "requeue-class": c_requeue, "release-stale": c_release, "heartbeat": c_heartbeat,
            "not-on": c_not_on, "lane-end": c_lane_end, "lane-why": c_lane_why, "p3-claim": c_p3_claim, "p3-beat": c_p3_beat, "p3-done": c_p3_done, "p3-first": c_p3_first, "p3-add": c_p3_add, "p3-rm": c_p3_rm, "event": c_event, "p3-requeue": c_p3_requeue, "wants-p3": c_wants_p3, "test-claim": c_test_claim, "testq-compare": c_testq_compare, "testq-hash": c_testq_hash, "test-beat": c_test_beat, "test-done": c_test_done, "test-fail": c_test_fail, "wants-test": c_wants_test, "required": c_required, "req-sums": c_req_sums, "scale": c_scale, "host-report": c_host_report, "alert": c_alert, "alert-clear": c_alert_clear, "block": c_block, "unblock": c_unblock, "rm": c_rm, "wants": c_wants, "list": c_list}


def main(argv):
    a = list(argv)
    S = A.state_dir(opt(a, "--state"))
    return run(S, a)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
