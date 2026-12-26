#!/usr/bin/env python3
"""mem_gate.py -- memory gate for every container start of this host (called through mem_gate.sh).

Rule: before EVERY start of one of our containers, the sum of the expected peaks of all our containers that run or are about to start, plus the new one, must be at most
MemTotal minus 8 GB, and MemAvailable must hold the new peak as well (foreign memory is only seen as that total).  Only containers whose names match MEMGATE_NAME_RX
(default ^ut4) are looked at or printed.

  reserve --mb CAP --step STEP [--size SIZE] [--name CONTAINER] [--job JOB] [--kind step|job] [--pid P] [--wait SECS] [--prio high]
      --prio high (bot matches, anything that must not queue behind a bake): the start does not stand back for older waiters, it only needs the memory to fit now
      Backfill: after MEMGATE_BACKFILL_S (600) an older waiter that cannot fit lets smaller starts pass (not once it would fit without them).  A waiter older than MEMGATE_ALERT_S (900) writes ALERT (file, event, status).
      Services (names MEMGATE_SERVICE_RX, default ^ut4[a-z]-: ut4t-hubf, ut4p-api...) without a reservation count their measured use + MEMGATE_SERVICE_MARGIN_MB (512), never above the cap.
      prints the reservation id; rc 0 = go, 3 = refused (no cap given), 4 = waited too long, 5 = can never fit on this host.
      The decision and the reservation are made under one lock per host, so two starts cannot both see the same free memory.  The reservation belongs to a process (--pid,
      default: the caller's parent) and is dropped as soon as that process is gone; once the container named by --name is visible it is counted by its own entry only.
  release ID            drop a reservation (also done by the death of its process)
  run --mb CAP --step STEP [--name CONTAINER] [--job JOB] -- CMD...
      THE entry point for hand probes, voice runs and anything else that starts a container: reserve (wait if there is no room), run CMD, release.  Example:
      mem_gate.sh run --mb 12288 --step client --name ut4view-hand-1 -- docker run --rm --name ut4view-hand-1 --memory 12g IMAGE ...
  record --step S --size Z --peak MB   a measured peak (written by the steps themselves)
  peak --step S --size Z --cap MB      the expected peak used for the sum
  status                 who holds how much
Containers of ours that run WITHOUT a reservation (old frozen jobs, clients, hand starts) are counted with their cap, or with the measured peak recorded for their step name
(the name without -w<id>) when peaks.tsv has one; without a cap they count MEMGATE_UNCAPPED_MB.  They are seen through docker ps / docker inspect, names matching MEMGATE_NAME_RX only.
Expected peak = the cap, or, when peaks.tsv has measured values for this step and size: max measured * 1.5 with fewer than 3 values, * 1.15 with 3 or more, never above the cap.
A job (--kind job) reserves for its whole run; the steps of that job (--job JOB) take over that reservation: a job counts max(its own reservation, the sum of its steps).
Per STEP, not per job: the lanes hold nothing between the steps of a job.  Fairness: waiters queue by age (a ticket in <dir>/wait); a start that would fit still stands back for an older
waiter, so a bake is not starved by small steps.  A wait is no failure: the caller uses no try and the step is not timed while it waits at the gate.
Environment: MEMGATE_DIR (state, default /tmp/ut4-memgate), MEMGATE_RESERVE_MB (8192), MEMGATE_AVAIL_MARGIN_MB (0), MEMGATE_POLL_S (10), MEMGATE_MAX_WAIT_S (21600),
MEMGATE_UNCAPPED_MB (16384, a running container of ours without a cap), MEMGATE_PENDING_S (600), MEMGATE_NAME_RX, and for tests MEMGATE_FAKE_TOTAL_MB / MEMGATE_FAKE_AVAIL_MB / MEMGATE_FAKE_DOCKER."""
import fcntl, json, os, re, subprocess, sys, time

D = os.environ.get("MEMGATE_DIR", "/tmp/ut4-memgate")
RESERVE = int(os.environ.get("MEMGATE_RESERVE_MB", "8192")); MARGIN = int(os.environ.get("MEMGATE_AVAIL_MARGIN_MB", "0"))
POLL = float(os.environ.get("MEMGATE_POLL_S", "10")); MAXWAIT = float(os.environ.get("MEMGATE_MAX_WAIT_S", "21600"))
PENDING_S = float(os.environ.get("MEMGATE_PENDING_S", "600"))
UNCAPPED = int(os.environ.get("MEMGATE_UNCAPPED_MB", "16384")); NAME_RX = re.compile(os.environ.get("MEMGATE_NAME_RX", "^ut4"))
BACKFILL_S = float(os.environ.get("MEMGATE_BACKFILL_S", "600")); ALERT_S = float(os.environ.get("MEMGATE_ALERT_S", "900"))          # an older waiter that cannot fit lets smaller ones pass after BACKFILL_S; a waiter older than ALERT_S is an ALERT
SERVICE_RX = re.compile(os.environ.get("MEMGATE_SERVICE_RX", "^ut4[a-z]-")); SERVICE_MARGIN = int(os.environ.get("MEMGATE_SERVICE_MARGIN_MB", "512"))          # long-running services (ut4t-hubf, ut4p-api, ut4p-mongo): measured use + margin, not the cap

