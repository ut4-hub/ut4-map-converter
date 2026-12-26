#!/usr/bin/env python3
"""headless_daemon.py: the unattended runner.  Works off a queue of finished Linux paks, runs the standard headless set on each,
writes a result file, a headless.tsv row and a routing line, and keeps going without any agent or session.

  headless_daemon.py --home DIR [--jobs 9] [--image IMG]        run (one instance: flock on DIR/daemon.lock)
  headless_daemon.py --home DIR --once                           one pass over the queue, then exit (tests / cron)
  headless_daemon.sh start|stop|status DIR                       detached start (setsid), restart-on-crash loop

Layout under DIR (created on demand):
  queue/queue.jsonl        appended by the producer, ONE write per line:
                           {"map","pak","sha256","converter","src","ts","prio"}; the pak is already in inbox/
  inbox/<Map>-<sha12>.pak  the pak; deleted after its test while the disk is short (reruns after a tool/image change need it:
                           then routing/need_resend.tsv names it and the producer appends the same line again)
  results/<Map>-<sha12>.json   final result of a pak (atomic write); res/ the server logs; headless.tsv one row per map+sha256
  routing/phase3.tsv, routing/trouble.tsv   one line per (map, sha256), written once
  heartbeat/heartbeat.json    every 10 s: time, pid, state, queue length, running maps, tests per hour, host memory and disk

A pak is skipped when a result with the same (sha256, SAMPLE_VERSION, image id) and JUDGE_VERSION exists; with an older
JUDGE_VERSION its saved logs are judged again (no new match); with another SAMPLE_VERSION or image id it runs again at low priority
behind new paks.  Infrastructure errors and server crashes get ONE retry, then class error / crash-*."""
import argparse, calendar, concurrent.futures as cf, fcntl, glob, json, os, re, shutil, subprocess, sys, threading, time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import headless as H

CLASS_OF = {"PASS": ("pass", "phase3"), "WEAK": ("weak", "phase3"), "DOOR": ("door", "phase3"), "NO-CAPTURE": ("no-capture", "trouble"),
            "LOAD-OK": ("load-ok", "loadok"), "FALLS": ("falls", "trouble"), "STUCK": ("stuck", "trouble"), "NOTJUDGED": ("notjudged", "trouble")}


SOUND_RX = re.compile(r"/Audio/|SoundWave|Sound|Starter_Birds")


def sound_crash(r):
    return r.get("verdict") == "CRASH" and bool(SOUND_RX.search(r.get("reason", "")))


def _plus(t, secs):
    """UTC time string + secs (string compare is then enough)"""
    try: return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(calendar.timegm(time.strptime(t, "%Y-%m-%dT%H:%M:%SZ")) + secs))
    except ValueError: return t


def now():
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def classify(r):
    """verdict row -> (class, route).  Fixed rules."""
    v = r["verdict"]
    if v in CLASS_OF:
        return CLASS_OF[v]
    if v == "CRASH":
        return ("crash-soundwave" if SOUND_RX.search(r.get("reason", "")) else "crash-other", "trouble")
    if v == "INFRA":
        return ("error", "trouble")
    why = r.get("reason", "")
    if r.get("doors_n") and r.get("nav_team") == 0 and ("no route" in why or "flag never held" in why):
        return ("nav-links", "trouble")          # the pak's navigation has team doors but no team links
    if "no route" in why or "navigation data unusable" in why:
        return ("no-route", "trouble")
    if "never held" in why or "never picked up" in why or "never leave" in why or "nobody moves" in why:
        return ("never-held", "trouble")
    return ("fail-other", "trouble")


def atomic_write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = "%s.tmp%d.%d" % (path, os.getpid(), threading.get_ident())
    with open(tmp, "w") as f:
        f.write(text); f.flush(); os.fsync(f.fileno())
    os.replace(tmp, path)


def append_line(path, line):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "a") as f:
        f.write(line + "\n")


def image_id(image):
    # hash of the layer list, not the image id: the id differs between Docker image stores for the same build (checked on 3 hosts)
    import hashlib
    r = subprocess.run(["docker", "image", "inspect", "--format", "{{json .RootFS.Layers}}", image], capture_output=True, text=True)
    return hashlib.sha256(r.stdout.strip().encode()).hexdigest()[:12] if r.returncode == 0 and r.stdout.strip() else ""


def replay_cmd(r, image):
    v = H.variant(r.get("variant_i", 0))
    return ("python3 tools/gametest/headless.py replay --pak <pak %s> --map %s --bots %d --start-frame %d --secs %s --image %s"
            % (r["sha256"][:12], r["map"], v["bots"], v["start_frame"], r.get("secs", 600), image))


