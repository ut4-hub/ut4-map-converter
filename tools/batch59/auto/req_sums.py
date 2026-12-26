#!/usr/bin/env python3
"""req_sums.py -- the release IN FORCE: which scripts a build lane may start a job with.

  req_sums.py write --commit <C> --clone <repo> --work <work dir> --clone-run <dir> --out <file> [--list] [--force]
      After a COMPLETE install: sums of the files a job runs (the converter, reconvert/convert/push scripts, the clone-run files, and what they call,
      found from the entry scripts at the commit; held-back files of tools/batch59/drift_ok.tsv and test files left out).  Refuses (rc 2) while a live file here
      differs from the commit or is missing: the release in force is written only when this host is whole (--force writes anyway, --list only prints the set).
      File format: one line per file  <commit>TAB<repo path>TAB<sha256 of the content>  (lines starting with # are comments).
  req_sums.py check --sums <file|-> --work <work dir> [--clone-run <dir>] [--host <label>] [--optional <repo path prefix>]... [--required <repo path>]...
      Compares the live files with the sums, read-only, no git needed (lines starting with # are skipped).  Prints ONE line and exits
        0  "SCRIPT-DRIFT <host> 0 files: in line with <commit>"
        1  "SCRIPT-DRIFT <host> <n> files: <names>"          (a missing file counts, name is followed by (missing))
      --optional PREFIX: a host that never gets a part of the release (the lent laptop has no tools/batch59/auto/ except autolib.py): a file under PREFIX that is MISSING here is not
      drift; one that is present is still compared.  --required PATH takes an exact path back out of an --optional prefix (a missing one counts again).
        2  "SCRIPT-DRIFT <host> NA required.sums unreadable or empty: ..."   (a broken check must not stop the hosts: the caller goes on building)
"""
import argparse, hashlib, os, re, socket, subprocess, sys

CLONE_RUN = ("ready_record.py", "batch59_worker.sh", "batch59_worker_remote.sh", "batch59_remote_lib.sh", "build_from_mapsrc.sh", "mapsrc.py",
             "stage_handoff.sh", "map_aliases.json", "map_name_ok.sh")
ENTRY = ("convert_map.sh", "rebake.sh", "tools/batch59/reconvert_map.sh", "tools/batch59/batch59_push_job.sh", "run_editor.sh", "job_scripts.sh",
         "finish_map2.sh", "class_registry.json") + CLONE_RUN


def live_path(repo_path, work, clone_run):
    """where the installer puts a repository file on a host"""
    b = os.path.basename(repo_path)
    if b in CLONE_RUN and repo_path.count("/") <= 1 and not repo_path.startswith(("gates/", "tools/")):      # top level, or a folder of runtime.sh: the run folder is flat
        return os.path.join(clone_run, b) if clone_run else None
    if repo_path.startswith("gates/"):
        return os.path.join(work, repo_path)
    if repo_path.startswith("tools/batch59/auto/"):
        return os.path.join(work, "auto", b)
    return os.path.join(work, b)


def sha256_file(p):
    try:
        with open(p, "rb") as f:
            return hashlib.sha256(f.read()).hexdigest()
    except OSError:
        return None


def git(clone, *a, raw=False):
    r = subprocess.run(["git", "-C", clone] + list(a), capture_output=True)
    if r.returncode != 0:
        raise RuntimeError("git %s: %s" % (" ".join(a[:2]), r.stderr.decode(errors="replace").strip()[:200]))
    return r.stdout if raw else r.stdout.decode(errors="replace")


def release_set(clone, commit, entry=ENTRY):
    """{repo path: bytes} of the files a job runs, found from the entry scripts"""
    tree = set(l for l in git(clone, "ls-tree", "-r", "--name-only", commit).splitlines())
    by_base = {}
    for p in sorted(tree, key=lambda x: (x.count("/"), x)):
        by_base.setdefault(os.path.basename(p), []).append(p)
    ok = set()
    if "tools/batch59/drift_ok.tsv" in tree:
        for l in git(clone, "show", "%s:tools/batch59/drift_ok.tsv" % commit).splitlines():
            if l and not l.startswith("#") and "\t" in l:
                ok.add(l.split("\t")[0])
    prefer = ("", "tools/batch59/", "tools/batch59/auto/", "gates/")
    try:                                    # a commit with folders (runtime.sh: FOLDERS="..."): the scripts lie in <folder>/<name> and run from the flat folder
        m = re.search(r'^FOLDERS="([^"]*)"', git(clone, "show", "%s:runtime.sh" % commit), re.M)
    except RuntimeError:
        m = None
    folders = tuple(m[1].split()) if m else ()
    prefer += tuple(f + "/" for f in folders)

    def resolve(tok):
        if tok in tree:
            return tok
        b = os.path.basename(tok)
        for pre in prefer:
            if pre + b in tree and (pre + b).count("/") == pre.count("/"):
                return pre + b
        return None

    def wanted(p):
        b = os.path.basename(p)
        if b.startswith("test_") or "/regress/" in p or "/testdata/" in p or b in ok:
            return False
        d = os.path.dirname(p)
        if d not in ("", "gates", "tools/batch59", "tools/batch59/auto") + folders:
            return False                    # mac-only, oracle, tools/ and the like are not what a build lane runs
        return p.endswith((".py", ".sh")) or b in ("class_registry.json", "map_aliases.json")

    got, todo = {}, [r for r in (resolve(e) for e in entry) if r]
    tok = re.compile(r"[A-Za-z0-9_./-]+\.(?:py|sh|json)\b")
    imp = re.compile(r"^\s*(?:from|import)\s+([A-Za-z0-9_]+)", re.M)
    while todo:
        p = todo.pop()
        if p in got or not wanted(p):
            continue
        data = git(clone, "show", "%s:%s" % (commit, p), raw=True)
        got[p] = data
        txt = "\n".join(l for l in data.decode(errors="replace").splitlines() if not l.lstrip().startswith("#"))      # a name in a comment is not a call
        names = set(tok.findall(txt))
        if p.endswith(".py"):
            names |= set(m + ".py" for m in imp.findall(txt))
        for n in names:
            r = resolve(n.lstrip("./"))
            if r and r not in got:
                todo.append(r)
    return got