def now(): return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
def event(msg):
    os.makedirs(D, exist_ok=True)
    line = "%s MEMGATE %s" % (now(), msg)
    try: open(os.path.join(D, "events.log"), "a").write(line + "\n")
    except OSError: pass
    print(line, file=sys.stderr)

def meminfo(key):
    for l in open("/proc/meminfo"):
        if l.startswith(key + ":"): return int(l.split()[1]) // 1024
    raise RuntimeError("no " + key)
def total_mb(): return int(os.environ["MEMGATE_FAKE_TOTAL_MB"]) if "MEMGATE_FAKE_TOTAL_MB" in os.environ else meminfo("MemTotal")
def avail_mb(): return int(os.environ["MEMGATE_FAKE_AVAIL_MB"]) if "MEMGATE_FAKE_AVAIL_MB" in os.environ else meminfo("MemAvailable")

def ours():
    """{container name: cap in MB (0 = none)} of OUR running containers; nothing else is looked at"""
    fake = os.environ.get("MEMGATE_FAKE_DOCKER")
    if fake:          # tests: a file with "name cap_mb" lines
        out = {}
        for l in open(fake).read().splitlines():
            p = l.split()
            if len(p) == 2 and NAME_RX.search(p[0]): out[p[0]] = int(p[1])
        return out
    try: names = subprocess.run(["docker", "ps", "--format", "{{.Names}}"], capture_output=True, text=True, timeout=30).stdout.split()
    except Exception: return {}
    names = [n for n in names if NAME_RX.search(n)]; out = {}
    for n in names:
        try: mem = int(subprocess.run(["docker", "inspect", "-f", "{{.HostConfig.Memory}}", n], capture_output=True, text=True, timeout=30).stdout.strip() or 0)
        except Exception: mem = 0
        out[n] = mem // 1048576
    return out

def alive(pid):
    try: os.kill(int(pid), 0); return True
    except (OSError, ValueError): return False

class Lock:
    def __enter__(self):
        os.makedirs(os.path.join(D, "res"), exist_ok=True); self.f = open(os.path.join(D, "lock"), "w"); fcntl.flock(self.f, fcntl.LOCK_EX); return self      # released by the OS when the process dies
    def __exit__(self, *a): fcntl.flock(self.f, fcntl.LOCK_UN); self.f.close()

def entries():
    out = []
    for f in sorted(os.listdir(os.path.join(D, "res"))):
        p = os.path.join(D, "res", f)
        try: e = json.load(open(p))
        except (OSError, ValueError): continue
        if not alive(e.get("pid", 0)):
            try: os.remove(p)
            except OSError: pass
            continue
        e["id"] = f; out.append(e)
    return out

def usage():
    """{container name: memory in use now, MB} of our long-running services only (docker stats); tests: MEMGATE_FAKE_USAGE = file with "name mb" lines"""
    fake = os.environ.get("MEMGATE_FAKE_USAGE")
    if fake:
        try: return {l.split()[0]: int(l.split()[1]) for l in open(fake).read().splitlines() if len(l.split()) == 2}
        except OSError: return {}
    try: out = subprocess.run(["docker", "stats", "--no-stream", "--format", "{{.Name}} {{.MemUsage}}"], capture_output=True, text=True, timeout=60).stdout.splitlines()
    except Exception: return {}
    u = {}
    for l in out:
        m = re.match(r"(\S+) ([0-9.]+)\s*([KMGT]i?B)", l)
        if m: u[m.group(1)] = int(float(m.group(2)) * {"KB": 1 / 1024, "KiB": 1 / 1024, "MB": 1, "MiB": 1, "GB": 1024, "GiB": 1024, "TB": 1048576, "TiB": 1048576}[m.group(3)])
    return u
def peaks():
    t = {}
    try:
        for l in open(os.path.join(D, "peaks.tsv")).read().splitlines():
            p = l.split("\t")
            if len(p) >= 3 and p[2].isdigit(): t.setdefault((p[0], p[1]), []).append(int(p[2]))
    except OSError: pass
    return t
