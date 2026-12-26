#!/usr/bin/env python3
"""status_public.py - makes the public status file (ut4-map-sources docs/data/status-59.json, written by publish_ready.sh) free of private details.

Every string of a map entry is cleaned: host names, ssh users, private addresses and absolute paths become neutral ids or are dropped.
  host-a batch host, host-b check host, host-c test host, host-d rootless host, host-e lent host   (a name that belongs to no group: "host")
Map names, check results, sha256 and dates are not touched.  The ready records themselves stay as they are (other scripts read real paths from them).
This file names NO real host, user or address.  The real names come from the local host file hosts.local.env (not in git; same lookup as hostenv.sh /
private_scan.py: $UT4MC_LOCAL, $MAPPORT_LOCAL, <dir>/tools/batch59/local, <dir>/local, ~/.config/ut4-map-converter/local): ID_*, NAME_*, SSH_*,
H_<id>_SSH, HOST_ALIASES (names -> group), PRIVATE_NAMES/USERS/WORDS/PATHS.  Without the file only the generic patterns work: private IPv4 ranges,
user@host, host:/abs/path, /mnt/... /home/... /Users/... C:\\Users\\... paths.

  status_public.py IN.json [OUT.json]     clean a status file (stdout when no OUT); exit 1 when something private is still left after cleaning
  import status_public; status_public.sanitize(obj)  /  status_public.leaks(obj) -> [kind, ...]
"""
import json, os, re, shlex, sys

HERE = os.path.dirname(os.path.abspath(__file__))
GROUPS = {"BATCH": "host-a", "CHECK": "host-b", "TEST": "host-c", "ROOTLESS": "host-d", "LENT": "host-e"}
UNKNOWN = "host"
PATHWORD = "(?:mnt|home|Users|media|srv|opt|data|nix|root|run|var|tmp|net|Volumes)"
IPV4 = (r"(?<![\d.])(?:192\.168\.\d{1,3}\.\d{1,3}|10\.\d{1,3}\.\d{1,3}\.\d{1,3}|172\.(?:1[6-9]|2\d|3[01])\.\d{1,3}\.\d{1,3}"
        r"|100\.(?:6[4-9]|[7-9]\d|1[01]\d|12[0-7])\.\d{1,3}\.\d{1,3}|169\.254\.\d{1,3}\.\d{1,3})(?![\d])")
ABSPATH = r"(?<![A-Za-z0-9_.%}\)-])/" + PATHWORD + r"/[^\s;,)\"'<>|]*"
WINPATH = r"[A-Za-z]:\\+(?:Users|ut4|Windows|Program Files)[^\s;,)\"'<>|]*"
DROP_KEYS = {"host", "hosts", "ssh", "user", "users", "path", "paths", "paks_dir", "pak_path", "bundle_path", "bundle_dir", "mapsrc_path", "report_path"}
PLACE = "[path]"
IP_RX, ABS_RX, WIN_RX = re.compile(IPV4), re.compile(ABSPATH), re.compile(WINPATH)
# host:/abs/path (optionally user@host:...), user@host (host without a dot: an e-mail address is left alone)
HOSTPATH_RX = re.compile(r"(?<![A-Za-z0-9_.-])((?:[A-Za-z0-9_.-]+@)?[A-Za-z0-9_.-]+):/" + PATHWORD + r"/[^\s;,)\"'<>|]*")
USERHOST_RX = re.compile(r"(?<![A-Za-z0-9_.@-])([A-Za-z_][A-Za-z0-9_.-]*)@(" + IPV4 + r"|[A-Za-z0-9][A-Za-z0-9-]*)(?![A-Za-z0-9_.@-])")


def find_local():
    for d in (os.environ.get("UT4MC_LOCAL"), os.environ.get("MAPPORT_LOCAL"), os.path.join(HERE, "tools", "batch59", "local"), os.path.join(HERE, "local"),
              os.path.expanduser("~/.config/ut4-map-converter/local")):
        if d and os.path.isfile(os.path.join(d, "hosts.local.env")):
            return os.path.join(d, "hosts.local.env")
    return None


def parse_env(path):
    env = {}
    for line in open(path, errors="replace"):
        try:
            toks = shlex.split(line, comments=True, posix=True)
        except ValueError:
            continue
        for t in toks:
            if "=" in t:
                k, v = t.split("=", 1); env[k] = v
    return env


