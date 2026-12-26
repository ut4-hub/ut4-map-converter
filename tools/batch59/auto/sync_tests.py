#!/usr/bin/env python3
"""sync_tests.py [--state S] [--once] [--interval 30]  - the push/pull loop between host-a (S) and the test runner on host-c (host-c cannot ssh to host-a).
PUSH: every S/test.queue line not yet in S/test.pushed: the pak is copied to <HL>/inbox/.tmp-<Map>-<sha12>.pak, renamed to <HL>/inbox/<Map>-<sha12>.pak, then ONE
      O_APPEND write of {"map","pak","sha256","converter","src","ts","prio":0} to <HL>/queue/queue.jsonl.  Not while host-c's /mnt/nvme has less than 25 GB free
      (an alert in S/alerts/host-c-disk, not an error; the line stays unpushed).  A pak whose sha no longer matches the line is not pushed (alert, line marked bad).
PULL: <HL>/headless.tsv -> S/headless.tsv ... (atomic), results/*.json -> S/pull/results/, routing/phase3.tsv and trouble.tsv -> S/pull/, heartbeat/heartbeat.json
      -> S/pull/heartbeat.json; then route.py runs.
Transport: env HL_SSH (user@host of host-c) with HL_DIR (default /mnt/nvme/ut4/gametest-srv/hl/daemon), or HL_LOCAL=1 (HL_DIR is a local directory: the tests).
"""
import hashlib, json, os, shlex, shutil, subprocess, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import autolib as A
import bq, route

HL_DIR = os.environ.get("HL_DIR", "/mnt/nvme/ut4/gametest-srv/hl/daemon")
MIN_FREE_GB = float(os.environ.get("HL_MIN_FREE_GB", "25"))


def ids():
    """logical ids of the test host and the batch host (live state keeps them: alert file names, "src" of a queue line): from the local file"""
    e = A.local_env(("ID_TEST", "ID_BATCH"))
    return e["ID_TEST"], e["ID_BATCH"]


class Remote:
    def __init__(self):
        self.local = os.environ.get("HL_LOCAL") == "1"
        self.ssh = os.environ.get("HL_SSH", "") or ("" if self.local else A.local_env(("SSH_TEST",))["SSH_TEST"])
        if not self.local and not self.ssh:
            raise SystemExit("sync_tests.py: set HL_SSH=user@host (or SSH_TEST in hosts.local.env, or HL_LOCAL=1)")

    def sh(self, cmd, inp=None):
        if self.local:
            return subprocess.run(["bash", "-c", cmd], input=inp, capture_output=True, text=True)
        return subprocess.run(["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=20", self.ssh, cmd], input=inp, capture_output=True, text=True)

    def free_gb(self):
        r = self.sh("df -Pk %s | tail -1 | awk '{print $4}'" % shlex.quote(os.path.dirname(HL_DIR.rstrip("/")) if False else HL_DIR))
        try:
            return int(r.stdout.strip()) / 1048576.0
        except ValueError:
            return -1.0

    def put(self, src, dst):
        if self.local:
            shutil.copyfile(src, dst)
            return True
        return subprocess.run(["scp", "-q", "-o", "BatchMode=yes", src, "%s:%s" % (self.ssh, dst)]).returncode == 0

    def get(self, src, dst):
        """remote file -> local dst (atomic); False when it is not there"""
        tmp = "%s.tmp.%d" % (dst, os.getpid())
        if self.local:
            if not os.path.isfile(src):
                return False
            shutil.copyfile(src, tmp)
        else:
            if subprocess.run(["scp", "-q", "-o", "BatchMode=yes", "%s:%s" % (self.ssh, src), tmp]).returncode != 0:
                return False
        os.rename(tmp, dst)
        return True

    def listdir(self, d):
        r = self.sh("ls -1 %s 2>/dev/null" % shlex.quote(d))
        return [x for x in r.stdout.split("\n") if x]

    def append(self, path, line):
        # one write: cat of a short line is a single write(2) on an O_APPEND descriptor
        return self.sh("cat >> %s" % shlex.quote(path), inp=line + "\n").returncode == 0


