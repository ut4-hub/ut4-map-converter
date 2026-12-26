#!/usr/bin/env python3
"""hostinfo.py [--conf lanes.conf] [--seconds 20] HOST  - one measurement of this host, printed as one line for `bq.py host-report`:
    HOST CPU_BUSY_PERCENT FREE_RAM_GB LANES_RUNNING LANES_CONFIGURED TESTS_RUNNING
CPU busy = 100 * (1 - (idle+iowait) / total) between two reads of /proc/stat, `--seconds` apart (default 20): not the load average.
Lanes running = lane pid files of this host (lanes.conf) whose process lives.  Tests running = processes whose command line matches AUTO_TEST_PATTERN
(default: a UT client/server of a headless match, never the editor)."""
import os, re, subprocess, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import autolib as A

TEST_RX = re.compile(os.environ.get("AUTO_TEST_PATTERN", r"headless_match|gametest|UnrealTournament(Server)?-Linux|UTServer-Linux"))


def read_stat(path="/proc/stat"):
    with open(path) as f:
        p = f.readline().split()
    v = [int(x) for x in p[1:9]]
    idle = v[3] + (v[4] if len(v) > 4 else 0)
    return idle, sum(v)


def busy(a, b):
    di, dt = b[0] - a[0], b[1] - a[1]
    return 0.0 if dt <= 0 else max(0.0, min(100.0, 100.0 * (1.0 - di / dt)))


def free_gb(path="/proc/meminfo"):
    try:
        for l in open(path):
            if l.startswith("MemAvailable"):
                return int(l.split()[1]) / 1048576.0
    except OSError:
        pass
    return -1.0


def lanes_of(conf, host):
    out = []
    try:
        for l in open(conf):
            c = l.rstrip("\n").split("\t")
            if l.startswith("#") or len(c) < 6 or c[1] != host:
                continue
            out.append((c[0], c[4]))
    except OSError:
        pass
    return out


def lanes_running(conf, host):
    n = 0
    for lane, base in lanes_of(conf, host):
        try:
            pid = int(open(os.path.join(base, "work-mapport", "batch59", "auto-lanes", lane + ".pid")).read().strip())
            os.kill(pid, 0)
            n += 1
        except (OSError, ValueError):
            pass
    return n, len(lanes_of(conf, host))


def tests_running():
    try:
        out = subprocess.run(["ps", "-eo", "args"], capture_output=True, text=True, timeout=20).stdout
    except Exception:
        return 0
    return sum(1 for l in out.splitlines() if TEST_RX.search(l) and "Editor" not in l and "hostinfo.py" not in l and "ps -eo" not in l)


def main(argv):
    a = list(argv)
    here = os.path.dirname(os.path.abspath(__file__))
    ld = A.local_dir()
    conf = os.environ.get("AUTO_LANES_CONF") or next((c for c in ((os.path.join(ld, "lanes.conf") if ld else ""), os.path.join(here, "lanes.conf")) if c and os.path.isfile(c)), os.path.join(here, "lanes.conf"))
    secs = 20.0
    while a and a[0].startswith("--"):
        k = a.pop(0)
        if k == "--conf":
            conf = a.pop(0)
        elif k == "--seconds":
            secs = float(a.pop(0))
    host = a[0]
    s0 = read_stat()
    time.sleep(secs)
    s1 = read_stat()
    run, cfg = lanes_running(conf, host)
    print("%s %.0f %.1f %d %d %d" % (host, busy(s0, s1), free_gb(), run, cfg, tests_running()))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
