#!/usr/bin/env python3
"""tree_guard.py: notice when a file of the shared editor content tree changes.

The converter writes only under Content/RecoveredMaps/ and creates map-own assets at their original paths; it
must never change a file that was already in the tree (2026-12-24: a leg rewrote 89 stock meshes in place and every
map using them inherited it).  This compares the tree with a manifest of expected hashes.

  build    <content> <manifest> [--only-list F] hash every file outside the excluded dirs (once per host; slow).
                                                F = relative paths of the pristine tree (e.g. `find . -type f` of a
                                                snapshot): only those are guarded; any other file already present is a
                                                map-own asset the legs may rewrite and goes to <manifest>.new
  check    <content> <manifest> [--log F] [--known-glob G]   one pass: size+mtime first, sha256 only where one of them differs
  loop     <content> <manifest> --dir D [--every 1800]
                                                check forever; D/tree_guard.pid, D/tree_guard.log, D/TREE_GUARD_STOP
                                                (touch it to end the loop), D/tree_guard.ALERT (current alerts)
  accept   <content> <manifest> <path>...       take the current state of these paths as expected (after a
                                                deliberate, reviewed change or restore); path relative to <content>
  snapshot <content> <manifest> <snapshot dir>  compare the manifest with a pristine snapshot of the tree
                                                (same inode = same file for free, else sha256 of the snapshot file)

Results of a pass:
  ALERT CHANGED  <path>   a file of the manifest has other content           (alert, repeated every pass until accepted)
  ALERT VANISHED <path>   a file of the manifest is gone                     (alert, repeated)
  NEW <path>              a file the manifest does not have (map-own recovered asset at its original path):
                          reported once, remembered in <manifest>.new, never an alert, later changes not tracked
  a file whose mtime changed but whose content did not gets its manifest time updated silently (counted as touched)
  RESTORED <path>         a changed file now has the hash of the pristine snapshot (<manifest>.pristine, lines
                          path<TAB>sha256): logged once, the manifest takes the pristine state, not an alert
  KNOWN <label> <path>    a changed file is on a list of known, accepted in-place edits: <manifest>.known (lines
                          path<TAB>label) or a package named in a file matching --known-glob (label force_collision;
                          lines /Game/X/Y, e.g. work-mapport/*-collision-modified.txt).  Logged once per change, the
                          manifest takes the new state, not an alert.  Caveat: any other edit of such a file is
                          reported under the same label.
Excluded: RecoveredMaps/ (the converter's output) plus every --exclude PREFIX; *.restore-tmp / *.new temp names.
Exit code of check: 0 clean, 1 alerts.  Manifest lines: path<TAB>size<TAB>mtime_ns<TAB>sha256.
"""
import sys, os, hashlib, time, argparse, subprocess

TMP_SUFFIXES = (".restore-tmp", ".new", ".tmp")