def expected(step, size, cap):
    v = peaks().get((step, size or "-"), [])
    if not v: return cap
    return min(cap, int(round(max(v) * (1.15 if len(v) >= 3 else 1.5))))

def holders(extra=None):
    """-> (sum of expected peaks of ours, list of (label, mb)).  A job counts max(its own reservation, the sum of its steps)."""
    run = ours(); es = entries(); groups = {}; lines = []; solo = 0; named = set(); keep = []
    for e in es:
        # a reservation with a container name is "pending" until that container is seen; once it was seen and is gone again (or it never showed up within PENDING_S: the
        # start failed), the reservation is dropped, even though the starter process (a long-lived shell) is still alive
        if e.get("name"):
            if e["name"] in run and not e.get("seen"):
                e["seen"] = True
                try: json.dump({k: v for k, v in e.items() if k != "id"}, open(os.path.join(D, "res", e["id"]), "w"))
                except OSError: pass
            if (e.get("seen") and e["name"] not in run) or (not e.get("seen") and time.time() - e.get("t", 0) > PENDING_S):
                try: os.remove(os.path.join(D, "res", e["id"]))
                except OSError: pass
                continue
            named.add(e["name"])
        keep.append(e)
    items = keep + ([extra] if extra else [])
    for e in items:
        j = e.get("job") or ""
        if j:
            g = groups.setdefault(j, {"job": 0, "steps": 0}); g["job" if e.get("kind") == "job" else "steps"] += e["mb"]
        else: solo += e["mb"]
        if e is not extra: lines.append(("%s%s" % (e.get("label", "?"), "/" + e["name"] if e.get("name") else ""), e["mb"]))
    svc = usage() if any(SERVICE_RX.search(n) and n not in named for n in run) else {}
    for n, cap in run.items():
        if n in named: continue                      # counted by its entry
        mb = expected(re.sub(r"-w\d+$", "", n), "", cap) if cap > 0 else UNCAPPED      # WITHOUT a reservation (old frozen jobs, hand starts): its cap, or the measured peak recorded for its step name
        if SERVICE_RX.search(n) and n in svc and cap > 0:          # a long-running service: what it uses now (or its recorded peak, the larger) plus a margin, never above its cap
            mb = min(cap, max(svc[n], max(peaks().get((re.sub(r"-w\d+$", "", n), "-"), [0]))) + SERVICE_MARGIN); lines.append((n + " (service, measured + margin)", mb)); solo += mb; continue
        solo += mb; lines.append((n + (" (no reservation)" if cap > 0 else " (no cap, no reservation)"), mb))
    return solo + sum(max(g["job"], g["steps"]) for g in groups.values()), lines

def tickets():
    """the live waiters, oldest first: [(id, label, mb)]  (a waiter whose process is gone is dropped)"""
    d = os.path.join(D, "wait"); out = []
    try: names = sorted(os.listdir(d))
    except OSError: return out
    for f in names:
        p = os.path.join(d, f)
        try: e = json.load(open(p))
        except (OSError, ValueError): continue
        if not alive(e.get("pid", 0)):
            try: os.remove(p)
            except OSError: pass
            continue
        out.append((f, e.get("label", "?"), e.get("mb", 0), e.get("t", 0)))
    return out

def decide(req, rid=None):
    used, lines = holders(req); limit = total_mb() - RESERVE; av = avail_mb()
    ok = used <= limit and av >= req["mb"] + MARGIN
    if ok and rid:                                   # whoever has waited longest gets the next free memory: a start that fits still stands back for an older waiter
        older = [t for t in tickets() if t[0] < rid]
        if older:
            w = older[0]; bf = sum(e["mb"] for e in entries() if e.get("bf"))
            # backfill: the oldest waiter has waited BACKFILL_S and still cannot start (long-running containers hold the memory): a smaller start that fits passes, so one big waiter does not stop the host
            # for ever.  Not once the old waiter would fit if the backfilled starts were gone: then everything drains until it goes (no starving)
            starved = used - req["mb"] - bf + w[2] <= limit and av + bf >= w[2] + MARGIN
            if time.time() - w[3] >= BACKFILL_S and not starved: req["bf"] = True; lines = lines + [("passes %s (waiting %d s, needs %d MB, cannot start)" % (w[1], time.time() - w[3], w[2]), 0)]
            else: ok = False; lines = lines + [("behind %s (waiting, needs)" % w[1], w[2])]
    return ok, used, limit, av, lines

