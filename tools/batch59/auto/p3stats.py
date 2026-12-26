"""p3stats.py - what phase 3 has finished, wherever it ran: looks (results.tsv of the check loops), drops and walks (dropq.log / walkq.log headers).
Used by bq.py (a look found for the current pak settles the look job at once) and status.py (per hour and host, and what is still missing).
Where the files are is in the LOCAL host file (hosts.local.env, not in git), nothing here names a host:
  CHECK_RESULTS="<label>=<path> <label>=<ssh target>:<path> ..."   results.tsv of every check loop; a target with a colon before the path is read by ssh (cached)
  CHECK_DROPQ=<path> CHECK_WALKQ=<path>                           the drop / walk result logs ("== <utc> <map> <run> pak=<md5> [host=<h> ...]" header lines)
Without CHECK_DROPQ / CHECK_WALKQ the logs are taken from <S>/../../../verify59-n3/floor3 (old layout).  A remote file that cannot be read keeps its last cached copy."""
import os, re, subprocess, time
import autolib as A

CACHE_S = 120            # a remote results file is fetched at most this often by status.py; bq.py reads the cache only


def _spec(S):
    try:
        env = A.local_env()
    except SystemExit:
        env = {}
    return tuple(os.environ.get(k) or env.get(k, "") for k in ("CHECK_RESULTS", "CHECK_DROPQ", "CHECK_WALKQ"))


def _remote(entry):
    """'target:/path' -> (target, path); a plain path -> (None, path)"""
    m = re.match(r"^([^/:]+):(/.*)$", entry)
    return (m.group(1), m.group(2)) if m else (None, entry)


def result_rows(S, fetch=False):
    """every row of every results.tsv: dicts map, verdict, loaded, utc, host (host column, else the file's label)"""
    rows = []
    cd = os.path.join(S, "p3stats.cache")
    for item in _spec(S)[0].split():
        if "=" not in item:
            continue
        label, ent = item.split("=", 1)
        tgt, path = _remote(ent)
        if tgt:
            os.makedirs(cd, exist_ok=True)
            cf = os.path.join(cd, re.sub(r"\W", "_", label) + ".tsv")
            if fetch and (not os.path.exists(cf) or time.time() - os.path.getmtime(cf) > CACHE_S):
                try:
                    r = subprocess.run(["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=10", tgt, "cat " + path], capture_output=True, timeout=40)
                    if r.returncode == 0 and r.stdout:
                        open(cf + ".new", "wb").write(r.stdout)
                        os.replace(cf + ".new", cf)
                except (subprocess.TimeoutExpired, OSError):
                    pass
            path = cf
        try:
            lines = open(path, errors="replace").read().split("\n")
        except OSError:
            continue
        for l in lines[1:]:
            f = l.split("\t")
            if len(f) < 9 or not f[8].endswith("Z"):
                continue
            rows.append({"map": f[0], "verdict": f[1], "loaded": f[2], "missing": f[3], "utc": f[8], "host": (f[11] if len(f) > 11 and f[11] not in ("", "-") else label)})
    return rows


def log_rows(S, kind):
    """(utc, map, host) of every finished drop / walk (header lines of dropq.log / walkq.log); no host= means the p3 worker"""
    _, dq, wq = _spec(S)
    p = (dq if kind == "drop" else wq) or os.path.join(S, "..", "..", "..", "verify59-n3", "floor3", "dropq.log" if kind == "drop" else "walkq.log")
    out = []
    try:
        for l in open(p, errors="replace"):
            m = re.match(r"^== (\d{4}-\d\d-\d\dT[\d:]+Z) (\S+) \S+ pak=\S+(?: host=(\S+))?", l)
            if m:
                out.append((m.group(1), m.group(2), m.group(3) or "worker"))
    except OSError:
        pass
    return out


def found_looks(S, cur, fetch=False):
    """map -> (utc, host) of a look that is newer than the map's CURRENT pak (test.queue built_utc) and that release_map.py would accept as the client check:
    loaded, verdict PASS or WARN, nothing missing (2026-12-26: Hydrodam missing=1 and RiverCity missing=8 settled a look job that the release tool then rejected)"""
    got = {}
    for r in result_rows(S, fetch):
        c = cur.get(r["map"])
        if c and r["loaded"] == "1" and r["verdict"] in ("PASS", "WARN") and r["missing"] in ("0", "-") and r["utc"] > c["built_utc"] and r["utc"] > got.get(r["map"], ("", ""))[0]:
            got[r["map"]] = (r["utc"], r["host"])
    return got


def found_logs(S, kind, cur):
    got = {}
    for u, m, h in log_rows(S, kind):
        c = cur.get(m)
        if c and u > c["built_utc"] and u > got.get(m, ("", ""))[0]:
            got[m] = (u, h)
    return got


def per_hour(S, now, fetch=False):
    """{(host, kind): (last hour, last 6 hours)} over looks, drops and walks"""
    t = {}
    ev = [(r["utc"], r["host"], "look") for r in result_rows(S, fetch)] + [(u, h, k) for k in ("drop", "walk") for u, _, h in log_rows(S, k)]
    for u, h, k in ev:
        a = now - A.parse_utc(u)
        if 0 <= a <= 6 * 3600:
            x = t.setdefault((h, k), [0, 0])
            x[1] += 1
            x[0] += a <= 3600
    return t


def section(S, now, build_maps, p3_maps, cur):
    """status.py lines: finished per hour and host, and the maps without a build queue row that still lack a kind for their current pak"""
    L = ["", "## Phase 3 finished (looks, drops, walks), wherever they ran", ""]
    t = per_hour(S, now, fetch=True)
    if t:
        L += ["| host | kind | last hour | last 6 hours |", "|---|---|---|---|"]
        for (h, k), (a, b) in sorted(t.items()):
            L.append("| %s | %s | %d | %d |" % (h, k, a, b))
        for k in ("look", "drop", "walk"):
            L.append("- %s, all hosts: last hour %d, last 6 hours %d" % (k, sum(v[0] for (h, kk), v in t.items() if kk == k), sum(v[1] for (h, kk), v in t.items() if kk == k)))
    else:
        L.append("- nothing finished in the last 6 hours (or no CHECK_RESULTS in the local host file)")
    have = {"look": found_looks(S, cur), "drop": found_logs(S, "drop", cur), "walk": found_logs(S, "walk", cur)}
    cand = [m for m in p3_maps if m in cur and m not in build_maps]
    L += ["", "Maps on phase3.list without a build queue row that still lack a kind for their CURRENT pak (a result newer than the pak counts):", ""]
    for k in ("look", "drop", "walk"):
        miss = [m for m in cand if m not in have[k]]
        L.append("- %s: %d of %d lack it: %s" % (k, len(miss), len(cand), ", ".join(miss[:40]) + (" ..." if len(miss) > 40 else "") if miss else "none"))
    return L