def utc():
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def be_nice():
    try: os.nice(10)
    except OSError: pass
    try: subprocess.call(["ionice", "-c3", "-p", str(os.getpid())], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except OSError: pass


def sha256(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""): h.update(b)
    return h.hexdigest()


def walk(root, excl):
    """relative path -> (size, mtime_ns) of every regular file outside the excluded prefixes"""
    out = {}
    root = root.rstrip("/")
    for d, dirs, files in os.walk(root):
        rel = os.path.relpath(d, root)
        rel = "" if rel == "." else rel + "/"
        dirs[:] = [x for x in dirs if not any((rel + x + "/").startswith(e) for e in excl)]
        for f in files:
            if f.endswith(TMP_SUFFIXES): continue
            p = os.path.join(d, f)
            try: st = os.lstat(p)
            except OSError: continue
            if not os.path.isfile(p) or os.path.islink(p): continue
            out[rel + f] = (st.st_size, st.st_mtime_ns)
    return out


def load(mf):
    m = {}
    with open(mf) as f:
        for l in f:
            a = l.rstrip("\n").split("\t")
            if len(a) == 4: m[a[0]] = (int(a[1]), int(a[2]), a[3])
    return m


def save(mf, m):
    t = mf + ".writing"
    with open(t, "w") as f:
        for k in sorted(m): f.write("%s\t%d\t%d\t%s\n" % ((k,) + m[k]))
    os.replace(t, mf)


def excludes(a):
    return ["RecoveredMaps/"] + [e.rstrip("/") + "/" for e in (a.exclude or [])]


def cmd_build(a):
    be_nice()
    if os.path.exists(a.manifest) and not a.force: sys.exit("manifest exists (use --force): " + a.manifest)
    t0 = time.time(); cur = walk(a.content, excludes(a)); m = {}; nb = 0; only = None; own = []
    if a.only_list:
        with open(a.only_list) as f: only = set(l.rstrip("\n").lstrip("./") for l in f if l.strip())
    for i, k in enumerate(sorted(cur)):
        if only is not None and k not in only: own.append(k); continue
        p = os.path.join(a.content, k)
        try:
            st = os.stat(p); h = sha256(p); st2 = os.stat(p)
        except OSError: continue
        if (st.st_size, st.st_mtime_ns) != (st2.st_size, st2.st_mtime_ns):   # written while we read it: hash again
            h = sha256(p); st2 = os.stat(p)
        m[k] = (st2.st_size, st2.st_mtime_ns, h); nb += st2.st_size
    save(a.manifest, m)
    with open(a.manifest + ".new", "w") as f:
        for k in own: f.write("%s\t%d\t%d\t%s\n" % (k, cur[k][0], cur[k][1], "at-build"))
    print("%s BUILT files=%d GB=%.1f not_guarded_map_own=%d secs=%d manifest=%s" % (utc(), len(m), nb / 1e9, len(own), time.time() - t0, a.manifest))


def side(f):
    d = {}
    try:
        with open(f) as fh:
            for l in fh:
                a = l.rstrip("\n").split("\t")
                if len(a) >= 2: d[a[0]] = a[1]
    except OSError: pass
    return d


def known_from_glob(pattern):
    import glob
    k = set()
    for f in glob.glob(pattern or ""):
        try:
            with open(f) as fh:
                for l in fh:
                    l = l.strip()
                    if l.startswith("/Game/"): k.add(l[6:])
        except OSError: pass
    return k


def one_pass(content, mf, excl, log, known_glob=None):
    t0 = time.time(); m = load(mf); cur = walk(content, excl)
    pristine = side(mf + ".pristine"); known = side(mf + ".known"); kglob = known_from_glob(known_glob); notes = []
    newf = mf + ".new"; known_new = set()
    if os.path.exists(newf):
        with open(newf) as f: known_new = set(l.split("\t")[0] for l in f if l.strip())
    changed = []; vanished = []; new = []; touched = 0; hashed = 0; dirty = False
    for k, (sz, mt, h) in m.items():
        c = cur.get(k)
        if c is None:
            if not os.path.exists(os.path.join(content, k)): vanished.append(k)
            continue
        if c == (sz, mt): continue
        try: h2 = sha256(os.path.join(content, k)); hashed += 1
        except OSError: vanished.append(k); continue
        if h2 == h and c[0] == sz:
            m[k] = (sz, c[1], h); touched += 1; dirty = True
        elif pristine.get(k) == h2:
            m[k] = (c[0], c[1], h2); dirty = True; notes.append("RESTORED %s sha256 %s->%s (the snapshot's)" % (k, h[:16], h2[:16]))
        elif k in known or k.rsplit(".", 1)[0] in kglob:
            m[k] = (c[0], c[1], h2); dirty = True
            notes.append("KNOWN %s %s size %d->%d sha256 %s->%s" % (known.get(k, "force_collision"), k, sz, c[0], h[:16], h2[:16]))
        else:
            changed.append((k, "size %d->%d mtime %s sha256 %s->%s" % (
                sz, c[0], time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(c[1] / 1e9)), h[:16], h2[:16])))
    for k in cur:
        if k not in m and k not in known_new: new.append(k)
    if dirty: save(mf, m)
    if new:
        with open(newf, "a") as f:
            for k in sorted(new): f.write("%s\t%d\t%d\t%s\n" % (k, cur[k][0], cur[k][1], utc()))
    lines = []
    for k in sorted(new): lines.append("%s NEW %s" % (utc(), k))
    for n in notes: lines.append("%s %s" % (utc(), n))
    for k, d in sorted(changed): lines.append("%s ALERT CHANGED %s %s" % (utc(), k, d))
    for k in sorted(vanished): lines.append("%s ALERT VANISHED %s" % (utc(), k))
    lines.append("%s %s files=%d manifest=%d changed=%d vanished=%d new=%d new_total=%d touched=%d restored=%d known=%d hashed=%d secs=%d" % (
        utc(), "ALERT" if (changed or vanished) else "PASS", len(cur), len(m), len(changed), len(vanished), len(new),
        len(known_new) + len(new), touched, len([n for n in notes if n.startswith("RESTORED")]),
        len([n for n in notes if n.startswith("KNOWN")]), hashed, time.time() - t0))
    txt = "\n".join(lines) + "\n"
    if log:
        with open(log, "a") as f: f.write(txt)
    else:
        sys.stdout.write(txt)
    return [l for l in lines if " ALERT CHANGED " in l or " ALERT VANISHED " in l]


