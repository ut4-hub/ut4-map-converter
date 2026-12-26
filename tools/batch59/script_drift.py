#!/usr/bin/env python3
"""script_drift.py -- every script a host runs against the head of origin/fidelity-v4.  Read-only: it writes nothing but its output.

  script_drift.py --clone <repository checkout of this host> --work <work dir> [--clone-run <dir>] [--auto <dir>] [--check-dir <dir> ...]
                  [--ref origin/fidelity-v4] [--host <label>] [--short]

What is compared (the blob of the live file against the blob at the head):
  work    <work dir>/*.py *.sh ... and gates/*: every file whose name the head knows (top level, tools/batch59/, gates/).  The head is searched by
          file name, as the installer installs (install_legs.sh keeps the base name).  A file the head does not know is not a leg and is not listed.
  auto    <work dir>/auto (or --auto): tools/batch59/auto/*
  checkN  every --check-dir: tools/batch59/check/*, tools/batch59/*, top level (the check loop's own folders)
  clone   the clone-run files (CLONE_RUN) in --clone-run (default --clone), at their repository path
  TWIN    a clone-run file that ALSO lies in the work folder or a check folder.  Only the clone's copy is valid; a twin that differs from the head
          is the stale second copy that ran instead of it (stage_handoff.sh, ready_record.py: a map showed "ready" for a moment).
  MISSING a script that the head's convert_map.sh / rebake.sh / batch59_check.sh calls and the work folder lacks; a clone-run file the clone lacks.
Differences the head lists in tools/batch59/drift_ok.tsv (<file> TAB <reason>) are printed as ACCEPTED and not counted.
Output: one line per difference, then ONE total line (host label = --host, else the host name; no host name is stored in the repository):
  SCRIPT-DRIFT <host> <n> files[: place:file, ...] (head <8 hex>)
--short prints only that line (cut to 300 characters: the event log).  Exit 0 whatever the result; 3 when the head cannot be read (the line says NA).
"""
import argparse, hashlib, os, re, socket, subprocess, sys

CLONE_RUN = ("ready_record.py", "batch59_worker.sh", "batch59_worker_remote.sh", "batch59_remote_lib.sh", "build_from_mapsrc.sh", "mapsrc.py",
             "stage_handoff.sh", "map_aliases.json", "map_name_ok.sh")
CALLERS = ("convert_map.sh", "rebake.sh", "batch59_check.sh")
SKIP_SUFFIX = (".new", ".tmp", ".pyc", ".log", ".lock", ".bak")


def git(clone, *args):
    r = subprocess.run(["git", "-C", clone] + list(args), capture_output=True, text=True)
    return r.returncode, r.stdout


def blob_of(path):
    d = open(path, "rb").read()
    return hashlib.sha1(b"blob %d\0" % len(d) + d).hexdigest()


def read_tree(clone, ref):
    rc, out = git(clone, "ls-tree", "-r", ref)
    if rc != 0 or not out.strip():
        return None
    tree = {}
    for l in out.splitlines():
        m = re.match(r"\d+ blob (\w+)\t(.+)$", l)
        if m:
            tree[m[2]] = m[1]
    return tree


def live_files(d):
    """Regular files of a folder (not recursive), no hidden, backup or temporary names (a kept old copy has a name of its own: x.old-<date>)."""
    try:
        names = sorted(os.listdir(d))
    except OSError:
        return []
    return [n for n in names if os.path.isfile(os.path.join(d, n)) and not n.startswith(".") and not n.endswith(SKIP_SUFFIX) and ".old-" not in n and ".bak" not in n]