def cmd_write(a):
    commit = git(a.clone, "rev-parse", "--verify", a.commit + "^{commit}").strip()
    files = release_set(a.clone, commit)
    rows, bad, left = [], [], []
    for p in sorted(files):
        want = hashlib.sha256(files[p]).hexdigest()
        lp = live_path(p, a.work, a.clone_run)
        have = sha256_file(lp) if lp else None
        if have is None and os.path.basename(p) not in set(os.path.basename(e) for e in ENTRY):
            left.append(p); continue         # a script this (release) host never had is not part of what a job runs: left out, named below
        if have != want:
            bad.append("%s%s" % (p, " (missing)" if have is None else ""))
        rows.append("%s\t%s\t%s" % (commit[:10], p, want))
    if left:
        print("left out (not installed on this host): %s" % ", ".join(left), file=sys.stderr)
    if a.list:
        print("\n".join(r.split("\t", 1)[1] for r in rows)); return 0
    if bad and not a.force:
        print("REFUSED: this host is not whole against %s: %s" % (commit[:10], ", ".join(bad[:40]) + (" ..." if len(bad) > 40 else "")))
        return 2
    tmp = a.out + ".new.%d" % os.getpid()
    with open(tmp, "w") as f:
        f.write("# required.sums: the release in force, written by req_sums.py write (commit, repository path, sha256)\n" + "\n".join(rows) + "\n")
    os.replace(tmp, a.out)
    open(a.out + ".written", "w").write("%s\n" % commit[:10])      # the marker: from the first write on, a missing or broken file stops the lanes (bq req-sums says #armed)
    print("wrote %s: %d files at %s%s" % (a.out, len(rows), commit[:10], " (forced; not whole here: %d)" % len(bad) if bad else ""))
    return 0


def cmd_check(a):
    host = a.host
    try:
        txt = sys.stdin.read() if a.sums == "-" else open(a.sums).read()
    except OSError as e:
        print("SCRIPT-DRIFT %s NA required.sums unreadable or empty: %s" % (host, e.strerror)); return 2
    rows = []
    for l in txt.splitlines():
        if not l or l.startswith("#"):
            continue
        f = l.split("\t")
        if len(f) < 3 or not re.fullmatch(r"[0-9a-f]{64}", f[2]):
            print("SCRIPT-DRIFT %s NA required.sums unreadable or empty: bad line %r" % (host, l[:60])); return 2
        rows.append(f)
    if not rows:
        print("SCRIPT-DRIFT %s NA required.sums unreadable or empty: no lines" % host); return 2
    names = []
    for commit, p, want in rows:
        lp = live_path(p, a.work, a.clone_run)
        have = sha256_file(lp) if lp else None
        if have is None:
            if p not in a.required and any(p.startswith(x) for x in a.optional):
                continue                    # a part of the release this host never gets
            names.append(p + " (missing)")
        elif have != want:
            names.append(p)
    if not names:
        print("SCRIPT-DRIFT %s 0 files: in line with %s (%d checked)" % (host, rows[0][0], len(rows))); return 0
    names = sorted(set(names))
    line = "SCRIPT-DRIFT %s %d files: %s" % (host, len(names), ", ".join(names))
    print(line if len(line) <= 300 else line[:290].rsplit(",", 1)[0] + ", ..."); return 1


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0]); sp = ap.add_subparsers(dest="cmd", required=True)
    w = sp.add_parser("write"); w.add_argument("--commit", required=True); w.add_argument("--clone", required=True); w.add_argument("--work", required=True)
    w.add_argument("--clone-run", dest="clone_run", required=True); w.add_argument("--out"); w.add_argument("--list", action="store_true"); w.add_argument("--force", action="store_true")
    c = sp.add_parser("check"); c.add_argument("--sums", required=True); c.add_argument("--work", required=True); c.add_argument("--clone-run", dest="clone_run", default="")
    c.add_argument("--host", default=socket.gethostname())
    c.add_argument("--optional", action="append", default=[]); c.add_argument("--required", action="append", default=[])
    a = ap.parse_args(argv)
    if a.cmd == "write" and not a.out and not a.list:
        ap.error("write needs --out (or --list)")
    return cmd_write(a) if a.cmd == "write" else cmd_check(a)


if __name__ == "__main__":
    sys.exit(main())