def cmd_check(a):
    be_nice()
    sys.exit(1 if one_pass(a.content, a.manifest, excludes(a), a.log, a.known_glob) else 0)


def cmd_loop(a):
    be_nice(); os.makedirs(a.dir, exist_ok=True)
    pidf = os.path.join(a.dir, "tree_guard.pid"); stop = os.path.join(a.dir, "TREE_GUARD_STOP")
    log = os.path.join(a.dir, "tree_guard.log"); alertf = os.path.join(a.dir, "tree_guard.ALERT")
    with open(pidf, "w") as f: f.write("%d\n" % os.getpid())
    with open(log, "a") as f: f.write("%s LOOP START pid=%d every=%ds content=%s manifest=%s\n" % (utc(), os.getpid(), a.every, a.content, a.manifest))
    while not os.path.exists(stop):
        try:
            al = one_pass(a.content, a.manifest, excludes(a), log, a.known_glob)
            if al:
                with open(alertf + ".writing", "w") as f: f.write("\n".join(al) + "\n")
                os.replace(alertf + ".writing", alertf)
            elif os.path.exists(alertf): os.remove(alertf)
        except Exception as ex:
            with open(log, "a") as f: f.write("%s ERROR %r\n" % (utc(), ex))
        t = time.time() + a.every
        while time.time() < t and not os.path.exists(stop): time.sleep(5)
    with open(log, "a") as f: f.write("%s LOOP STOP pid=%d\n" % (utc(), os.getpid()))
    try: os.remove(pidf)
    except OSError: pass


def cmd_accept(a):
    m = load(a.manifest)
    for k in a.paths:
        p = os.path.join(a.content, k)
        if not os.path.isfile(p):
            if k in m: del m[k]; print("dropped (gone)", k)
            continue
        st = os.stat(p); old = m.get(k); m[k] = (st.st_size, st.st_mtime_ns, sha256(p))
        print("accepted", k, (old[2][:16] if old else "new"), "->", m[k][2][:16])
    save(a.manifest, m)


def cmd_snapshot(a):
    be_nice(); m = load(a.manifest); same = diff = absent = 0
    for k in sorted(m):
        s = os.path.join(a.snapshot, k); t = os.path.join(a.content, k)
        try: ss = os.stat(s)
        except OSError: absent += 1; print("NOT-IN-SNAPSHOT", k); continue
        try:
            ts = os.stat(t)
            if (ts.st_dev, ts.st_ino) == (ss.st_dev, ss.st_ino): same += 1; continue
        except OSError: pass
        if ss.st_size == m[k][0] and sha256(s) == m[k][2]: same += 1
        else: diff += 1; print("DIFFERS-FROM-SNAPSHOT", k)
    gone = 0
    for k in walk(a.snapshot, excludes(a)):
        if k not in m: gone += 1; print("ONLY-IN-SNAPSHOT", k)
    print("%s SNAPSHOT same=%d differs=%d not_in_snapshot=%d only_in_snapshot=%d" % (utc(), same, diff, absent, gone))


ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
sub = ap.add_subparsers(dest="cmd", required=True)
for name, fn in (("build", cmd_build), ("check", cmd_check), ("loop", cmd_loop), ("accept", cmd_accept), ("snapshot", cmd_snapshot)):
    p = sub.add_parser(name); p.set_defaults(fn=fn)
    p.add_argument("content"); p.add_argument("manifest"); p.add_argument("--exclude", action="append")
    if name == "build": p.add_argument("--force", action="store_true"); p.add_argument("--only-list")
    if name in ("check", "loop"): p.add_argument("--known-glob")
    if name == "check": p.add_argument("--log")
    if name == "loop": p.add_argument("--dir", required=True); p.add_argument("--every", type=int, default=1800)
    if name == "accept": p.add_argument("paths", nargs="+")
    if name == "snapshot": p.add_argument("snapshot")
a = ap.parse_args(); a.fn(a)