def history_note(clone, ref, path, live):
    """'BEHIND' with the number of newer commits when the live blob is one of the last 60 versions of the file, else 'DIFFERS'."""
    rc, out = git(clone, "log", "-60", "--no-abbrev", "--raw", "--format=C %h", ref, "--", path, os.path.basename(path))   # (the bare name: where the file lay before the folders)
    n, cur = 0, None
    for l in out.splitlines():
        if l.startswith("C "):
            cur = l[2:]; n += 1
        elif l.startswith(":") and live in l.split("\t")[0].split()[-2:-1]:
            return "BEHIND", "live = %s, the head is %d commit(s) newer" % (cur[:8], n - 1)
    return "DIFFERS", "live matches none of the last 60 commits of the file (hand-edited, older, or newer than the head)"


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--clone", required=True)
    ap.add_argument("--work", required=True)
    ap.add_argument("--clone-run", dest="clone_run")
    ap.add_argument("--auto", dest="auto")
    ap.add_argument("--check-dir", dest="check_dirs", action="append", default=[])
    ap.add_argument("--ref", default="origin/fidelity-v4")
    ap.add_argument("--host", default=socket.gethostname())
    ap.add_argument("--short", action="store_true")
    a = ap.parse_args(argv)
    tree = read_tree(a.clone, a.ref)
    rc, head = git(a.clone, "rev-parse", a.ref)
    head = head.strip()[:8]
    if tree is None:
        print("SCRIPT-DRIFT %s NA the head %s could not be read in the clone" % (a.host, a.ref)); return 3
    by_name = {}
    for p in tree:
        by_name.setdefault(os.path.basename(p), []).append(p)
    # a head with folders (runtime.sh: FOLDERS="..."): its scripts lie in <folder>/<name> and run from the flat folder, side by side; the flat name is looked up like a top-level file
    rc, rt = git(a.clone, "show", "%s:runtime.sh" % a.ref)
    m = re.search(r'^FOLDERS="([^"]*)"', rt, re.M) if rc == 0 else None
    real = {}
    for p in list(tree):
        d, _, b = p.partition("/")
        if m and d in m[1].split() and "/" not in b and b not in tree:
            tree[b] = tree[p]; real[b] = p

    def candidates(name, kind):
        """Repository paths that a live file of this name in this kind of folder can be."""
        if kind == "auto":
            order = ["tools/batch59/auto/" + name]
        elif kind == "check":
            order = ["tools/batch59/check/" + name, "tools/batch59/" + name, name]
        elif kind == "gates":
            order = ["gates/" + name]
        else:
            order = [name, "tools/batch59/" + name]
        c = [p for p in order if p in tree]
        if not c and kind == "work" and re.search(r"\.(py|sh)$", name):   # any other place of the head with this name (tools/<x>/name), never the auto / check subfolders or data
            c = [p for p in by_name.get(name, []) if not re.search(r"/(auto|check|fixtures|testdata|local)/", p)]
        return c

    ok = {}
    okp = "tools/batch59/drift_ok.tsv"
    if okp in tree:
        rc, txt = git(a.clone, "show", "%s:%s" % (a.ref, okp))
        for l in txt.splitlines():
            if "\t" in l and not l.startswith("#"):
                ok[l.split("\t")[0]] = l.split("\t", 1)[1]
    lines, names, accepted = [], [], []

    def report(kind, label, detail, file):
        if file in ok:
            accepted.append("ACCEPTED %s (%s)" % (label, ok[file])); return
        lines.append("%-7s %s  %s" % (kind, label, detail)); names.append(label)

    def compare(kind, prefix, d):
        for n in live_files(d):
            if kind == "work" and n in CLONE_RUN:
                continue                                  # twins: below
            cands = candidates(n, kind)
            if not cands:
                continue
            live = blob_of(os.path.join(d, n))
            if any(tree[c] == live for c in cands):
                continue
            k, why = history_note(a.clone, a.ref, real.get(cands[0], cands[0]), live)
            report(k, prefix + n, why, n)

    work = a.work
    compare("work", "", work)
    if os.path.isdir(os.path.join(work, "gates")):
        for n in live_files(os.path.join(work, "gates")):
            c = candidates(n, "gates")
            if c and tree[c[0]] != blob_of(os.path.join(work, "gates", n)):
                k, why = history_note(a.clone, a.ref, c[0], blob_of(os.path.join(work, "gates", n)))
                report(k, "gates/" + n, why, n)
    auto = a.auto or os.path.join(work, "auto")
    if os.path.isdir(auto):
        compare("auto", "auto/", auto)
    for i, d in enumerate(a.check_dirs, 1):
        if not os.path.isdir(d):
            report("MISSING", "check%d" % i, "the check folder does not exist on this host", "check%d" % i); continue
        compare("check", "check%d/" % i, d)
        for n in live_files(d):
            if n in CLONE_RUN and n in tree and tree[n] != blob_of(os.path.join(d, n)):
                report("TWIN", "check%d/%s" % (i, n), "second copy differs from the head: only the clone's copy is valid (the installer replaces the twin)", n)
    # twins in the work folder
    for n in CLONE_RUN:
        p = os.path.join(work, n)
        if os.path.isfile(p) and n in tree and tree[n] != blob_of(p):
            k, why = history_note(a.clone, a.ref, real.get(n, n), blob_of(p))
            report("TWIN", n + " (work)", "second copy differs from the head (%s): only the clone's copy is valid (the installer replaces the twin)" % why, n)
    # the clone-run files themselves
    cr = a.clone_run or a.clone
    for n in CLONE_RUN:
        if n not in tree:
            continue
        p = os.path.join(cr, n)
        if not os.path.isfile(p):
            report("MISSING", "clone/" + n, "clone-run file not in %s" % "the clone-run folder", n); continue
        live = blob_of(p)
        if live != tree[n]:
            k, why = history_note(a.clone, a.ref, real.get(n, n), live)
            report(k, "clone/" + n, why, n)
    # scripts the head's callers name and the work folder lacks
    called = set()
    for t in CALLERS:
        if t in tree:
            rc, txt = git(a.clone, "show", "%s:%s" % (a.ref, real.get(t, t)))
            called |= set(re.findall(r"\$(?:\{W\}|\{SC\}|W|SC)/([A-Za-z0-9_]+\.(?:py|sh))", txt))
    for s in sorted(called):
        if not os.path.isfile(os.path.join(work, s)) and s not in CLONE_RUN:
            report("MISSING", s, "called by the head's callers%s" % ("" if candidates(s, "work") else " (and not in the repository at the head either)"), s)
    if not a.short:
        for l in lines + accepted:
            print(l)
    names = sorted(set(names))
    tot = "SCRIPT-DRIFT %s %d files%s (head %s)" % (a.host, len(names), (": " + ", ".join(names)) if names else "", head)
    if a.short and len(tot) > 300:
        tot = tot[:290].rsplit(",", 1)[0] + ", ... (head %s)" % head
    print(tot)
    return 0


if __name__ == "__main__":
    sys.exit(main())