def alert():
    """a waiter older than ALERT_S: one ALERT event per ALERT_S and the file <dir>/ALERT (removed when nobody waits that long); -> text or ''"""
    old = [t for t in tickets() if time.time() - t[3] > ALERT_S]; f = os.path.join(D, "ALERT")
    if not old:
        try: os.remove(f)
        except OSError: pass
        return ""
    txt = "ALERT %s: oldest waiter %s needs %d MB and has waited %d s (more than %d s)" % (now(), old[0][1], old[0][2], time.time() - old[0][3], ALERT_S)
    try:
        if not os.path.exists(f) or time.time() - os.path.getmtime(f) >= ALERT_S: event(txt); open(f, "w").write(txt + "\n")
    except OSError: pass
    return txt

def cmd_reserve(a, own_pid=None):
    cap = int(a.get("mb", 0) or 0)
    if cap <= 0: print("MEMGATE refused: no memory cap given for %s (a start without a cap is not allowed)" % a.get("step", "?"), file=sys.stderr); return 3, None
    mb = expected(a.get("step", "?"), a.get("size", ""), cap)
    pid = own_pid or int(a.get("pid") or os.getppid())
    if mb > total_mb() - RESERVE: event("REFUSED %s needs %d MB, this host allows %d" % (a.get("step"), mb, total_mb() - RESERVE)); return 5, None
    kind = a.get("kind", "step"); label = "%s:%s" % (a.get("job") or "-", a.get("step", "?"))
    rid = "%d.%d.%d" % (int(time.time() * 1000), pid, os.getpid())
    req = {"pid": pid, "mb": mb, "name": a.get("name", ""), "job": a.get("job", ""), "kind": kind, "label": label, "t": time.time()}
    t0 = time.time(); last = 0; maxw = float(a.get("wait") or MAXWAIT); tk = os.path.join(D, "wait", rid); settled = False
    with Lock():
        os.makedirs(os.path.join(D, "wait"), exist_ok=True); json.dump({"pid": pid, "mb": mb, "label": label, "t": req["t"]}, open(tk, "w"))      # the queue ticket: older tickets go first
    try:
      while True:
        with Lock():
            rq = dict(req); ok, used, limit, av, lines = decide(rq, None if a.get("prio") == "high" else rid); alert()
            if ok:
                json.dump(rq, open(os.path.join(D, "res", rid), "w"))
                try: os.remove(tk)                    # admitted: the reservation takes the ticket's place in one step (under the lock)
                except OSError: pass
                print(rid); return 0, rid
        if time.time() - t0 > maxw: event("TIMEOUT %s waited %d s for %d MB" % (label, time.time() - t0, mb)); return 4, None
        if last == 0 and not settled and any(str(x[0]).startswith("behind ") for x in lines):      # the older waiter is deciding right now: look again in a second before saying who holds what
            settled = True; time.sleep(min(POLL, 1.0)); continue
        if time.time() - last >= 300 or last == 0:
            event("WAIT %s needs %d MB: with it ours would hold %d of the %d MB allowed (now: %s); available %d MB" % (label, mb, used, limit, ", ".join("%s=%d" % x for x in lines) or "-", av)); last = time.time()
        time.sleep(POLL)
    finally:
        try: os.remove(tk)
        except OSError: pass

def cmd_release(rid):
    try: os.remove(os.path.join(D, "res", rid))
    except OSError: pass
    return 0

def parse(argv):
    a = {}; i = 0
    while i < len(argv):
        if argv[i] == "--": a["cmd"] = argv[i + 1:]; break
        if argv[i].startswith("--") and i + 1 < len(argv): a[argv[i][2:]] = argv[i + 1]; i += 2
        else: i += 1
    return a

def main(argv):
    if not argv: print(__doc__); return 2
    c, a = argv[0], parse(argv[1:])
    if c == "reserve": return cmd_reserve(a)[0]
    if c == "release": return cmd_release(argv[1])
    if c == "run":
        rc, rid = cmd_reserve(a, own_pid=os.getpid())
        if rc: return rc
        try: return subprocess.call(a["cmd"])
        finally: cmd_release(rid)
    if c == "record":
        os.makedirs(D, exist_ok=True); open(os.path.join(D, "peaks.tsv"), "a").write("%s\t%s\t%d\n" % (a["step"], a.get("size") or "-", int(a["peak"]))); return 0
    if c == "peak": print(expected(a["step"], a.get("size", ""), int(a["cap"]))); return 0
    if c == "status":
        with Lock():
            used, lines = holders(); print("ours hold %d of %d MB; available %d MB" % (used, total_mb() - RESERVE, avail_mb()))
            a_ = alert()
            if a_: print(a_)
            for l, mb in lines: print("  %s %d MB" % (l, mb))
        return 0
    print(__doc__); return 2

if __name__ == "__main__": sys.exit(main(sys.argv[1:]))
