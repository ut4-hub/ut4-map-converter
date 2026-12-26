#!/usr/bin/env python3
"""private_scan.py - refuses private network/host/user details in git.  This file names NO host, user or address: the real names are read from the
local host file (hosts.local.env: ID_*, SSH_*, H_*_SSH, HOST_ALIASES, NAME_*, PRIVATE_NAMES/USERS/WORDS/PATHS; not in git), besides the generic patterns.

  private_scan.py --tree [--root DIR]      every tracked file of the checkout in DIR (cwd); without a git repository (git archive): every file below DIR
  private_scan.py --pre-push               git pre-push hook mode (stdin: "<local ref> <local sha> <remote ref> <remote sha>" lines): for every pushed tip
                                           (a) its FILES, (b) the ADDED lines and (c) the MESSAGES and the author / committer NAMES of the commits that are pushed.  A tip violation that the
                                           remote's old tip already has (same line text) is tolerated, so a push that only removes such lines is never blocked
                                           (PRIVATE_SCAN_STRICT=1: no tolerance).  A new branch is checked in full.
  private_scan.py --stdin NAME             the text on stdin (for tests)
Generic patterns: private IPv4 ranges (192.168/16, 10/8, 172.16/12, 100.64/10, 169.254/16), /home/<name>, /Users/<name>, C:\\Users\\<name> (placeholder names such as
user, name, you, ut are allowed).  Local file missing: only the generic patterns are checked, and it says so.  Output names file, line and the kind of
match only, never the matched text.  Exit 0 = clean, 1 = found."""
import os, re, shlex, subprocess, sys

PLACEHOLDER = r"(?:user|users|USER|name|username|you|me|ut|runner|nobody|root|example|foo|x|<[^>]*>|\$[^/]*|\{[^}]*\}|%[^/]*|\*|\.\.\.)"
GENERIC = [
    ("private mail address", r"[A-Za-z0-9._%%+-]+@(?:gmail|googlemail|icloud|outlook|hotmail)\.com(?![A-Za-z0-9.-])" % ()),
    ("private IPv4 192.168/16", r"(?<![\d.])192\.168\.\d{1,3}\.\d{1,3}(?![\d])"),
    ("private IPv4 10/8", r"(?<![\d.])10\.\d{1,3}\.\d{1,3}\.\d{1,3}(?![\d])"),
    ("private IPv4 172.16/12", r"(?<![\d.])172\.(?:1[6-9]|2\d|3[01])\.\d{1,3}\.\d{1,3}(?![\d])"),
    ("shared/CGNAT IPv4 100.64/10", r"(?<![\d.])100\.(?:6[4-9]|[7-9]\d|1[01]\d|12[0-7])\.\d{1,3}\.\d{1,3}(?![\d])"),
    ("link-local IPv4 169.254/16", r"(?<![\d.])169\.254\.\d{1,3}\.\d{1,3}(?![\d])"),
    ("home directory /home/<name>", r"(?<![A-Za-z0-9_.%%}\)-])/home/(?!%s(?![A-Za-z0-9_.-]))[A-Za-z0-9_][A-Za-z0-9_.-]*" % PLACEHOLDER),
    ("home directory /Users/<name>", r"(?<![A-Za-z0-9_.%%}\)-])/Users/(?!%s(?![A-Za-z0-9_.-]))[A-Za-z0-9_][A-Za-z0-9_.-]*" % PLACEHOLDER),
    ("home directory C:\\Users\\<name>", r"[A-Za-z]:\\+Users\\+(?!%s(?![A-Za-z0-9_.-]))[A-Za-z0-9_][A-Za-z0-9_.-]*" % PLACEHOLDER),
]


# author and committer names that may stand in a pushed commit: the public project account and the web interface; anything else (a real name, a host's default) is refused
AUTHORS = ("itpick", "GitHub")


def find_local(root):
    for d in (os.environ.get("UT4MC_LOCAL"), os.environ.get("MAPPORT_LOCAL"), os.path.join(root, "tools", "batch59", "local"),
              os.path.expanduser("~/.config/ut4-map-converter/local")):
        if d and os.path.isfile(os.path.join(d, "hosts.local.env")):
            return d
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
                k, v = t.split("=", 1)
                env[k] = v
    return env