class Rules:
    def __init__(self, env=None, source=None):
        self.source = source; self.names = {}; self.users = set(); self.paths = set(); self.words = set()
        env = env or {}
        def add(n, gid):
            if n and len(n) >= 4 and not n.startswith("/") and (n.lower() not in self.names or gid != UNKNOWN):
                self.names[n.lower()] = gid
        def host_of(v):
            u, _, h = v.rpartition("@")
            if u: self.users.add(u)
            return h
        for g, gid in GROUPS.items():                                   # the five logical hosts
            for k in ("ID_" + g, "NAME_" + g):
                add(env.get(k), gid)
            for k in ("SSH_" + g, "SSH_" + g + "_LAN"):
                if env.get(k): add(host_of(env[k]), gid)
        for k, v in env.items():                                        # H_<id>_SSH: the group of the name it points at, else unknown
            m = re.match(r"H_(.+)_SSH$", k)
            if m and v:
                h = host_of(v); gid = self.names.get(h.lower(), UNKNOWN)
                add(h, gid); add(m.group(1), gid)
        for kv in env.get("HOST_ALIASES", "").split():                  # name=name pairs: both names belong to the group of the one that is known
            parts = [p for p in kv.split("=") if p]
            gid = next((self.names[p.lower()] for p in parts if p.lower() in self.names and self.names[p.lower()] != UNKNOWN), UNKNOWN)
            for p in parts: add(p, gid)
        for n in env.get("PRIVATE_NAMES", "").split(): add(n, self.names.get(n.lower(), UNKNOWN))
        self.users.update(env.get("PRIVATE_USERS", "").split()); self.users = {u for u in self.users if len(u) >= 3}
        self.words.update(env.get("PRIVATE_WORDS", "").split()); self.paths.update(env.get("PRIVATE_PATHS", "").split())
        alt = sorted(self.names, key=len, reverse=True)
        self.name_rx = re.compile("(?<![A-Za-z0-9])(?:" + "|".join(re.escape(n) for n in alt) + ")(?![A-Za-z0-9])", re.I) if alt else None
        self.user_rx = re.compile("(?<![A-Za-z0-9_.-])(?:" + "|".join(re.escape(u) for u in sorted(self.users, key=len, reverse=True)) + r")@", re.I) if self.users else None
        self.word_rx = re.compile("(?<![A-Za-z0-9_])(?:" + "|".join(re.escape(w) for w in sorted(self.words, key=len, reverse=True)) + ")(?![A-Za-z0-9_])", re.I) if self.words else None
        self.path_rx = re.compile("|".join(re.escape(p) + r"[^\s;,)\"'<>|]*" for p in sorted(self.paths, key=len, reverse=True))) if self.paths else None
        self.userpath_rx = (re.compile(r"/(?:home|Users)/(?:" + "|".join(re.escape(u) for u in self.users) + r")(?![A-Za-z0-9_.-])[^\s;,)\"'<>|]*", re.I)
                            if self.users else None)

    def id_of(self, token):
        token = token.rpartition("@")[2]
        return self.names.get(token.lower(), UNKNOWN)

    def clean(self, s):
        s = HOSTPATH_RX.sub(lambda m: self.id_of(m.group(1)), s)             # "host:/mnt/.../report.html" -> "host-b"
        if self.path_rx: s = self.path_rx.sub(PLACE, s)
        if self.userpath_rx: s = self.userpath_rx.sub(PLACE, s)
        s = ABS_RX.sub(PLACE, s); s = WIN_RX.sub(PLACE, s)
        s = USERHOST_RX.sub(lambda m: self.id_of(m.group(2)), s)
        if self.user_rx: s = self.user_rx.sub("", s)                         # a known user in front of anything else: "user@x" -> "x"
        s = IP_RX.sub(lambda m: self.names.get(m.group(0).lower(), UNKNOWN), s)
        if self.name_rx: s = self.name_rx.sub(lambda m: self.names[m.group(0).lower()], s)
        if self.word_rx: s = self.word_rx.sub("[removed]", s)
        return s

    def leaks(self, s):
        out = []
        if IP_RX.search(s): out.append("private address")
        if ABS_RX.search(s) or WIN_RX.search(s): out.append("absolute path")
        if re.search(r"(?<![A-Za-z0-9_.@-])[A-Za-z_][A-Za-z0-9_.-]*@[A-Za-z0-9][A-Za-z0-9-]*(?![A-Za-z0-9_.@-])", s): out.append("user@host")
        if self.name_rx and any(self.names[m.group(0).lower()] != m.group(0).lower() for m in self.name_rx.finditer(s)): out.append("host name")
        if self.word_rx and self.word_rx.search(s): out.append("private word")
        if self.path_rx and self.path_rx.search(s): out.append("private path")
        return out


def rules(local=None):
    f = local or find_local()
    return Rules(parse_env(f), f) if f else Rules(None, None)


def sanitize(obj, r=None):
    r = r or rules()
    if isinstance(obj, str): return r.clean(obj)
    if isinstance(obj, list): return [sanitize(v, r) for v in obj]
    if isinstance(obj, dict): return {k: sanitize(v, r) for k, v in obj.items() if k not in DROP_KEYS}
    return obj


def leaks(obj, r=None, _p=""):
    r = r or rules(); out = []
    if isinstance(obj, str): out += ["%s: %s" % (_p, k) for k in r.leaks(obj)]
    elif isinstance(obj, list):
        for i, v in enumerate(obj): out += leaks(v, r, "%s[%d]" % (_p, i))
    elif isinstance(obj, dict):
        for k, v in obj.items(): out += leaks(v, r, _p + "/" + str(k))
    return out


def main(argv):
    if not argv or argv[0] in ("-h", "--help"):
        print(__doc__); return 2
    r = rules(); doc = sanitize(json.load(open(argv[0])), r)
    if not r.source: print("NOTE: no local host file (hosts.local.env): only the generic patterns were applied", file=sys.stderr)
    left = leaks(doc, r)
    if left:
        print("status_public: still private after cleaning: " + "; ".join(left[:10]), file=sys.stderr)
    text = json.dumps(doc, indent=1, sort_keys=True) + "\n"
    if len(argv) > 1: open(argv[1], "w").write(text)
    else: sys.stdout.write(text)
    return 1 if left else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
