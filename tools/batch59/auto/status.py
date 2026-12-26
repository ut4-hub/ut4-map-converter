#!/usr/bin/env python3
"""status.py [--state S] [--check]  - writes S/STATUS.md atomically (the watch loop runs it every 10 minutes).
Per map: phase (queued | building | testing | phase3 | trouble | blocked), state and last result; per lane: job and since when; queue lengths; maps per hour
(6 h); alerts: an idle lane while jobs wait, 2 failures in a row on a lane, disk, memory, the test runner's heartbeat older than 2 minutes, a pak push waiting,
files of the state dir unreadable.  --check: exit 1 and print STATUS-STALE when STATUS.md is older than 20 minutes (any host's watch can call it)."""
import json, os, re, shutil, subprocess, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import autolib as A
import bq
import catalog

HERE = os.path.dirname(os.path.abspath(__file__))

DISK_MIN_GB = float(os.environ.get("AUTO_DISK_MIN_GB", "40"))
MEM_MIN_GB = float(os.environ.get("AUTO_MEM_MIN_GB", "6"))
HB_MAX = 120
CPU_LOW = int(os.environ.get("AUTO_CPU_LOW", "40"))
CPU_HIGH = int(os.environ.get("AUTO_CPU_HIGH", "95"))
STALE = 20 * 60


def meminfo_gb():
    try:
        for l in open("/proc/meminfo"):
            if l.startswith("MemAvailable"):
                return int(l.split()[1]) / 1048576.0
    except OSError:
        pass
    return None


def host_section(S, q, now, alerts):
    """per host: CPU busy % (20 s samples of /proc/stat, reported by the host's watch), free RAM, lanes running / configured, tests running;
    alerts while jobs wait: the mean of the last 10 minutes (needs samples over at least 9 minutes) below LOW % or above HIGH %"""
    L = ["", "## Hosts", "", "| host | cpu busy | cpu 10 min | free RAM | lanes | tests | seen |", "|---|---|---|---|---|---|---|"]
    waiting = any(r["state"] == "queued" for r in q)
    hd = os.path.join(S, "hosts")
    for f in sorted(os.listdir(hd)) if os.path.isdir(hd) else []:
        try:
            d = json.load(open(os.path.join(hd, f)))
        except Exception:
            continue
        m10 = mean10(d.get("hist", []), now)
        age = now - d.get("seen", 0)
        L.append("| %s | %.0f %% | %s | %.1f GB | %d / %d | %d | %d s ago |" % (d["host"], d.get("cpu", 0), "%.0f %%" % m10 if m10 is not None else "-", d.get("free_gb", -1),
                 d.get("lanes_run", 0), d.get("lanes_conf", 0), d.get("tests", 0), age))
        if age > 600:
            alerts.append("host %s: no report for %d min (its watch is not running?)" % (d["host"], age / 60))
        if waiting and m10 is not None and d.get("lanes_conf", 0):
            if m10 < CPU_LOW:
                alerts.append("host %s is %.0f %% busy (10 min mean, < %d %%) while jobs wait" % (d["host"], m10, CPU_LOW))
            elif m10 > CPU_HIGH:
                alerts.append("host %s is %.0f %% busy (10 min mean, > %d %%) while jobs wait" % (d["host"], m10, CPU_HIGH))
    return L


