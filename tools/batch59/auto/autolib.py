"""autolib.py - shared helpers of the auto pipeline (bq.py, route.py, status.py, sync_tests.py).  Plain stdlib.
State dir S (default /mnt/nvme/ut4/mapport/work-mapport/batch59/auto, or $AUTO_STATE).  Every write of a table is a temp file + rename in
the same dir (a reader never sees half a file); every append is ONE os.write with O_APPEND; every reader ignores a last line that has no newline
or too few columns (a half-written line), and says so on stderr instead of failing."""
import contextlib, fcntl, os, re, shlex, sys, time

DEFAULT_S = "/mnt/nvme/ut4/mapport/work-mapport/batch59/auto"
MAP_RX = re.compile(r"^[A-Za-z0-9_+][A-Za-z0-9_.+-]*$")      # map_name_ok.sh: A-Za-z0-9_.+- , not starting with '-' or '.'


def local_dir():
    """directory of the LOCAL host file (hosts.local.env, not in git): $MAPPORT_LOCAL, ../local (repo: tools/batch59/local; host: <work dir>/local), ./local,
    ~/.config/ut4-map-converter/local.  None when there is none."""
    here = os.path.dirname(os.path.abspath(__file__))
    for d in (os.environ.get("MAPPORT_LOCAL"), os.path.join(here, "..", "local"), os.path.join(here, "local"),
              os.path.expanduser("~/.config/ut4-map-converter/local")):
        if d and os.path.isfile(os.path.join(d, "hosts.local.env")):
            return os.path.normpath(d)
    return None


def local_env(need=()):
    """the KEY=VALUE pairs of hosts.local.env (real host ids, ssh targets, users); the process environment wins.  Stops with a clear message when the
    file is missing, or a key of `need` is empty (the logical host ids come from there, never from code)."""
    d = local_dir()
    env = {}
    if d:
        for line in open(os.path.join(d, "hosts.local.env"), errors="replace"):
            for tok in shlex.split(line, comments=True, posix=True):
                if "=" in tok:
                    k, v = tok.split("=", 1)
                    env[k] = v
    for k in list(env):
        if os.environ.get(k):
            env[k] = os.environ[k]
    if need and not d:
        raise SystemExit("%s: the local host file hosts.local.env is missing (copy tools/batch59/local/hosts.local.env.example to tools/batch59/local/hosts.local.env "
                         "and fill it in; or set MAPPORT_LOCAL=<dir>).  It is not in git." % os.path.basename(sys.argv[0]))
    for k in need:
        if not env.get(k):
            raise SystemExit("%s: %s is not set in %s/hosts.local.env" % (os.path.basename(sys.argv[0]), k, d))
    return env


def state_dir(arg=None):
    s = arg or os.environ.get("AUTO_STATE") or DEFAULT_S
    os.makedirs(s, exist_ok=True)
    return s


def utc(t=None):
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t if t is not None else time.time()))


def parse_utc(s):
    try:
        return time.mktime(time.strptime(s, "%Y-%m-%dT%H:%M:%SZ")) - time.timezone
    except Exception:
        return 0.0


def clean(x):
    return re.sub(r"[\t\r\n]+", " ", str(x))


@contextlib.contextmanager
def lock(S, name="bq.lock"):
    fd = os.open(os.path.join(S, name), os.O_CREAT | os.O_RDWR, 0o664)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        yield
    finally:
        os.close(fd)


def read_tsv(path, ncols=1, warn=True):
    """rows (lists of str) of a TSV; '#' lines and blank lines skipped; a last line without newline, and any line with fewer than ncols
    columns, is ignored (half-written)"""
    rows = []
    try:
        data = open(path, encoding="utf-8", errors="replace").read()
    except OSError:
        return rows
    lines = data.split("\n")
    tail = lines.pop()                      # text after the last newline: a line that is not finished
    if tail.strip() and warn:
        sys.stderr.write("autolib: %s: ignoring unfinished last line %r\n" % (path, tail[:60]))
    for l in lines:
        if not l.strip() or l.startswith("#"):
            continue
        c = l.split("\t")
        if len(c) < ncols:
            if warn:
                sys.stderr.write("autolib: %s: ignoring short line %r\n" % (path, l[:60]))
            continue
        rows.append(c)
    return rows


def write_tsv(path, rows, header=None):
    tmp = "%s.tmp.%d" % (path, os.getpid())
    with open(tmp, "w", encoding="utf-8") as f:
        if header:
            f.write("#" + "\t".join(header) + "\n")
        for r in rows:
            f.write("\t".join(clean(x) for x in r) + "\n")
        f.flush()
        os.fsync(f.fileno())
    os.rename(tmp, path)


def write_text(path, text):
    tmp = "%s.tmp.%d" % (path, os.getpid())
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(text)
        f.flush()
        os.fsync(f.fileno())
    os.rename(tmp, path)


def append_line(path, fields):
    line = ("\t".join(clean(x) for x in fields) if isinstance(fields, (list, tuple)) else clean(fields)) + "\n"
    fd = os.open(path, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o664)
    try:
        os.write(fd, line.encode("utf-8"))
    finally:
        os.close(fd)


def table(path, names, ncols=None):
    """rows as dicts keyed by names (missing columns '')"""
    out = []
    for c in read_tsv(path, ncols or len(names)):
        c = c + [""] * (len(names) - len(c))
        out.append(dict(zip(names, c[:len(names)])))
    return out


# fault classes: classes.tsv next to this file (or $AUTO_CLASSES): class, route (phase3|trouble), rebuild (full|repair|none), mark, note
CLASS_COLS = ["class", "route", "rebuild", "mark", "note"]


def classes(path=None):
    p = path or os.environ.get("AUTO_CLASSES") or os.path.join(os.path.dirname(os.path.abspath(__file__)), "classes.tsv")
    return {r["class"]: r for r in table(p, CLASS_COLS, 3)}


TEST_COLS = ["map", "pak", "sha256", "commit", "built_utc"]


def current_paks(S):
    """map -> last test.queue row (the map's current pak)"""
    cur = {}
    for r in table(os.path.join(S, "test.queue"), TEST_COLS, 5):
        cur[r["map"]] = r
    return cur
