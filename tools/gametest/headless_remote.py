#!/usr/bin/env python3
"""Run the headless test queue of the queue host's daemon on more hosts.

  claim  HOME WHO          (on the queue host) take the next untested pak of the queue (atomic claim file) -> one JSON line or "none"
  unclaim HOME MAP SHA12   (on the queue host) give a claim back (host vanished): the test returns to the queue, no failure counted
  merge  HOME WHO PRIVATE  (on the queue host) take over the result of a remote run (private home copied to PRIVATE)
  drive  --host H --jobs N (on the Mac) per slot: claim, stream the pak to H, run headless_daemon.py --once there in a private
                           home, copy results back, merge, delete the pak.  Nothing but this folder is used on the host.
The claims are the files HOME/claims/<map>-<sha12>; the queue host's daemon claims the same way, a claim without a touch for 30 minutes
is a vanished runner.  Results do not depend on the host (checked: same samples byte for byte), the host is stored in the result json."""
import argparse, json, os, shlex, subprocess, sys, threading, time

HERE = os.path.dirname(os.path.abspath(__file__))


def daemon_of(home, image=None):
    sys.path.insert(0, HERE)
    import headless_daemon as D, headless as H
    ns = argparse.Namespace(home=home, image=image or H.IMAGE, jobs=1, secs=600, cpus=1, mem="3g", fps=30, screen_fps=20, spot_pct=5, wall=900, min_mem_gb=6,
                            floor_gb=20, keep_margin_gb=8, poll=10, once=True)
    return D.Daemon(ns), D, H


def cmd_claim(a):
    d, D, H = daemon_of(a.home, a.image)
    for prio, kind, e in d.todo(D.image_id(a.image)):
        if kind != "run" or not os.path.exists(e["pak"]): continue
        if d.try_claim(e, a.who):
            print(json.dumps({k: e[k] for k in ("map", "sha256", "pak", "converter", "prio") if k in e})); return
    print("none")


def cmd_unclaim(a):
    d, D, H = daemon_of(a.home)
    d.release(dict(map=a.map, sha256=a.sha12))


def cmd_merge(a):
    d, D, H = daemon_of(a.home)
    for f in os.listdir(os.path.join(a.private, "results")):
        res = json.load(open(os.path.join(a.private, "results", f))); res["host"] = a.who
        e = dict(map=res["map"], sha256=res["sha256"])
        D.atomic_write(d.result_path(e), json.dumps(res, indent=1))
        rows = [l for l in open(os.path.join(a.private, "headless.tsv")).read().splitlines()[1:]
                if l.split("\t")[0] == res["map"] and l.split("\t")[1] == res["sha256"]]
        old = open(d.tsv).read().splitlines()
        keep = [x for x in old if not (x.split("\t")[0] == res["map"] and x.split("\t")[1] == res["sha256"])]
        D.atomic_write(d.tsv, "\n".join(keep + rows) + "\n")
        d.route(res); d.release(e)
        print("merged", res["map"], res["verdict"])


# ----------------------------------------------------------------------------------------------------------- Mac side
def max_temp(out):
    """highest reading in degrees C of a sensor command that prints millidegrees (one or more numbers); None when nothing readable."""
    v = [int(x) / 1000 for x in out.split() if x.strip().isdigit()]
    return max(v) if v else None


def may_start(avg, start_c, hold, paused, running, cap):
    """a new container starts only with a readable temperature below start_c (None = unreadable = no start), no hold file, nothing paused, room under the cap."""
    return avg is not None and not hold and avg < start_c and not paused and running < cap


def sh(args, **kw):
    return subprocess.run(args, capture_output=True, text=True, **kw)