def list_section(S, q, hist, tr, now):
    """one line per host that has a list (hostlist.tsv): done X of Y, failed Z, now building, minutes per map, expected end.
    done = the newest build of a listed map gave a new pak; failed = it gave none and the map waits in no queue.  The expected end counts this host's own rate of the last 12 hours."""
    rows = A.read_tsv(os.path.join(S, "hostlist.tsv"), 2, False)
    if not rows:
        return []
    L = ["", "## Host lists", "", "| host | list (Blitz/CTF/DM) | done | failed | blocked | now building | minutes per map | expected end |", "|---|---|---|---|---|---|---|---|"]
    st = {r["map"]: r for r in q}
    last = {}
    for h in hist:
        if h[3] != "-":
            last[h[1]] = h
    hosts = bq.lanes(S)
    for host in sorted({r[1] for r in rows}):
        ms = [r for r in rows if r[1] == host]
        since = {r[0]: A.parse_utc(r[3]) if len(r) > 3 else 0 for r in ms}
        ty = [sum(1 for r in ms if (r[2] if len(r) > 2 else r[0].split("-")[0]) == t) for t in ("Blitz", "CTF", "DM")]
        new = {m: last[m] for m in since if m in last and A.parse_utc(last[m][0]) >= since[m]}
        done = [m for m, h in new.items() if h[5] == "0"]
        failed = [m for m, h in new.items() if h[5] != "0" and m not in st]
        blocked = [m for m in since if m in st and st[m]["state"] == "blocked"]
        names = {n for n, l in hosts.items() if l.get("host") == host}
        nowb = ["%s (%s)" % (r["map"], r["lane"]) for r in q if r["state"] == "running" and r["host"] == host]
        mine = [h for h in hist if h[3] in names and h[5] == "0" and now - A.parse_utc(h[0]) <= 12 * 3600]
        mins = [int(h[6]) / 60 for h in mine if h[6].isdigit() and int(h[6]) >= 300]
        per = sum(mins) / len(mins) if mins else None
        left = len(ms) - len(done) - len(failed) - len(blocked)
        n = max(1, len(nowb))
        L.append("| %s | %d (%s) | %d of %d | %d | %d | %s | %s | %s |" % (host, len(ms), "/".join(map(str, ty)), len(done), len(ms), len(failed), len(blocked), ", ".join(nowb) or "-",
                 "%.0f (last %d maps)" % (per, len(mins)) if per else "-", A.utc(now + left * per * 60 / n) + " with %d lanes" % n if per else "-"))
    return L


def p3_section(S):
    """phase 3 preparation (p3prep.tsv) and the tests the remote runners hold (tclaims)"""
    L = ["", "## Phase 3 preparation and remote tests", ""]
    rows = A.table(os.path.join(S, "p3prep.tsv"), ["prio", "map", "kind", "sha256", "state", "runner", "since", "beat", "tries", "note"], 5)
    c = {}
    for r in rows:
        c[(r["kind"], r["state"])] = c.get((r["kind"], r["state"]), 0) + 1
    L.append("- phase 3 jobs: " + (", ".join("%s %s %d" % (k, st, n) for (k, st), n in sorted(c.items())) or "none"))
    L += ["- running: " + (", ".join("%s %s on %s" % (r["map"], r["kind"], r["runner"]) for r in rows if r["state"] == "running") or "none")]
    td = os.path.join(S, "tclaims")
    live = []
    for f in sorted(os.listdir(td)) if os.path.isdir(td) else []:
        try:
            d = json.load(open(os.path.join(td, f)))
        except Exception:
            continue
        if d.get("runner") and not d.get("done") and time.time() - d.get("beat", 0) <= bq.TCLAIM_S:
            live.append("%s on %s" % (d.get("map"), d["runner"]))
    L.append("- headless tests held by remote runners: " + (", ".join(live) or "none"))
    return L


def mean10(hist, now):
    w = [x for x in hist if now - x[0] <= 600]
    if len(w) < 3 or now - min(x[0] for x in w) < 540:
        return None
    return sum(x[1] for x in w) / len(w)


def nav_tool():
    for p in (os.environ.get("AUTO_NAVCHECK", ""), os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "..", "nav_links_check.py"),
              os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "nav_links_check.py")):
        if p and os.path.isfile(p):
            return os.path.normpath(p)
    return None