def local_patterns(root):
    """([(kind, compiled regex)], local dir or None)"""
    d = find_local(root)
    if not d:
        return [], None
    env = parse_env(os.path.join(d, "hosts.local.env"))
    names, users, words, paths = set(), set(), set(), set()
    for k, v in env.items():
        if not v:
            continue
        if k.startswith("ID_") or k.startswith("NAME_"):
            names.add(v)
        elif k.startswith("SSH_") or (k.startswith("H_") and k.endswith("_SSH")):
            u, _, h = v.rpartition("@")
            if u:
                users.add(u)
            if h:
                names.add(h)
        elif k == "HOST_ALIASES":
            for kv in v.split():
                names.update(kv.split("=", 1))
        elif k == "PRIVATE_NAMES":
            names.update(v.split())
        elif k == "PRIVATE_USERS":
            users.update(v.split())
        elif k == "PRIVATE_WORDS":
            words.update(v.split())
        elif k == "PRIVATE_PATHS":
            paths.update(v.split())
        elif k.startswith("H_") and k.endswith("_CLONE") or k.endswith("_WORK"):
            pass
    pats = []
    for n in sorted(names, key=len, reverse=True):
        if len(n) >= 4 and not n.startswith("/"):
            pats.append(("private host name", re.compile(r"(?<![A-Za-z0-9])" + re.escape(n) + (r"(?![0-9])" if n[-1].isdigit() else ""), re.I)))
    for u in sorted(users):
        if len(u) >= 3:
            e = re.escape(u)
            pats.append(("private user name", re.compile(r"(?<![A-Za-z0-9_.-])" + e + r"@|/home/" + e + r"(?![A-Za-z0-9_.-])|/Users/" + e + r"(?![A-Za-z0-9_.-])", re.I)))
    for w in sorted(words):
        pats.append(("private word", re.compile(r"(?<![A-Za-z0-9_])" + re.escape(w) + r"(?![A-Za-z0-9_])", re.I)))
    for p in sorted(paths):
        pats.append(("private path", re.compile(re.escape(p))))
    return pats, d


class Scanner:
    def __init__(self, root):
        self.generic = [(k, re.compile(p)) for k, p in GENERIC]
        self.local, self.local_dir = local_patterns(root)
        self.pats = self.generic + self.local

    def note(self):
        if self.local_dir:
            return "local host file used: %d name patterns plus the generic ones" % len(self.local)
        return "NOTE: no local host file (hosts.local.env) found: only the GENERIC patterns were checked (private IP ranges, /home/<name>, /Users/<name>)"

    def line(self, text):
        return [k for k, rx in self.pats if rx.search(text)]

    def text(self, text):
        """[(lineno, kind, line text)]"""
        out = []
        for i, l in enumerate(text.split("\n"), 1):
            for k in self.line(l):
                out.append((i, k, l))
        return out


def is_binary(b):
    return b"\0" in b[:8192]


def git(args, root, inp=None):
    return subprocess.run(["git"] + args, cwd=root, capture_output=True, input=inp)


def tree_files(root):
    """[(path, bytes)] of the tracked files, or of every file below root when there is no git repository"""
    r = git(["ls-files", "-z"], root)
    out = []
    if r.returncode == 0:
        for p in r.stdout.split(b"\0"):
            p = p.decode("utf-8", "replace")
            if p and os.path.isfile(os.path.join(root, p)):
                out.append((p, open(os.path.join(root, p), "rb").read()))
        return out
    for dp, dn, fn in os.walk(root):
        dn[:] = [d for d in dn if d != ".git"]
        for f in fn:
            fp = os.path.join(dp, f)
            if os.path.isfile(fp) and not os.path.islink(fp):
                out.append((os.path.relpath(fp, root), open(fp, "rb").read()))
    return out


def rev_files(root, sha):
    r = git(["ls-tree", "-r", "-z", "--full-tree", sha], root)
    ents = [e for e in r.stdout.split(b"\0") if e]
    out = []
    if not ents:
        return out
    shas = []
    for e in ents:
        meta, _, path = e.partition(b"\t")
        m = meta.split()
        if m[1] == b"blob" and m[0] != b"120000":
            shas.append((path.decode("utf-8", "replace"), m[2]))
    p = subprocess.run(["git", "cat-file", "--batch"], cwd=root, input=b"".join(s + b"\n" for _, s in shas), capture_output=True)
    buf, i = p.stdout, 0
    for path, s in shas:
        j = buf.index(b"\n", i); hdr = buf[i:j].split(); n = int(hdr[2]); out.append((path, buf[j + 1:j + 1 + n])); i = j + 1 + n + 1
    return out