def resend(S, rem):
    """routing/need_resend.tsv: a pak the runner deleted and needs again.  Push it and its queue line again when its sha is still the map's current pak
    (once per distinct row of that file)."""
    seen = {r[0] for r in A.read_tsv(os.path.join(S, "test.resent"), 1, False)}
    cur = A.current_paks(S)
    n = 0
    for r in A.read_tsv(os.path.join(S, "pull", "need_resend.tsv"), 2, False):
        key = hashlib.sha256("\t".join(r).encode()).hexdigest()[:16]
        c = cur.get(r[0])
        if key in seen or not c or c["sha256"] != r[1]:
            continue
        A.append_line(os.path.join(S, "test.resent"), [key, r[0], r[1], A.utc()])
        pushed_lines = [x for x in A.read_tsv(os.path.join(S, "test.pushed"), 2, False) if not (x[0] == r[0] and x[1] == r[1])]
        A.write_tsv(os.path.join(S, "test.pushed"), pushed_lines)                  # forget the push: the loop below does it again
        n += 1
    return n


def build_incomplete(S, m, sha):
    """Why the build record says this pak is NOT a finished build ("" = fine or no record that speaks about this pak).  FR-Rooftops 2026-12-25: the lighting
    step crashed (rc=10, light=FAILED), the pak was still made, a line in test.queue got it tested, and the test result (door case, no capture) was read as
    a map fault.  The record (work-mapport/ready/<Map>.json, written by the build) holds the verdict: status failed, convert not OK, or lighting FAILED for
    THIS sha = not pushed.  A record of another sha says nothing about this pak."""
    rd = os.environ.get("READY_DIR") or os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(S))), "ready")
    try:
        rec = json.load(open(os.path.join(rd, "%s.json" % m)))
    except (OSError, ValueError):
        return ""
    if ((rec.get("paks") or {}).get("linux") or {}).get("sha256") != sha:
        return ""
    ck = rec.get("checks") or {}
    if rec.get("status") == "failed" or ck.get("convert") not in (None, "OK") or ck.get("lighting") == "FAILED":
        return "build record: status=%s convert=%s lighting=%s (%s)" % (rec.get("status"), ck.get("convert"), ck.get("lighting"), (rec.get("reason") or "")[:100])
    return ""


def push(S, rem):
    pushed = {(r[0], r[1]) for r in A.read_tsv(os.path.join(S, "test.pushed"), 2, False)}
    n = 0
    os.makedirs(os.path.join(S, "alerts"), exist_ok=True)
    for r in A.table(os.path.join(S, "test.queue"), A.TEST_COLS, 5):
        key = (r["map"], r["sha256"])
        if key in pushed:
            continue
        c = bq.tclaim_read(S, r["map"], r["sha256"])
        if c and c.get("runner") and not c.get("done") and time.time() - c.get("beat", 0) <= bq.TCLAIM_S:
            continue                                                  # another runner has this test (test-claim): not pushed to host-c now; if it vanishes the line is pushed
        if not os.path.isfile(r["pak"]):
            A.write_text(os.path.join(S, "alerts", "push-%s" % r["sha256"][:12]), "%s: the pak %s is gone; the test.queue line stays unpushed\n" % (r["map"], r["pak"]))
            continue
        if bq.sha256(r["pak"]) != r["sha256"]:
            A.append_line(os.path.join(S, "test.pushed"), [r["map"], r["sha256"], "BAD-SHA", A.utc()])
            A.write_text(os.path.join(S, "alerts", "push-%s" % r["sha256"][:12]), "%s: the pak %s no longer matches its sha256: not pushed\n" % (r["map"], r["pak"]))
            continue
        bad = build_incomplete(S, r["map"], r["sha256"])
        if bad:
            A.append_line(os.path.join(S, "test.pushed"), [r["map"], r["sha256"], "BUILD-INCOMPLETE", A.utc()])
            A.write_text(os.path.join(S, "alerts", "push-%s" % r["sha256"][:12]), "%s: the pak %s is not a finished build, not tested: %s\n" % (r["map"], r["pak"], bad))
            continue
        g = bq.gate_late(S, r["map"], r["pak"])
        if g:
            A.append_line(os.path.join(S, "test.pushed"), [r["map"], r["sha256"], "GATE " + g, A.utc()])
            continue
        free = rem.free_gb()
        if 0 <= free < MIN_FREE_GB:
            A.write_text(os.path.join(S, "alerts", ids()[0] + "-disk"), "%s has %.1f GB free (< %.0f): pushes wait\n" % (ids()[0], free, MIN_FREE_GB))
            break
        if free < 0:
            A.write_text(os.path.join(S, "alerts", ids()[0] + "-disk"), "%s free space unknown (no answer): pushes wait\n" % ids()[0])
            break
        try:
            os.remove(os.path.join(S, "alerts", ids()[0] + "-disk"))
        except OSError:
            pass
        name = "%s-%s.pak" % (r["map"], r["sha256"][:12])
        tmp, fin = "%s/inbox/.tmp-%s" % (HL_DIR, name), "%s/inbox/%s" % (HL_DIR, name)
        if not rem.put(r["pak"], tmp) or rem.sh("mv -f %s %s" % (shlex.quote(tmp), shlex.quote(fin))).returncode != 0:
            continue
        job = {"map": r["map"], "pak": fin, "sha256": r["sha256"], "converter": r["commit"], "src": ids()[1] + ":" + r["pak"], "ts": r["built_utc"], "prio": 0}
        if rem.append("%s/queue/queue.jsonl" % HL_DIR, json.dumps(job, separators=(",", ":"))):
            A.append_line(os.path.join(S, "test.pushed"), [r["map"], r["sha256"], "pushed", A.utc()])
            n += 1
    return n