def nav_states(S, maps_list, budget_s=40):
    """map -> (full | unfinished | unknown, note) from nav_links_check.py on recovered/<Map>/<Map>.umap.  Cached in S/navcache.json by the umap's mtime and size, so the checker
    runs once per saved file; at most `budget_s` seconds of checking per call (the rest shows unknown until the next call).
    full = OK or INFO; unfinished = FAIL (links lost, or the graph was saved before it was finished); unknown = no umap, NA, or not yet checked."""
    root = os.environ.get("AUTO_RECOVERED", os.path.normpath(os.path.join(S, "..", "..", "..", "recovered")))
    cp = os.path.join(S, "navcache.json")
    try:
        cache = json.load(open(cp))
    except Exception:
        cache = {}
    tool, out, t0, dirty = nav_tool(), {}, time.time(), False
    for m in maps_list:
        u = os.path.join(root, m, m + ".umap")
        try:
            st = os.stat(u)
        except OSError:
            out[m] = ("unknown", "no umap")
            continue
        key = [int(st.st_mtime), st.st_size]
        c = cache.get(m)
        if c and c.get("key") == key:
            out[m] = (c["state"], c.get("note", ""))
            continue
        if not tool or time.time() - t0 > budget_s:
            out[m] = ("unknown", "not checked yet")
            continue
        try:
            r = subprocess.run([sys.executable, tool, u], capture_output=True, text=True, timeout=120)
            line = (r.stdout.strip().splitlines() or [""])[-1]
        except Exception as e:
            line = "NAV-LINKS-CHECK NA %s" % e
        mm = re.match(r"NAV-LINKS-CHECK (OK|INFO|FAIL|NA)\b(.*)", line)
        state = {"OK": "full", "INFO": "full", "FAIL": "unfinished"}.get(mm.group(1), "unknown") if mm else "unknown"
        cache[m] = {"key": key, "state": state, "note": (mm.group(2).strip() if mm else line)[:160]}
        out[m] = (state, cache[m]["note"])
        dirty = True
    if dirty:
        A.write_text(cp, json.dumps(cache))
    return out


def public_check(S):
    """every public Linux FR pak against the last bot verdict of exactly its checksum, by the rule of the publishing gate (publish_gate.py): a slip shows by itself"""
    f = os.path.join(S, "release", "linux.tsv")
    if not os.path.isfile(f):
        return [], []
    try:
        d = next(p for p in (os.path.join(HERE, "..", "..", ".."), os.path.join(HERE, "..")) if os.path.isfile(os.path.join(p, "publish_gate.py")))
        if d not in sys.path: sys.path.append(d)
        import publish_gate as G
        v = next(p for p in (os.path.join(S, "headless.tsv"), os.path.join(S, "..", "headless.tsv")) if os.path.isfile(p)); G.table(v)
    except Exception as e:
        return [], ["public paks are not compared with the bot verdicts: %s %s" % (type(e).__name__, str(e)[:80])]
    ok, bad = 0, []
    for l in open(f):
        c = l.rstrip("\n").split("\t"); m = re.sub(r"(-Recovered)?-LinuxNoEditor\.pak$", "", c[0])
        if len(c) < 2 or not m.startswith("FR-"): continue
        good, why = G.decide(m, c[1], v + "," + os.path.join(S, "pull", "remote_headless.tsv"), os.path.join(S, "..", "publish_exceptions.tsv"))
        if good: ok += 1
        else: bad.append("public without a passing bot verdict: %s %s: %s" % (m, c[1][:12], why[:110]))
    return ["## Public paks against their bot verdict", "", "- FR paks passing or with a written exception: %d; others: %d%s" % (ok, len(bad), " (see the alerts)" if bad else ""), ""], bad


IDLE_HOST_S = 900