class Daemon:
    def __init__(self, a):
        self.a = a; self.home = os.path.abspath(a.home); self.running = {}; self.done_times = []; self.last = ""
        self.lock = threading.Lock(); self.tsvlock = threading.Lock(); self.state = "starting"; self.image = a.image
        self.types = H.load_types(a.types) if getattr(a, "types", "") else {}
        for d in ("queue", "inbox", "results", "routing", "heartbeat", "res"):
            os.makedirs(os.path.join(self.home, d), exist_ok=True)
        self.tsv = os.path.join(self.home, "headless.tsv")
        if not os.path.exists(self.tsv):
            atomic_write(self.tsv, "\t".join(H.COLS + ["class", "route", "image_id", "sample_v", "judge_v", "converter", "image"]) + "\n")

    def p(self, *x):
        return os.path.join(self.home, *x)

    # --- queue ---------------------------------------------------------------------------------------------
    def entries(self):
        seen = {}
        try:
            for l in open(self.p("queue", "queue.jsonl")):
                try: e = json.loads(l)
                except ValueError: continue
                if e.get("map") and e.get("sha256"): seen[(e["map"], e["sha256"])] = e      # a later line for the same pak wins
        except FileNotFoundError:
            pass
        return list(seen.values())

    def result_path(self, e):
        return self.p("results", "%s-%s.json" % (e["map"], e["sha256"][:12]))

    def load_result(self, e):
        try: return json.load(open(self.result_path(e)))
        except (FileNotFoundError, ValueError): return None

    # --- claims: one runner (this daemon or a remote host) per pak -----------------------------------------
    CLAIM_STALE = 1800

    def claim_path(self, e):
        return self.p("claims", "%s-%s" % (e["map"], e["sha256"][:12]))

    def try_claim(self, e, who):
        os.makedirs(self.p("claims"), exist_ok=True); path = self.claim_path(e)
        try:
            if time.time() - os.path.getmtime(path) > self.CLAIM_STALE: os.unlink(path)      # a vanished runner
        except FileNotFoundError: pass
        try: fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        except FileExistsError: return False
        os.write(fd, ("%s %s" % (who, now())).encode()); os.close(fd); return True

    def release(self, e):
        try: os.unlink(self.claim_path(e))
        except FileNotFoundError: pass

    def table_keys(self):
        try: return {tuple(l.split("\t")[:2]) for l in open(self.tsv).read().splitlines()[1:]}
        except FileNotFoundError: return set()

    def table_times(self):
        """(map, sha256) -> UTC time of its row in headless.tsv"""
        try: return {tuple(l.split("\t")[:2]): (l.split("\t") + [""] * 16)[15] for l in open(self.tsv).read().splitlines()[1:]}
        except FileNotFoundError: return {}

    def row_is_stale(self, r, tt):
        """the saved result is more than 2 minutes newer than its table row (FR-District-v5: WEAK in the result file, the CRASH of an earlier run still in the table, and the
        publishing gate went by the table): the row is made again from the saved logs"""
        t = tt.get((r["map"], r["sha256"]))
        return t is not None and bool(t) and str(r.get("time", "")) > _plus(t, 120)

    def todo(self, img_id):
        """-> list of (priority, kind, entry): kind = run | rejudge | route."""
        out = []; latest = {}; tt = self.table_times()
        for e in self.entries(): latest.setdefault(e["map"], []).append(e)
        for m, es in latest.items():                       # "all" lines (published paks) neither supersede nor are superseded
            es.sort(key=lambda x: (1 if x.get("all") else 0, x.get("ts", "")))
            normal = [x for x in es if not x.get("all")]; es[:] = es
            for x in es:
                x["_last"] = bool(normal) and x is normal[-1]
        for m, es in latest.items():
            for e in es:
                if (e["map"], e["sha256"]) in self.running: continue
                r = self.load_result(e)
                if r is None:
                    if e["_last"] or e.get("all"):       # an older pak of the map that was superseded is not tested any more
                        out.append((e.get("prio", 0), "run", e))
                elif r.get("sample_v") != H.SAMPLE_VERSION or (r.get("image_id") != img_id and ("CRASH" in r.get("runs", "") or r.get("class", "").startswith("crash"))):
                    if e["_last"] or e.get("all"): out.append((5, "run", e))
                elif r.get("judge_v") != H.JUDGE_VERSION or (e["map"], e["sha256"]) not in tt or self.row_is_stale(r, tt):
                    # (a result whose table row was lost is judged again from its saved logs)
                    out.append((4, "rejudge", e))
                else:
                    self.route(r)                         # write the routing line if it is missing
        out.sort(key=lambda t: (t[0], t[2].get("ts", "")))
        return out

    # --- result handling -----------------------------------------------------------------------------------
    def route(self, r):
        key = "%s\t%s" % (r["map"], r["sha256"])
        tag = self.p("routing", ".done-%s-%s" % (r["map"], r["sha256"][:12]))
        f = self.p("routing", {"phase3": "phase3.tsv", "loadok": "loadok.tsv"}.get(r["route"], "trouble.tsv"))
        if os.path.exists(tag) and open(tag).read().strip() == r["class"]: return
        if r["route"] in ("phase3", "loadok"):
            append_line(f, "\t".join([r["map"], r["sha256"], r["verdict"], r["class"], r["time"]]))
        else:
            append_line(f, "\t".join([r["map"], r["sha256"], r["class"], r["reason"][:300].replace("\t", " "), r.get("replay_cmd", ""), r.get("log", "")]))
        atomic_write(tag, r["class"])
        ev = r.get("evidence", {})
        if ev.get("lifts") and (ev.get("nav") or [None, None, None])[2] == 0:        # lifts in the map and not one lift link: bots cannot ride
            lt = self.p("routing", ".lift-%s-%s" % (r["map"], r["sha256"][:12]))
            if not os.path.exists(lt):
                append_line(self.p("routing", "lift_links_missing.tsv"), "\t".join([r["map"], r["sha256"], str(ev["lifts"]), r["verdict"], r["time"]])); atomic_write(lt, "1")

    def finish(self, e, row, img_id):
        cls, route = classify(row)
        row.update(map=e["map"], sha256=e["sha256"])
        res = dict(map=e["map"], sha256=e["sha256"], converter=e.get("converter", ""), sample_v=H.SAMPLE_VERSION, judge_v=H.JUDGE_VERSION,
                   image_id=img_id, verdict=row["verdict"], reason=row.get("reason", ""), runs=row.get("run_verdicts", ""),
                   **{k: row.get(k) for k in ("kills", "deaths", "pickups", "captures", "rounds", "env_deaths", "env_share", "killz", "stuck",
                                              "door", "cells", "nodes", "lost_share", "speed", "secs", "pass_runs", "mem_mb", "fps", "screen", "spot_disagree", "wall_s")},
                   **{"class": cls, "route": route}, time=now(), log=row.get("log", ""),
                   evidence=dict(stuck=row.get("stuck"), falls_z=row.get("falls_z"), door=row.get("door"), lost_at=row.get("lost_at"),
                                 nav=[row.get("nav_team"), row.get("nav_jump"), row.get("nav_lift")], doors=row.get("doors_n"), lifts=row.get("lifts_n")))
        res["replay_cmd"] = replay_cmd(dict(row, variant_i=row.get("worst_i", 0)), self.image)
        atomic_write(self.result_path(e), json.dumps(res, indent=1))
        row.update({"class": cls, "route": route, "image_id": img_id, "sample_v": H.SAMPLE_VERSION, "judge_v": H.JUDGE_VERSION,
                    "converter": e.get("converter", ""), "image": self.image})
        line = H.row(row) + "\t" + "\t".join(str(row.get(k, "")) for k in ("class", "route", "image_id", "sample_v", "judge_v", "converter", "image"))
        # replace an older row of the same pak (rejudge / rerun), append otherwise
        with self.tsvlock:                                  # several finished tasks may update the table at once
            old = open(self.tsv).read().splitlines() if os.path.exists(self.tsv) else []
            keep = [x for x in old if not (x.split("\t")[0] == e["map"] and x.split("\t")[1] == e["sha256"])]
            atomic_write(self.tsv, "\n".join(keep + [line]) + "\n")
        self.route(res)
        with self.lock:
            self.done_times.append(time.time()); self.last = "%s %s" % (e["map"], row["verdict"])

    # --- one pak -------------------------------------------------------------------------------------------
    def game(self, e):
        """the game of a queue entry: its own `gametype`, else the UTCC index (--types), else the name prefix (Misc when unknown, never FlagRun)"""
        return H.game_of(e["map"], e.get("gametype") or self.types.get(e["map"]))

    def spot_selected(self, e):
        """a fixed share of the PASS maps (by pak hash, so a rerun picks the same ones) is also played at the full frame rate"""
        return self.a.spot_pct > 0 and int(e["sha256"][:6], 16) % 100 < self.a.spot_pct

    def screened(self, pak, e):
        """20 fps screening with the early stop; whatever is not PASS gets the full 4 runs at the normal rate and ONLY that verdict counts.
        A PASS map picked by the spot check is played at the normal rate too; if that one is not PASS the disagreement is written to
        routing/spot_disagree.tsv and the normal-rate row is the verdict."""
        a = self.a
        def play(fps, tag):
            out = self.p("res", "screen") if tag else self.p("res"); os.makedirs(out, exist_ok=True)      # screening logs do not overwrite the normal ones
            r = H.test_pak(pak, e["map"], self.game(e), a.secs, out, a.cpus, a.mem, 128, 4, a.wall, fps, tag, self.image)
            if sound_crash(r):         # a crash while reading a sound that only the map pak has is an infrastructure fault (the image / host that read it): ONE repeat; a second one stays a CRASH
                first = r["reason"]
                r = H.test_pak(pak, e["map"], self.game(e), a.secs, out, a.cpus, a.mem, 128, 4, a.wall, fps, tag, self.image)
                r["reason"] = ("%s [repeated once: the first run crashed reading a sound: %s]" % (r["reason"], first[:120])).strip()
            r["log"] = os.path.join(out, "%s-%s-1.log" % (e["map"], e["sha256"][:12]))
            return r
        if not a.screen_fps or a.screen_fps == a.fps or e.get("full"):
            return play(a.fps, "")
        r = play(a.screen_fps, "_s")
        good = H.good_verdict(self.game(e))
        if r["verdict"] == good:
            if not self.spot_selected(e):
                r["screen"] = "%d:%s" % (a.screen_fps, good); return r
            full = play(a.fps, "")
            full["screen"] = "%d:%s spot" % (a.screen_fps, good)
            if full["verdict"] != good:
                full["spot_disagree"] = 1
                append_line(self.p("routing", "spot_disagree.tsv"), "%s\t%s\t%s@%d\t%s@%d\t%s" % (
                    e["map"], e["sha256"], r["verdict"], a.screen_fps, full["verdict"], a.fps, now()))
                return full
            r["screen"] = "%d:%s spot ok" % (a.screen_fps, good); return r
        full = play(a.fps, "")
        full["screen"] = "%d:%s" % (a.screen_fps, r["verdict"]); return full

    def run_pak(self, e, img_id):
        pak = e["pak"]
        if not os.path.exists(pak):
            append_line(self.p("routing", "need_resend.tsv"), "%s\t%s\t%s" % (e["map"], e["sha256"], now())); return
        for attempt in (1, 2):
            try:
                if H.sha256(pak) != e["sha256"]:
                    raise RuntimeError("sha256 mismatch (copy incomplete or replaced)")
                t0 = time.time(); row = self.screened(pak, e); row["wall_s"] = int(time.time() - t0)      # seconds of one slot for this map, retries not counted
                infra = row["verdict"] == "FAIL" and row.get("game_s", 1) == 0 and row["runs"] == 1 and not row.get("reason", "").startswith("match never")
                if (row["verdict"] == "CRASH" or infra) and attempt == 1:
                    continue                                  # one retry for a crash or an infrastructure problem
                self.finish(e, row, img_id); break
            except Exception as ex:                           # host, copy or container trouble: says nothing about the map
                if attempt == 1: time.sleep(5); continue
                self.finish(e, dict(map=e["map"], sha256=e["sha256"], game=self.game(e), secs=self.a.secs, runs=0, start="INFRA",
                                    verdict="INFRA", reason=("infrastructure: %s" % ex)[:200], kills=0, deaths=0, pickups=0, captures=0,
                                    rounds=0, lost_share=0, speed=0, time=now()), img_id)
        self.disk_cleanup(pak)

    def rejudge(self, e, img_id):
        r = self.load_result(e); typ = H.type_of(self.game(e)); best = None; seq = []; npass = 0
        fps = r.get("fps") or 30; base = self.p("res", "screen") if fps != self.a.fps else self.p("res")      # a screened PASS keeps its logs apart
        for i in range(4):
            f = os.path.join(base, "%s-%s-%d.log" % (e["map"], e["sha256"][:12], i + 1))
            if not os.path.exists(f): break
            j = H.judge(open(f, errors="replace"), typ); seq.append("%s(%db)" % (j["verdict"], H.variant(i)["bots"])); npass += j["verdict"] == H.good_verdict(self.game(e))
            if best is None or H.RANK[j["verdict"]] > H.RANK[best["verdict"]]: best = j
        if best is None:
            return
        if npass >= 2: best["verdict"] = H.good_verdict(self.game(e))
        elif npass == 1: best.update(verdict="WEAK", reason="capture and kills in 1 of %d runs" % len(seq))
        best.update(map=e["map"], sha256=e["sha256"], game=self.game(e), secs=r.get("secs", 600), runs=len(seq), time=r.get("time") or now(),      # the time of the TEST, not of the new judgement: the gate takes the later test
                    mem_mb=r.get("mem_mb", 0),
                    fps=fps, screen=r.get("screen", ""), run_verdicts=",".join(seq), pass_runs="%d/%d" % (npass, len(seq)), speed=r.get("speed", 0), log=r.get("log", ""))
        self.finish(e, best, r.get("image_id", img_id))

    def disk_cleanup(self, just_done):
        """Keep tested paks for later reruns while the disk allows; delete the oldest tested ones when free space nears the floor."""
        busy = set(self.running_paks())
        for p in sorted(glob.glob(self.p("inbox", "*.pak")), key=os.path.getmtime):
            if H.free_gb(self.home) >= self.a.floor_gb + self.a.keep_margin_gb: break
            m = re.match(r"(.+)-([0-9a-f]{12})\.pak$", os.path.basename(p))
            if m and p not in busy and os.path.exists(self.p("results", "%s-%s.json" % m.groups())):
                os.remove(p)

    def running_paks(self):
        return [e["pak"] for e in self.running.values()]

    # --- main loop -----------------------------------------------------------------------------------------
    def heartbeat(self, qlen):
        with self.lock:
            h = [t for t in self.done_times if t > time.time() - 3600]; self.done_times = h
            running = sorted(k[0] for k in self.running)
        s = dict(time=now(), pid=os.getpid(), state=self.state, queue=qlen, running=running, last_done=self.last, tests_per_hour=len(h),
                 mem_available_gb=round(H.mem_available_gb(), 1), disk_free_gb=round(H.free_gb(self.home), 1), image=self.image,
                 sample_v=H.SAMPLE_VERSION, judge_v=H.JUDGE_VERSION)
        atomic_write(self.p("heartbeat", "heartbeat.json"), json.dumps(s))

    def loop(self):
        lockf = open(self.p("daemon.lock"), "w")
        try: fcntl.flock(lockf, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError: print("another instance holds the lock"); return 1
        ex = cf.ThreadPoolExecutor(self.a.jobs); futs = {}
        while True:
            img = image_id(self.image); self.state = "idle" if not self.running else "running"
            for k, f in list(futs.items()):
                if f.done():
                    if f.exception(): print("task error", k, f.exception(), file=sys.stderr)
                    futs.pop(k); self.release(self.running.pop(k, None) or dict(map=k[0], sha256=k[1]))
            for k, e in list(self.running.items()):
                try: os.utime(self.claim_path(e))
                except OSError: pass
            todo = self.todo(img)
            self.heartbeat(len(todo) + len(self.running))
            for prio, kind, e in todo:
                k = (e["map"], e["sha256"])
                if k in self.running or len(self.running) >= self.a.jobs: continue
                if kind == "run" and (H.mem_available_gb() < self.a.min_mem_gb or H.free_gb(self.home) < self.a.floor_gb):
                    break                                      # memory / disk guard: wait
                if kind == "run" and not self.try_claim(e, "local"): continue
                self.running[k] = e
                futs[k] = ex.submit(self.rejudge if kind == "rejudge" else self.run_pak, e, img)
            if self.a.once and not todo and not futs: break
            time.sleep(self.a.poll)
        ex.shutdown()
        return 0


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--home", required=True); ap.add_argument("--jobs", type=int, default=9)
    ap.add_argument("--image", default=H.IMAGE, help="the test image (required: there is no default)"); ap.add_argument("--secs", type=int, default=600)
    ap.add_argument("--cpus", type=float, default=1); ap.add_argument("--mem", default="3g"); ap.add_argument("--fps", type=int, default=30)
    ap.add_argument("--screen-fps", type=int, default=20, help="first pass at this rate with the early stop; 0 = off (everything at --fps)")
    ap.add_argument("--types", default="", help="the UTCC index (index.tsv): the game type of a map, where its name does not say it")
    ap.add_argument("--spot-pct", type=int, default=5, help="percent of the screened PASS maps that are also played at --fps")
    ap.add_argument("--wall", type=int, default=900); ap.add_argument("--min-mem-gb", type=float, default=6)
    ap.add_argument("--floor-gb", type=float, default=20); ap.add_argument("--keep-margin-gb", type=float, default=8)
    ap.add_argument("--poll", type=float, default=10); ap.add_argument("--once", action="store_true")
    a = ap.parse_args()
    H.need_image(a.image)
    sys.exit(Daemon(a).loop())


if __name__ == "__main__":
    main()