def pull(S, rem):
    P = os.path.join(S, "pull")
    os.makedirs(os.path.join(P, "results"), exist_ok=True)
    got = 0
    for src, dst in (("headless.tsv", os.path.join(os.path.dirname(S), "headless.tsv")), ("routing/phase3.tsv", os.path.join(P, "phase3.tsv")),
                     ("routing/trouble.tsv", os.path.join(P, "trouble.tsv")), ("routing/need_resend.tsv", os.path.join(P, "need_resend.tsv")), ("heartbeat/heartbeat.json", os.path.join(P, "heartbeat.json"))):
        got += rem.get("%s/%s" % (HL_DIR, src), dst)
    # a result file is fetched again when the test host wrote it again (a map retested on another image: FR-District-v5 kept its old CRASH here although the
    # host's WEAK was newer); the local copy gets the remote modification time, so "newer" is a plain comparison
    r = rem.sh("cd %s/results 2>/dev/null && for f in *.json; do [ -f \"$f\" ] && echo \"$(stat -c %%Y \"$f\" 2>/dev/null || stat -f %%m \"$f\")|$f\"; done" % shlex.quote(HL_DIR.rstrip("/")))
    for l in r.stdout.splitlines():
        t, _, f = l.partition("|")
        if not (t.isdigit() and f.endswith(".json")):
            continue
        d = os.path.join(P, "results", f)
        if not os.path.exists(d) or int(os.path.getmtime(d)) != int(t):
            if rem.get("%s/results/%s" % (HL_DIR, f), d):
                got += 1; os.utime(d, (int(t), int(t)))
    return got