class Driver:
    def __init__(self, a):
        self.a = a; self.stop = False; self.active = {}; self.lock = threading.Lock()
        self.n1 = ["ssh", "-o", "ConnectTimeout=15", a.queue_host]
        self.hh = ["ssh", "-o", "ConnectTimeout=15", a.host]
        self.base = a.base; self.n1home = a.queue_home; self.can_start = False; self.temp_avg = 0; self.cap = min(a.start_jobs, a.jobs); self.cool_since = None; self.cap_t = time.time()

    def log(self, *x):
        print(time.strftime("%H:%M:%S"), *x, flush=True)

    def n1py(self, sub, *args):
        c = "cd %s && python3 tools/gametest/headless_remote.py %s %s" % (self.a.queue_root, sub, " ".join(shlex.quote(str(x)) for x in args))
        return sh(self.n1 + [c])

    def setup(self):
        r = sh(self.hh + ["mkdir -p %s/tests/tools/gametest" % self.base]); assert r.returncode == 0, r.stderr
        for f in ("headless.py", "analysis.py", "pakindex.py", "headless_daemon.py", "rounds.py", "score_steps.py"):
            sh(["scp", "-q", os.path.join(HERE, f), "%s:%s/tests/tools/gametest/" % (self.a.host, self.base)])
        sh(["scp", "-q", os.path.join(HERE, "..", "..", "score_digest.py"), "%s:%s/tests/" % (self.a.host, self.base)])

    # --- heat governor: builders on the host have priority, the hard limit (95 C) belongs to the host guard ---
    SENSE = ('for z in /sys/class/hwmon/hwmon*; do case "$(cat $z/name)" in cros_ec) for t in $z/temp*_label; do '
             '[ "$(cat $t)" = cpu@4c ] && cat ${t%_label}_input; done;; k10temp) cat $z/temp1_input;; esac; done')

    def temp(self):
        r = sh(self.hh + [self.a.sense or self.SENSE])
        return max_temp(r.stdout)

    def governor(self):
        a = self.a; hist = []
        while not self.stop:
            t = self.temp()
            if t is None:                                  # no reading: be careful, start nothing
                self.can_start = False; time.sleep(5); continue
            hist = (hist + [t])[-6:]; avg = sum(hist) / len(hist)      # about 30 s
            names = sh(self.hh + ["docker ps --filter name=^ut4hl- --format '{{.Names}} {{.Status}}'"]).stdout.splitlines()
            running = [n.split()[0] for n in names if "Paused" not in n]; paused = [n.split()[0] for n in names if "Paused" in n]
            if avg >= a.pause_c and running:
                sh(self.hh + ["docker pause %s" % running[0]]); self.log("heat %.1f C: paused %s (%d left running)" % (avg, running[0], len(running) - 1))
            elif avg < a.start_c and paused:
                sh(self.hh + ["docker unpause %s" % paused[0]]); self.log("heat %.1f C: resumed %s" % (avg, paused[0]))
            sg = a.signal_dir or self.base                  # where the builders' guard writes its two shared signals (read only)
            pf = sh(self.hh + ["f=%s/TESTS_PAUSED; [ -f $f ] && echo $(( $(date +%%s) - $(cat $f) ))" % sg]).stdout.strip()
            hold = (pf.lstrip("-").isdigit() and int(pf) < a.pause_age) or sh(self.hh + ["test -e %s/GUARD_TRIPPED" % sg]).returncode == 0 \
                or sh(self.hh + ["f=%s/bake.lock; [ -e $f ] && ! flock -n $f true" % sg]).returncode == 0            # the builders' guard wrote the pause file: start nothing
            now = time.time()
            if avg >= a.start_c - 2: self.cool_since = None
            elif self.cool_since is None: self.cool_since = now
            slow = self.cap >= 6 and not (self.cool_since and now - self.cool_since >= 600)      # beyond 6 only after 10 min below start-2
            if avg < a.start_c - 3 and self.cap < a.jobs and now - self.cap_t > 120 and not slow: self.cap += 1; self.cap_t = now      # start with 3, +1 per 2 min while cool
            if avg >= a.pause_c and self.cap > a.start_jobs: self.cap -= 1; self.cap_t = now
            self.can_start = may_start(avg, a.start_c, hold, paused, len(running), self.cap)     # containers of an older driver count too
            self.temp_avg = avg; time.sleep(5)

    def beat(self):
        while not self.stop:
            with self.lock: names = [v for v in self.active.values() if v]
            if names: sh(self.n1 + ["cd %s/claims && touch %s" % (self.n1home, " ".join(names))])
            time.sleep(60)

    def slot(self, i):
        a = self.a
        while not self.stop:
            if os.path.exists(a.stopfile): return
            while not self.can_start and not self.stop: time.sleep(5)
            with self.lock:                                # at most N at once, a start only below the start temperature
                if len(self.active) >= self.cap: time.sleep(10); continue
                self.active[i] = ""
            r = self.n1py("claim", self.n1home, a.host, "--image", a.image)
            if r.returncode != 0:
                self.active.pop(i, None); self.log("slot", i, "queue host not reachable", r.stderr[-100:]); time.sleep(60); continue
            out = r.stdout.strip().splitlines()[-1] if r.stdout.strip() else "none"
            if out == "none":
                self.active.pop(i, None); time.sleep(60); continue
            e = json.loads(out); key = "%s-%s" % (e["map"], e["sha256"][:12]); work = "%s/tests/s%d" % (self.base, i)
            with self.lock: self.active[i] = key
            try:
                self.log("slot", i, "claimed", key)
                sh(self.hh + ["rm -rf %s; mkdir -p %s/home/inbox %s/home/queue" % (work, work, work)])
                pak = "%s/home/inbox/%s.pak" % (work, key)
                p = subprocess.run("%s 'cat %s' | %s 'cat > %s'" % (" ".join(self.n1), shlex.quote(e["pak"]), " ".join(self.hh), shlex.quote(pak)),
                                   shell=True, capture_output=True, text=True)
                line = json.dumps(dict(e, pak=pak, ts=time.strftime("%Y-%m-%dT%H:%M:%SZ")))
                runc = ("cd %s/tests && echo %s > s%d/home/queue/queue.jsonl && nice -n 19 python3 tools/gametest/headless_daemon.py --home s%d/home "
                        "--once --jobs 1 --poll 3 --wall %d --image %s --mem 1g --min-mem-gb %g --floor-gb 20 > s%d/daemon.log 2>&1; echo rc=$?"
                        % (self.base, shlex.quote(line), i, i, a.wall, a.image, a.min_mem_gb, i))
                r = sh(self.hh + [runc])
                if p.returncode != 0 or "rc=" not in r.stdout:
                    raise RuntimeError("host gone or copy failed: %s %s" % (p.stderr[-100:], r.stderr[-100:]))
                back = "/tmp/hlback-%s-%d" % (a.host, i)
                sh(["rm", "-rf", back]); os.makedirs(back)
                t = subprocess.run("%s 'cd %s/home && tar czf - results headless.tsv res routing' | tar xzf - -C %s" % (" ".join(self.hh), work, back),
                                   shell=True, capture_output=True, text=True)
                if t.returncode != 0 or not os.listdir(os.path.join(back, "results")): raise RuntimeError("no result: " + t.stderr[-100:])
                # logs go to the queue host's res folder, then the result is merged
                subprocess.run("tar czf - -C %s res | %s 'tar xzf - -C %s/res --strip-components=1'" % (back, " ".join(self.n1), self.n1home), shell=True)
                subprocess.run("tar czf - -C %s results headless.tsv | %s 'rm -rf /tmp/priv-%s-%d; mkdir -p /tmp/priv-%s-%d; tar xzf - -C /tmp/priv-%s-%d'"
                               % (back, " ".join(self.n1), a.host, i, a.host, i, a.host, i), shell=True)
                m = self.n1py("merge", self.n1home, a.host, "/tmp/priv-%s-%d" % (a.host, i))
                self.log("slot", i, m.stdout.strip() or m.stderr[-100:])
                sh(self.n1 + ["rm -rf /tmp/priv-%s-%d" % (a.host, i)])
                self.log("slot", i, "res log paths are rewritten on merge: kept as host-relative")
            except Exception as ex:
                self.log("slot", i, "vanished:", ex)
                self.n1py("unclaim", self.n1home, e["map"], e["sha256"][:12])           # back to the queue, not a failure
                time.sleep(120)
            finally:
                with self.lock: self.active.pop(i, None)
                sh(self.hh + ["rm -rf %s" % work])

    def run(self):
        self.setup()
        threading.Thread(target=self.beat, daemon=True).start(); threading.Thread(target=self.governor, daemon=True).start()
        while self.temp_avg == 0 and not self.stop: time.sleep(1)
        ts = [threading.Thread(target=self.slot, args=(i,)) for i in range(self.a.jobs)]
        for t in ts: t.start(); time.sleep(3)
        for t in ts: t.join()


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sp = ap.add_subparsers(dest="sub", required=True)
    c = sp.add_parser("claim"); c.add_argument("home"); c.add_argument("who"); c.add_argument("--image", default=None)
    u = sp.add_parser("unclaim"); u.add_argument("home"); u.add_argument("map"); u.add_argument("sha12")
    m = sp.add_parser("merge"); m.add_argument("home"); m.add_argument("who"); m.add_argument("private")
    d = sp.add_parser("drive")
    d.add_argument("--config", help="JSON file (not tracked) with the host settings below; command line wins")
    d.add_argument("--host", help="ssh name of the host that runs the tests"); d.add_argument("--jobs", type=int, default=6)
    d.add_argument("--sense", help="shell command on the host that prints the CPU temperature in millidegrees (default: the build hosts' hwmon reading); no readable temperature = nothing starts")
    d.add_argument("--start-jobs", type=int, default=3, help="containers allowed at first; +1 per 2 minutes while the mean stays 3 C below --start-c, up to --jobs")
    d.add_argument("--signal-dir", help="folder on the host with the builders' TESTS_PAUSED / bake.lock (default: --base)")
    d.add_argument("--min-mem-gb", type=float, default=8); d.add_argument("--start-c", type=float, default=82); d.add_argument("--pause-c", type=float, default=88)
    d.add_argument("--pause-age", type=int, default=120, help="TESTS_PAUSED younger than this = start nothing")
    d.add_argument("--wall", type=int, default=2700, help="container time limit; generous because a paused container's clock runs on")
    d.add_argument("--queue-host", help="ssh destination of the host that holds the queue"); d.add_argument("--base", help="work folder on the test host")
    d.add_argument("--queue-home", help="daemon home on the queue host"); d.add_argument("--queue-root", help="tools/gametest parent on the queue host")
    d.add_argument("--image", help="server image name"); d.add_argument("--stopfile", default="/tmp/hl-stop")
    a = ap.parse_args()
    if a.sub == "drive":
        cfg = json.load(open(a.config)) if a.config else {}
        for k in ("host", "queue_host", "base", "queue_home", "queue_root", "image"):
            if getattr(a, k) is None: setattr(a, k, cfg.get(k))
            if getattr(a, k) is None: ap.error("--%s is required (argument or --config file)" % k.replace("_", "-"))
        if a.sense is None: a.sense = cfg.get("sense")
    {"claim": cmd_claim, "unclaim": cmd_unclaim, "merge": cmd_merge}.get(a.sub, lambda a: Driver(a).run())(a)


if __name__ == "__main__":
    main()
