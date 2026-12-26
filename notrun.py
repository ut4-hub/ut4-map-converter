#!/usr/bin/env python3
"""notrun.py -- a build step that did not run is never DONE.

One file per job (MAPPORT_NOTRUN_FILE, handed down by the lane; reconvert_map.sh / convert_map.sh / rebake.sh make their own when run by hand).  One line per step:
    <step> TAB <kind> TAB <reason>          kind: infra  = the host refused or could not start the container (memory gate, docker 125 to 127): no try is used
                                                  step   = the container ran, but the step ended without its done marker (or its status file was not written)
  notrun.py add STEP REASON [--infra]   write the line (an older line of the same step is replaced)
  notrun.py clear STEP                  a later successful run of the same step removes its line
  notrun.py names [--kind infra|step]   the names of the lines that are NOT on the allowlist, one line "a,b" (empty = nothing left), exit 0
  notrun.py check                       exit 1 when a line that is not on the allowlist is left (prints "STEP-NOT-RUN: a (reason), b (reason)"), else 0
  notrun.py show                        every line, allowed ones marked
Allowlist: ALLOW below = steps that may be not run without the build failing, each with its reason.  EMPTY on purpose: the Blitz gate and every other editor step must run.
NOTRUN_ALLOW_EXTRA="step:reason,step2:reason2" adds entries (tests only).
"""
import fcntl, os, sys

ALLOW = {
    # "step_name": "why a build may pass without it",
}


def allow():
    a = dict(ALLOW)
    for x in os.environ.get("NOTRUN_ALLOW_EXTRA", "").split(","):
        if ":" in x:
            k, v = x.split(":", 1); a[k.strip()] = v.strip()
    return a


def path(args):
    if "--file" in args:
        i = args.index("--file"); p = args[i + 1]; del args[i:i + 2]; return p
    return os.environ.get("MAPPORT_NOTRUN_FILE", "")


def read(p):
    rows = []
    try:
        for l in open(p, errors="replace"):
            f = l.rstrip("\n").split("\t", 2)
            if len(f) >= 2 and f[0]:
                rows.append((f[0], f[1], f[2] if len(f) > 2 else ""))
    except OSError:
        pass
    return rows


def write(p, rows):
    tmp = p + ".new.%d" % os.getpid()
    with open(tmp, "w") as f:
        for r in rows:
            f.write("%s\t%s\t%s\n" % (r[0], r[1], r[2].replace("\t", " ").replace("\n", " ")[:300]))
    os.replace(tmp, p)


def locked(p, fn):
    os.makedirs(os.path.dirname(os.path.abspath(p)) or ".", exist_ok=True)
    with open(p + ".lock", "w") as lk:
        fcntl.flock(lk, fcntl.LOCK_EX)
        return fn()


def main(argv):
    if not argv:
        print(__doc__); return 2
    cmd, args = argv[0], list(argv[1:])
    p = path(args)
    if not p:
        return 0                               # no file handed down: nothing to record (a script run by hand without the drivers)
    if cmd == "add":
        infra = "--infra" in args; args = [a for a in args if a != "--infra"]
        step, reason = args[0], " ".join(args[1:])
        def f():
            rows = [r for r in read(p) if r[0] != step] + [(step, "infra" if infra else "step", reason)]
            write(p, rows)
        locked(p, f); return 0
    if cmd == "clear":
        def f():
            rows = read(p)
            if any(r[0] == args[0] for r in rows):
                write(p, [r for r in rows if r[0] != args[0]])
        locked(p, f); return 0
    al = allow()
    if cmd == "names":
        kind = args[args.index("--kind") + 1] if "--kind" in args else ""
        print(",".join(r[0] for r in read(p) if r[0] not in al and (not kind or r[1] == kind))); return 0
    if cmd == "check":
        left = [r for r in read(p) if r[0] not in al]
        if not left:
            return 0
        print("STEP-NOT-RUN: " + ", ".join("%s (%s)" % (r[0], r[2]) for r in left)); return 1
    if cmd == "show":
        for r in read(p):
            print("%s\t%s\t%s%s" % (r[0], r[1], r[2], "\t[allowed: %s]" % al[r[0]] if r[0] in al else ""))
        return 0
    print(__doc__); return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