def build(S, now=None):
    now = now or time.time()
    q = bq.load(S)
    cur = A.current_paks(S)
    hist = A.read_tsv(os.path.join(S, "build.done.tsv"), 9, False)
    p3 = {r[0]: r for r in A.read_tsv(os.path.join(S, "phase3.list"), 4, False)}
    tr = {}
    for t in bq.trouble_rows(S):
        tr.setdefault(t["map"], t)
    lanes = bq.lanes(S)
    maps = {}
    for r in q:
        maps[r["map"]] = ("building" if r["state"] == "running" else "blocked" if r["state"] == "blocked" else "queued",
                          ("%s on %s since %s" % (r["type"], r["lane"], r["since"])) if r["state"] == "running" else ("blocked: %s" % r["note"]) if r["state"] == "blocked" else "%s prio %s" % (r["type"], r["prio"]))
    last = {}
    for h in hist:
        last[h[1]] = "%s %s rc=%s %s" % (h[0], h[2], h[5], h[8])
    for m, c in cur.items():
        if m in maps:
            continue
        if m in p3:
            maps[m] = ("phase3", "%s (pak %s)" % (p3[m][2], c["sha256"][:12]))
        elif m in tr:
            maps[m] = ("trouble", "%s%s" % (tr[m]["class"], " [%s]" % tr[m]["mark"] if tr[m]["mark"] else ""))
        else:
            maps[m] = ("testing", "pak %s built %s" % (c["sha256"][:12], c["built_utc"]))
    for m, t in tr.items():
        if m not in maps:
            maps[m] = ("trouble", "%s%s" % (t["class"], " [%s]" % t["mark"] if t["mark"] else ""))
    # maps still being built by the loops from before the queue (S/external.tsv: map, lane that takes the loop's place): shown until that lane reports
    for r in A.read_tsv(os.path.join(S, "external.tsv"), 2, False):
        if r[1] not in lanes and maps.get(r[0], ("",))[0] != "building":
            maps[r[0]] = ("building", "old loop, lane %s follows" % r[1])
    # S/universe.txt = every Blitz map: one that is in no list must show up, not vanish;  published = its pak is an asset of the Linux map release (S/release/linux.tsv, unpublished.py)
    pub = bq.published_maps(S)
    try:
        uni = open(os.path.join(S, "universe.txt")).read().split()
    except OSError:
        uni = []
    for m in uni:
        maps.setdefault(m, ("no list", "in no queue and in no result list"))
    L = ["# Auto pipeline status", "", "generated %s (epoch %d)" % (A.utc(now), now), ""]
    alerts = []
    if uni:
        cnt = {}
        for m in uni:
            cnt[maps[m][0]] = cnt.get(maps[m][0], 0) + 1
        L += ["## Blitz: %d maps" % len(uni), "", "- now: " + ", ".join("%s %d" % kv for kv in sorted(cnt.items(), key=lambda kv: -kv[1])),
              "- public in the Linux release: %d; not public: %d (each with its next step: UNPUBLISHED.md)" % (sum(m in pub for m in uni), sum(m not in pub for m in uni)), ""]
        lost = [m for m in uni if maps[m][0] == "no list"]
        if lost:
            alerts.append("%d Blitz maps are in no list: %s" % (len(lost), " ".join(lost[:12])))
    pc, bad = public_check(S)
    L += pc
    alerts += bad
    # lanes
    L += ["## Lanes", "", "| lane | host | state | job | since | last seen |", "|---|---|---|---|---|---|"]
    waiting = {h: bool(bq.candidates(q, h)) for h in {l.get("host", "") for l in lanes.values()}}
    for n, l in sorted(lanes.items()):
        job = next((r for r in q if r["state"] == "running" and r["lane"] == n), None)
        age = now - l.get("seen", 0)
        L.append("| %s | %s | %s | %s | %s | %d s ago |" % (n, l.get("host"), l.get("state"), job["map"] if job else l.get("ended", "") or "-", job["since"] if job else "-", age))
        why = ""
        try:
            wp = os.path.join(S, "lanes", n + ".why")
            why = open(wp).read().strip() if now - os.path.getmtime(wp) < 900 else ""
        except OSError: pass
        if l.get("state") == "ended" and "stop file" in str(l.get("ended")): why = "switched off on purpose"
        if why and not job:
            L[-1] = L[-1].replace("| %s | " % l.get("state"), "| %s (%s) | " % ("off" if l.get("state") == "ended" else "waits", why), 1)
        elif l.get("state") in ("idle", "ended") and waiting.get(l.get("host")):
            alerts.append("idle lane %s on %s while jobs wait for that host" % (n, l.get("host")))
        if job and age > 1800:
            alerts.append("lane %s: no heartbeat for %d min while it holds %s" % (n, age / 60, job["map"]))
        if job and l.get("container") and l.get("logmtime") and now - l["logmtime"] > 7200:
            alerts.append("lane %s: %s has a live container but its log did not change for %d min (stuck?)" % (n, job["map"], (now - l["logmtime"]) / 60))
    # a HOST that has built nothing for 15 minutes while jobs wait for it: its own alert FILE (alerts/idle-host-<host>, shown here and watched by the coordinator) and ONE event line,
    # not only a line of this page.  The idle time starts at the first round that finds the host idle with jobs waiting (S/idle/<host>, the page is made every 10 minutes).
    for h in sorted(waiting):
        if not h: continue
        hl = [n for n, l in lanes.items() if l.get("host") == h]
        busy = any(r["state"] == "running" and r["lane"] in hl for r in q)
        ip, ap = os.path.join(S, "idle", h), os.path.join(S, "alerts", "idle-host-" + h)
        if busy or not waiting[h]:
            for p in (ip, ap):
                try: os.remove(p)
                except OSError: pass
            continue
        os.makedirs(os.path.join(S, "idle"), exist_ok=True); os.makedirs(os.path.join(S, "alerts"), exist_ok=True)
        try: since = int(open(ip).read().strip())
        except (OSError, ValueError): since = int(now); A.write_text(ip, "%d\n" % since)
        if now - since >= IDLE_HOST_S:
            nj = len(bq.candidates(q, h))
            msg = "host %s has built nothing for %d min while %d job(s) wait for it" % (h, (now - since) / 60, nj)
            if not os.path.exists(ap): bq.event(S, "ALERT " + msg)
            A.write_text(ap, msg + "\n"); alerts.append(msg)
    for n in sorted({h[3] for h in hist}):
        mine = [h for h in hist if h[3] == n][-2:]
        if len(mine) == 2 and all(h[5] != "0" for h in mine):
            alerts.append("lane %s: 2 failures in a row (%s, %s)" % (n, mine[0][1], mine[1][1]))
    # queues
    c = {s: sum(1 for r in q if r["state"] == s) for s in ("queued", "running", "blocked")}
    tq, pushed = A.read_tsv(os.path.join(S, "test.queue"), 5, False), {(r[0], r[1]) for r in A.read_tsv(os.path.join(S, "test.pushed"), 2, False)}
    unp = sum(1 for r in tq if (r[0], r[2]) not in pushed)
    L += ["", "## Queues", "", "- build queue: %d queued, %d running, %d blocked" % (c["queued"], c["running"], c["blocked"]),
          "- test queue: %d paks, %d not yet pushed to %s" % (len(tq), unp, A.local_env().get("ID_TEST", "the test host")), "- phase3.list: %d maps; trouble.tsv: %d maps" % (len(p3), len(tr))]
    recent = [h for h in hist if h[5] == "0" and now - A.parse_utc(h[0]) <= 6 * 3600]
    last1 = [h for h in recent if now - A.parse_utc(h[0]) <= 3600]
    L.append("- maps per hour: last 1 h %.2f (%d built); last 6 h %.2f (%d built)" % (len(last1), len(last1), len(recent) / 6.0, len(recent)))
    L += host_section(S, q, now, alerts)
    L += list_section(S, q, hist, tr, now)
    L += p3_section(S)
    try:
        import p3stats
        L += p3stats.section(S, now, {r['map'] for r in q}, [m for m in p3], cur)
    except Exception as e:
        L.append('- phase 3 statistics: %s' % str(e)[:150])
    # test runner
    hb = None
    try:
        hb = json.load(open(os.path.join(S, "pull", "heartbeat.json")))
        hbt = os.path.getmtime(os.path.join(S, "pull", "heartbeat.json"))
        L.append("- test runner: state %s, queue %s, running %s" % (hb.get("state"), hb.get("queue"), hb.get("running")))
        ts = hb.get("ts") or hb.get("time")
        age = now - (float(ts) if isinstance(ts, (int, float)) else A.parse_utc(ts) if ts else hbt)
        if age > HB_MAX:
            alerts.append("test runner heartbeat is %d s old (limit %d)" % (age, HB_MAX))
    except Exception:
        L.append("- test runner: no heartbeat pulled yet")
    for f in sorted(os.listdir(os.path.join(S, "alerts"))) if os.path.isdir(os.path.join(S, "alerts")) else []:
        alerts.append("%s: %s" % (f, open(os.path.join(S, "alerts", f), errors="replace").read().strip()[:200]))
    # disk / memory
    for path, label in ((S, "state dir"), ("/", "/")):
        try:
            gb = shutil.disk_usage(path).free / 2 ** 30
            L.append("- free disk %s: %.0f GB" % (label, gb))
            if gb < DISK_MIN_GB:
                alerts.append("disk: %.0f GB free on %s (< %.0f)" % (gb, label, DISK_MIN_GB))
        except OSError:
            pass
    mg = meminfo_gb()
    if mg is not None:
        L.append("- memory available here: %.1f GB" % mg)
        if mg < MEM_MIN_GB:
            alerts.append("memory: %.1f GB available (< %.0f)" % (mg, MEM_MIN_GB))
    L += ["", "## Alerts", ""] + (["- " + a for a in alerts] if alerts else ["none"])
    nav = nav_states(S, sorted(maps)) if os.environ.get("AUTO_NAV", "1") != "0" else {}
    for m, (ph, st) in list(maps.items()):
        if nav.get(m, ("",))[0] == "unfinished" and ph in ("phase3", "trouble", "testing"):
            maps[m] = (ph, "void (graph): the navigation graph is unfinished - %s [test: %s]" % (nav[m][1][:90], st))
    cn = {}
    for v in nav.values():
        cn[v[0]] = cn.get(v[0], 0) + 1
    L += [""] + catalog.write(S, maps, pub)
    L += ["", "## Maps", "", "- nav graph (nav_links_check.py on recovered/<Map>/<Map>.umap): full %d, unfinished %d, unknown %d" % (cn.get("full", 0), cn.get("unfinished", 0), cn.get("unknown", 0)), "",
          "| map | phase | state | nav graph | last build | published |", "|---|---|---|---|---|---|"]
    order = {"building": 0, "queued": 1, "blocked": 2, "testing": 3, "trouble": 4, "phase3": 5}
    for m, (ph, st) in sorted(maps.items(), key=lambda kv: (order.get(kv[1][0], 9), kv[0])):
        L.append("| %s | %s | %s | %s | %s | %s |" % (m, ph, st, nav.get(m, ("-",))[0], last.get(m, "-"), "yes" if m in pub else "-"))
    return "\n".join(L) + "\n", alerts


def main(argv):
    a = list(argv)
    S = A.state_dir(bq.opt(a, "--state"))
    if bq.opt(a, "--check", flag=True):
        p = os.path.join(S, "STATUS.md")
        age = time.time() - os.path.getmtime(p) if os.path.exists(p) else 1e9
        if age > STALE:
            print("STATUS-STALE %d min" % (age / 60))
            return 1
        return 0
    try:
        os.remove(os.path.join(S, "alerts", "status-stale"))
    except OSError:
        pass
    import unpublished
    if not os.environ.get("AUTO_NO_FETCH"): unpublished.fetch(S)
    try:
        import autohold
        for l in autohold.lift(S): bq.event(S, "HOLD-LIFTED " + l)
    except Exception as e: print("autohold: %s %s" % (type(e).__name__, str(e)[:150]))
    text, alerts = build(S)
    A.write_text(os.path.join(S, "STATUS.md"), text)
    try: unpublished.write(S)
    except Exception as e: bq.main(["--state", S, "alert", "unpublished-list", "UNPUBLISHED.md could not be written: %s" % str(e)[:150]])
    print("status: %d alerts" % len(alerts))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