def scan_files(sc, files):
    """[(path, lineno, kind, line)]"""
    bad = []
    for path, data in files:
        if is_binary(data) or len(data) > 20_000_000:
            continue
        t = data.decode("utf-8", "replace")
        for k in sc.line(path):
            bad.append((path, 0, k + " (in the file name)", path))
        for i, k, l in sc.text(t):
            bad.append((path, i, k, l))
    return bad


def report(bad, what):
    for path, i, k, _ in bad:
        sys.stderr.write("private_scan: %s: %s:%s: %s\n" % (what, path, i if i else "-", k))


def cmd_tree(root):
    sc = Scanner(root)
    bad = scan_files(sc, tree_files(root))
    files = sorted(set(b[0] for b in bad))
    report(bad, "tracked file")
    print("private_scan --tree: %d match(es) in %d file(s); %s" % (len(bad), len(files), sc.note()))
    return 1 if bad else 0


def cmd_pre_push(root):
    sc = Scanner(root)
    strict = os.environ.get("PRIVATE_SCAN_STRICT") == "1"
    Z = "0" * 40
    status = 0
    for l in sys.stdin.read().splitlines():
        f = l.split()
        if len(f) < 4:
            continue
        lref, lsha, rref, rsha = f[:4]
        if lsha == Z:
            continue                                   # a deletion
        # (a) the files of the pushed tip; tolerated: a line that the remote's old tip already has
        old = set()
        if rsha != Z and not strict and git(["cat-file", "-e", rsha + "^{commit}"], root).returncode == 0:
            for _, _, _, ln in scan_files(sc, rev_files(root, rsha)):
                old.add(ln.strip())
        tip = [b for b in scan_files(sc, rev_files(root, lsha)) if b[3].strip() not in old]
        # (b)+(c) the commits being pushed: added lines and messages
        rng = [lsha, "--not", rsha] if rsha != Z else [lsha, "--not", "--remotes"]
        commits = git(["rev-list"] + rng, root).stdout.decode().split()
        added = []
        for c in commits:
            for who, n in zip(("author", "committer"), git(["log", "-1", "--format=%an%n%cn", c], root).stdout.decode("utf-8", "replace").split("\n")):
                if n not in AUTHORS and not n.endswith("[bot]"):
                    added.append(("commit %s" % c[:10], 0, "%s name is not the project account (git config user.name)" % who, ""))
            msg = git(["log", "-1", "--format=%B", c], root).stdout.decode("utf-8", "replace")
            for i, k, ln in sc.text(msg):
                added.append(("commit %s message" % c[:10], i, k, ln))
            d = git(["show", "--format=", "-U0", "--no-color", "--no-ext-diff", c], root).stdout.decode("utf-8", "replace")
            fn = ""
            for ln in d.split("\n"):
                if ln.startswith("+++ "):
                    fn = ln[6:] if ln.startswith("+++ b/") else ln[4:]
                elif ln.startswith("+") and not ln.startswith("+++"):
                    for k in sc.line(ln[1:]):
                        added.append(("commit %s adds to %s" % (c[:10], fn), 0, k, ln))
        if tip or added:
            sys.stderr.write("private_scan: push of %s to %s REFUSED\n" % (lref, rref))
            report(tip, "files of the pushed tip")
            report(added, "pushed commits")
            status = 1
    if status:
        sys.stderr.write("private_scan: replace the real hosts/users/addresses/paths by neutral ones (host-a, user@host-a, /path/to/work); they belong in "
                         "tools/batch59/local/ (git-ignored).  %s\n" % sc.note())
    return status


def main():
    a = sys.argv[1:]
    root = os.getcwd()
    if "--root" in a:
        root = os.path.abspath(a[a.index("--root") + 1])
    if "--tree" in a:
        return cmd_tree(root)
    if "--pre-push" in a:
        r = git(["rev-parse", "--show-toplevel"], root)
        return cmd_pre_push(r.stdout.decode().strip() or root)
    if "--stdin" in a:
        sc = Scanner(root); bad = sc.text(sys.stdin.read())
        for i, k, _ in bad:
            print("line %d: %s" % (i, k))
        return 1 if bad else 0
    sys.stderr.write(__doc__ + "\n")
    return 2


if __name__ == "__main__":
    sys.exit(main())
