#!/usr/bin/env python3
"""multi_compare.py - two builds of one map (the old way, one editor start per leg; and grouped, MAPPORT_MULTI_LEGS) must agree.

  multi_compare.py WORKDIR ALIAS_OLD ALIAS_GROUPED [--t3d OLD.t3d GROUPED.t3d] [--show N]

1. status files: WORKDIR/<alias>_*.txt and <alias>_rebake.status of both builds, aliases replaced by @MAP@, every time, duration and
   timestamp ignored, the MULTI-LEG lines of the grouped build ignored; file by file, line by line.
2. check lines: every QA-GATE / QA-COLLISION / *-CHECK line of those files, the same way (also summarised on their own, so a FAIL that is
   in one build only shows).
3. level files, as the editor's own T3D text (editor_export_t3d.py): actors by name and class, then every property line of an actor;
   GUIDs, build ids and times are ignored.
Prints MULTI-COMPARE OK|FAIL <n> differences and the first differences of each kind.  Exit 0 = equal.  Offline; reads files only."""
import glob, os, re, sys

TIME = [re.compile(p) for p in (r"\b\d{4}-\d\d-\d\d[T ][\d:.]+Z?", r"\b\d\d:\d\d:\d\d(\.\d+)?\b", r"\b\d+(\.\d+)?\s?(ms|s|sec|secs|seconds|min|minutes)\b",
                                r"\b(sec|secs|elapsed|dt|time|t)=\S+", r"\bin \d+(\.\d+)?\b", r"\bpid[= ]\d+")]
CHECK = re.compile(r"^\s*(QA-[A-Z]+\b|[A-Z][A-Z0-9_-]*-CHECK\b|[A-Z][A-Z0-9_-]*CHECK\b)")
GUIDISH = re.compile(r"(Guid|GUID|BuildId|MapBuildDataId|CreationTime|LightGuid|ActorInstanceGuid|[0-9A-Fa-f]{32}|[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})")

# differs between any two builds of the same map (FR-Theatre 2026-12-26: 14 differences, none of them content): object addresses, the running number of the
# brush builder object, localisation keys, values an editor-only preview actor draws at random, transient material instances, the size of the saved file
NOISE = [(re.compile(r"\b0x[0-9a-fA-F]+\b"), "0x"), (re.compile(r"\b(CubeBuilder|MID_[A-Za-z]\w*?)_\d+(?=\b|EditorOnlyData)"), r"\1_N"), (re.compile(r'NSLOCTEXT\("[^"]*", "[^"]*", '), "NSLOCTEXT("),
         (re.compile(r"\bumap=\d+ bytes"), "umap=N bytes")]
RANDOM_LINE = re.compile(r"^(__AnimBlueprintMutables|IdleStart|IdleLineUpPlayRate)=")


def denoise(l):
    for rx, r in NOISE:
        l = rx.sub(r, l)
    return l


def norm_line(l, alias):
    l = denoise(l)
    l = l.replace(alias, "@MAP@").replace(alias.replace("-", "_"), "@MAP@")
    for rx in TIME:
        l = rx.sub("<t>", l)
    return l.rstrip()


def status_lines(path, alias):
    out = []
    try:
        for l in open(path, encoding="utf-8", errors="replace"):
            if "MULTI-LEG" in l:
                continue
            out.append(norm_line(l, alias))
    except OSError:
        return None
    return [l for l in out if l.strip()]


def files(work, alias):
    r = {}
    for f in glob.glob(os.path.join(work, alias + "_*")):
        b = os.path.basename(f)[len(alias):]
        if b.endswith((".txt", ".status")) and not b.endswith(("_G1.plan", ".result")):
            r[b] = f
    return r