def claims(S, rem):
    """test claims both ways, once per cycle (one ssh call to read, one to write).
    host-c's <HL_DIR>/claims/<Map>-<sha12>: content `<who> <UTC>`, alive while its mtime is younger than 30 minutes; the claimer deletes it (host-c's daemon for its own paks,
    host-e's driver for host-e's slots, this function for the runners of bq.py test-claim).
    PULL: every claim file of someone else -> S/rclaims/<name>.json (who, age at the time seen, when seen); bq.py test-claim and wants-test leave those paks alone.
    PUSH: every live bq.py test-claim (beat younger than 15 min, not done) -> claims/<name> `<runner> <UTC>` created without overwriting, renewed by touch every cycle;
    when the file is already there from someone else the local claim is dropped (that runner finds it out at its next beat).  A claim that ended (done, failed, vanished: beat too old)
    -> its file is deleted when it is ours.  A vanished runner's claim therefore expires on both sides: locally after 15 minutes, on host-c deleted at once here (or stale after 30 minutes)."""
    C = HL_DIR.rstrip("/") + "/claims"
    r = rem.sh("cd %s 2>/dev/null && for f in *; do [ -f \"$f\" ] && echo \"$f|$(stat -c %%Y \"$f\" 2>/dev/null || stat -f %%m \"$f\")|$(head -c 200 \"$f\" | tr '\\n|' '  ')\"; done; echo \"NOW||$(date +%%s)\"" % shlex.quote(C))
    lines = r.stdout.splitlines()
    now_r = next((int(l.split("|")[2]) for l in lines if l.startswith("NOW||") and l.split("|")[2].isdigit()), None)
    if r.returncode != 0 and now_r is None or now_r is None:
        return 0
    mine = bq.my_runners(S)
    remote = {}
    for l in lines:
        p = l.split("|", 2)
        if len(p) == 3 and p[0] != "NOW" and p[1].isdigit():
            remote[p[0]] = (now_r - int(p[1]), p[2].split()[0] if p[2].split() else "")
    d = os.path.join(S, "rclaims")
    os.makedirs(d, exist_ok=True)
    for f in os.listdir(d):
        if f.endswith(".json") and f[:-5] not in remote:
            os.remove(os.path.join(d, f))
    for name, (age, who) in remote.items():
        if who not in mine:
            A.write_text(os.path.join(d, name + ".json"), json.dumps({"name": name, "who": who, "age": age, "seen": int(time.time())}))
        elif os.path.exists(os.path.join(d, name + ".json")):
            os.remove(os.path.join(d, name + ".json"))
    now = int(time.time())
    td = os.path.join(S, "tclaims")
    cmds = []
    for f in sorted(os.listdir(td)) if os.path.isdir(td) else []:
        try:
            c = json.load(open(os.path.join(td, f)))
        except Exception:
            continue
        name = f[:-5]
        live = c.get("runner") and not c.get("done") and now - c.get("beat", 0) <= bq.TCLAIM_S
        who = c.get("runner") or c.get("last_runner") or ""
        q = shlex.quote(name)
        if live:
            if name in remote and remote[name][1] != c["runner"]:
                with A.lock(S):                                                  # someone else got it first: drop ours
                    c2 = bq.tclaim_read(S, c["map"], c["sha256"])
                    if c2 and c2.get("runner") == c["runner"]:
                        c2.update(runner="", note="claimed on %s by %s" % (ids()[0], remote[name][1]))
                        A.write_text(os.path.join(td, f), json.dumps(c2))
                bq.event(S, "TEST-CLAIM-LOST %s: %s side has %s" % (c["map"], ids()[0], remote[name][1]))
            elif name in remote:
                cmds.append("touch %s" % q)
            else:
                cmds.append("( set -C; echo %s > %s ) 2>/dev/null || true" % (shlex.quote("%s %s" % (c["runner"], A.utc())), q))
        elif name in remote and remote[name][1] == who and who:
            cmds.append("rm -f %s" % q)
    if cmds:
        rem.sh("mkdir -p %s && cd %s && %s" % (shlex.quote(C), shlex.quote(C), " ; ".join(cmds)))
    return len(cmds)


def main(argv):
    a = list(argv)
    S = A.state_dir(bq.opt(a, "--state"))
    once = bq.opt(a, "--once", flag=True)
    iv = int(bq.opt(a, "--interval", "30"))
    rem = Remote()
    while True:
        try:
            g = pull(S, rem)
            resend(S, rem)
            claims(S, rem)
            n = push(S, rem)
            with A.lock(S):
                route.route(S)
            A.write_text(os.path.join(S, "sync.last"), "%s pushed=%d pulled=%d\n" % (A.utc(), n, g))
        except Exception as e:
            sys.stderr.write("sync_tests.py: %r\n" % (e,))
        if once:
            return 0
        time.sleep(iv)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
