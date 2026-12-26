#!/usr/bin/env python3
"""import_queues.py - build the first S/build.queue from the old rerun queues.  Read-only on the old files.

  import_queues.py [--state S] [--batch DIR] [--recovered DIR] [--dry] [--first-list FILE]... [--lines HOST FILE]...

  --lines HOST FILE   a rerun queue (one shell command per line) of host HOST (host-a|host-b|host-d), FILE may be '-' (stdin).
                      Recognised: [VAR=val ...] bash <path>/reconvert_map.sh <Map> [> out]   (RECONVERT_MODE=repair -> type repair; else full)
                      Settings are kept (FINISH_MEM=34g becomes the job's env and its minimum memory); FINISH_ID, MAPPORT_WORKER_ID and
                      MAPPORT_REBAKE_NAV are the lane's.  A worker line (batch59_worker.sh) is covered by --first-list.  Anything else is NOT
                      queued: it is printed as UNPARSED and written to S/import.unparsed.
  --first-list FILE   map list (one name per line, e.g. batch59/mass/first9.txt): maps without a claims dir become "first" jobs, prio 1.
  --batch DIR         the batch59 dir (claims/, results.tsv); default $(dirname S)
  --recovered DIR     recovered/ dir with <Map>/paks (default: <batch>/../../recovered)
Priority: no pak ever and no claim/results line 1 (first); no pak but a claim or a failed result 2; pak present 3 (full); repair 4.  A map in two files is queued once
(the lower priority number wins).  A map that is not an FR-/Blitz map is queued as "blocked: not a Blitz map ...".  Home host: claims/<Map>/owner."""
import os, re, shlex, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import autolib as A
import bq

_LE = A.local_env(("ID_BATCH", "ID_CHECK", "ID_ROOTLESS", "HOST_ALIASES"))   # logical host ids and the names a claim's owner file may carry: from the local file
HOSTS = dict(kv.split("=", 1) for kv in _LE["HOST_ALIASES"].split())
LANE_ENV = {"FINISH_ID", "MAPPORT_WORKER_ID", "MAPPORT_REBAKE_NAV"}


def home_of(batch, m, default):
    try:
        o = open(os.path.join(batch, "claims", m, "owner"), errors="replace").readline()
    except OSError:
        return default
    h = re.search(r"built on (\S+)", o)
    if h:
        return HOSTS.get(h.group(1), default)
    w = re.match(r"[wr](\d+)\b", o)
    if w:
        n = int(w.group(1))
        return _LE["ID_ROOTLESS"] if n >= 77 else _LE["ID_CHECK"] if 20 <= n < 40 else _LE["ID_BATCH"]
    return default


def facts(batch, rec, m):
    pak = os.path.isfile(os.path.join(rec, m, "paks", "%s-Recovered-LinuxNoEditor.pak" % m))
    claim = os.path.isdir(os.path.join(batch, "claims", m))
    res = [r for r in A.read_tsv(os.path.join(batch, "results.tsv"), 6, False) if r[0] == m]
    return pak, claim, bool(res)


def parse_line(l):
    """(map, type, env list) or None"""
    try:
        t = shlex.split(l, comments=False, posix=True)
    except ValueError:
        return None
    if "reconvert_map.sh" not in " ".join(t):
        return None
    env = []
    i = 0
    while i < len(t) and re.match(r"^[A-Z_][A-Z0-9_]*=", t[i]):
        env.append(t[i])
        i += 1
    ix = next((j for j, x in enumerate(t) if x.endswith("reconvert_map.sh")), None)
    if ix is None or ix + 1 >= len(t) or t[ix + 1] in (">", ">>"):
        return None
    return t[ix + 1], ("repair" if "RECONVERT_MODE=repair" in env else "full"), [e for e in env if e.split("=")[0] not in LANE_ENV and e.split("=")[0] != "RECONVERT_MODE"]


def mem_gb(env, typ):
    for e in env:
        m = re.match(r"FINISH_MEM=(\d+)g$", e)
        if m:
            return int(m.group(1))
    return 10 if typ == "repair" else 14


def main(argv):
    a = list(argv)
    S = A.state_dir(bq.opt(a, "--state"))
    batch = bq.opt(a, "--batch", os.path.dirname(S))
    rec = bq.opt(a, "--recovered", os.path.normpath(os.path.join(batch, "..", "..", "recovered")))
    dry = bq.opt(a, "--dry", flag=True)
    firsts, files = [], []
    while "--first-list" in a:
        firsts.append(bq.opt(a, "--first-list"))
    while "--lines" in a:
        i = a.index("--lines")
        files.append((a[i + 1], a[i + 2]))
        del a[i:i + 3]
    jobs, unparsed, covered = {}, [], 0
    for host, f in files:
        for l in (sys.stdin if f == "-" else open(f, errors="replace")).read().splitlines():
            l = l.strip()
            if not l or l.startswith("#"):
                continue
            if "batch59_worker" in l:
                covered += 1
                continue
            p = parse_line(l)
            if not p:
                unparsed.append("%s: %s" % (host, l))
                continue
            m, typ, env = p
            pak, claim, res = facts(batch, rec, m)
            prio = 4 if typ == "repair" else 3 if pak else 2 if (claim or res) else 1
            ty = typ if typ == "repair" else ("full" if (pak or claim or res) else "first")
            row = [str(prio), ty, m, home_of(batch, m, host), str(mem_gb(env, ty)), "import: %s queue of %s" % ("repair" if typ == "repair" else "rerun", host), ";".join(env)]
            if m not in jobs or float(row[0]) < float(jobs[m][0]):
                jobs[m] = row
    for lst in firsts:
        for m in open(lst, errors="replace").read().split():
            if os.path.isdir(os.path.join(batch, "claims", m)) or m in jobs:
                continue
            jobs[m] = ["1", "first", m, _LE["ID_BATCH"], "14", "import: first-list %s" % os.path.basename(lst), ""]
    n = 0
    for m, r in sorted(jobs.items(), key=lambda kv: (float(kv[1][0]), kv[0])):
        blocked = [] if (m.startswith("FR-") or "Blitz" in m) else ["--blocked", "not a Blitz map: waits for the go-ahead"]
        args = ["add", r[0], r[1], m, r[3], r[4], r[5]] + (["--env", r[6]] if r[6] else []) + blocked
        if dry:
            print("would: " + " ".join(shlex.quote(x) for x in args))
            continue
        rc = bq.run(S, args, out=lambda x: print("  " + x))
        n += rc == 0
    if unparsed:
        print("UNPARSED (%d, not queued):" % len(unparsed))
        for u in unparsed:
            print("  " + u[:200])
        if not dry:
            A.write_text(os.path.join(S, "import.unparsed"), "\n".join(unparsed) + "\n")
    print("import: %d jobs %s, %d worker lines covered by --first-list, %d unparsed" % (len(jobs), "queued" if not dry else "found", covered, len(unparsed)))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