def compare_status(work, a, b, show):
    fa, fb = files(work, a), files(work, b)
    diffs, checks = [], {"a": 0, "b": 0, "diff": 0}
    for name in sorted(set(fa) | set(fb)):
        if name not in fa or name not in fb:
            diffs.append("status file only in %s build: %s" % ("old" if name in fa else "grouped", name))
            continue
        la, lb = status_lines(fa[name], a), status_lines(fb[name], b)
        ca, cb = [l for l in la if CHECK.match(l)], [l for l in lb if CHECK.match(l)]
        checks["a"] += len(ca); checks["b"] += len(cb)
        if ca != cb:
            checks["diff"] += 1
            diffs.append("CHECK lines differ in %s: old %s | grouped %s" % (name, " / ".join(x[:140] for x in ca[:3]), " / ".join(x[:140] for x in cb[:3])))
        if la != lb:
            if sorted(la) == sorted(lb):
                diffs.append("%s: same lines, other order" % name)
            else:
                sa, sb = set(la), set(lb)
                oa, ob = [l for l in la if l not in sb], [l for l in lb if l not in sa]
                diffs.append("%s: %d line(s) only in old, %d only in grouped; old: %s | grouped: %s" % (name, len(oa), len(ob), " ## ".join(x[:150] for x in oa[:show]), " ## ".join(x[:150] for x in ob[:show])))
    return diffs, checks


def t3d_actors(path):
    """name -> (class, [property lines]) from Begin Actor ... End Actor blocks (nested Begin Object ... End Object kept as lines)"""
    acts, cur, name, cls = {}, None, None, None
    for l in open(path, encoding="utf-8", errors="replace"):
        s = l.strip()
        m = re.match(r"Begin Actor Class=(\S+).*?\bName=(\S+)", s)
        if m and cur is None:
            cls, name, cur = m.group(1), m.group(2), []
            continue
        if cur is not None:
            if s == "End Actor":
                acts[name] = (cls, cur)
                cur = None
            else:
                s = denoise(s)
                if s and not GUIDISH.search(s) and not RANDOM_LINE.match(s):
                    cur.append(re.sub(r"\s+", " ", s))
    return acts


def compare_t3d(pa, pb, a, b, show):
    A, B = t3d_actors(pa), t3d_actors(pb)
    diffs = []
    if not A or not B:
        return ["a level file has no actors: old %d, grouped %d" % (len(A), len(B))]
    na = lambda n: n.replace(a, "@MAP@")
    A = {na(k): v for k, v in A.items()}
    B = {k.replace(b, "@MAP@"): v for k, v in B.items()}
    for n in sorted(set(A) - set(B))[:show]:
        diffs.append("actor only in the old level: %s (%s)" % (n, A[n][0]))
    for n in sorted(set(B) - set(A))[:show]:
        diffs.append("actor only in the grouped level: %s (%s)" % (n, B[n][0]))
    if len(set(A) ^ set(B)) > show:
        diffs.append("... %d actors differ by name in all" % len(set(A) ^ set(B)))
    bad = 0
    for n in sorted(set(A) & set(B)):
        ca, la = A[n]
        cb, lb = B[n]
        la = [x.replace(a, "@MAP@").replace(a.replace("-", "_"), "@MAP@") for x in la]
        lb = [x.replace(b, "@MAP@").replace(b.replace("-", "_"), "@MAP@") for x in lb]
        if ca != cb or la != lb:
            bad += 1
            if bad <= show:
                oa, ob = [x for x in la if x not in set(lb)], [x for x in lb if x not in set(la)]
                diffs.append("actor %s differs (class %s/%s): old only %s | grouped only %s" % (n, ca, cb, " ## ".join(x[:160] for x in oa[:3]), " ## ".join(x[:160] for x in ob[:3])))
    if bad > show:
        diffs.append("... %d actors differ in all" % bad)
    diffs.insert(0, "levels: old %d actors, grouped %d actors, %d differ" % (len(A), len(B), bad)) if (A.keys() != B.keys() or bad) else None
    return diffs


def main(argv):
    show = 5
    t3d = None
    args = []
    i = 0
    while i < len(argv):
        if argv[i] == "--t3d":
            t3d = (argv[i + 1], argv[i + 2]); i += 3
        elif argv[i] == "--show":
            show = int(argv[i + 1]); i += 2
        else:
            args.append(argv[i]); i += 1
    if len(args) != 3:
        print(__doc__)
        return 2
    work, a, b = args
    d, checks = compare_status(work, a, b, show)
    print("status files compared; check lines old=%d grouped=%d files with different check lines=%d" % (checks["a"], checks["b"], checks["diff"]))
    if checks["a"] == 0:
        d.append("no check line in the old build's status files: nothing to compare against (was the build run?)")
    if t3d:
        d += compare_t3d(t3d[0], t3d[1], a, b, show)
    for x in d:
        print("  DIFF " + x)
    print("MULTI-COMPARE %s %d differences" % ("OK" if not d else "FAIL", len(d)))
    return 0 if not d else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
