#!/usr/bin/env python3
"""cook_missing_guard.py <cook log or cook-missing file> --since EPOCH [--stock DIR|LIST] [--handoff DIR] [--map M] [--platform P] [--record FILE] [--hint TEXT]

The cook prints "Package <A> has a dependency on package <B> which does not exist" and goes on; nobody read those lines, so a map was cooked without
a material or texture of the stock game (Ceres: StarterContent/M_Rock_Sandstone).  This judges the log of THIS cook, right after it:
  a package that is missing in the cook although its file exists in stock content or in the map's hand-off   = FAIL (no pak, TROUBLE naming file and asker)
  a package missing in both                                                                              = one line in the record, no stop
  a screenshot / preview picture (HighresScreenshot*, ScreenShot*, Screenshot_*, Maps/LevelShots/, Thumbnail_-_*)  = one line in the record, never a stop
  no log, an empty log, a log older than --since, or a raw log without any LogCook line                    = NOT-RUN (never a pass)
--stock is a folder (Content of the stock game) or a text file with one package per line (/Game/a/b or a/b), for hosts that do not hold the stock content (the Mac).
Windows: the cook runs in a VM; its script writes the "does not exist" lines of the cook log to win64/cook-missing.txt (first line "# cook-missing", then the lines unchanged);
this reads that file the same way (--platform Windows).
Prints one line:  COOK-MISSING-GUARD OK|FAIL|NOT-RUN ...   exit 0 / 1 / 2.   --record appends the lines of the packages in no copy and the screenshots."""
import argparse, os, re, sys, time

RX = re.compile(r"Package (\S+) has a dependency on package (\S+) which does not exist")
SHOT = re.compile(r"(^|/)(HighresScreenshot|ScreenShot|Screenshot)[^/]*$|/Maps/LevelShots/|(^|/)Thumbnail_-_[^/]*$", re.I)


def is_shot(pkg):
    return bool(SHOT.search(pkg))


def load_stock(src):
    """-> (dir or None, set of packages or None)"""
    if not src: return None, None
    if os.path.isdir(src): return src, None
    if os.path.isfile(src):
        s = set()
        for l in open(src, errors="replace"):
            l = l.strip()
            if not l or l.startswith("#"): continue
            s.add(l[len("/Game/"):] if l.startswith("/Game/") else l)
        return None, s
    return None, None


def in_dir(root, rel):
    if not root: return False
    d, b = os.path.split(os.path.join(root, rel))
    try: return any(os.path.splitext(f)[0] == b for f in os.listdir(d))
    except OSError: return False


def judge(path, since=0, stock="", handoff="", platform="", map_name="", hint=""):
    """-> (verdict, line, record lines)"""
    if not path or not os.path.isfile(path): return "NOT-RUN", "no cook log %s: nothing to judge" % (os.path.basename(path or "?")), []
    st = os.stat(path)
    if st.st_size == 0: return "NOT-RUN", "the cook log %s is empty" % os.path.basename(path), []
    if since and st.st_mtime + 2 < since: return "NOT-RUN", "the cook log %s is older than this cook (not judged)" % os.path.basename(path), []
    text = open(path, errors="replace").read()
    if text.startswith("# cook-missing"): pass
    elif "LogCook" not in text: return "NOT-RUN", "the cook log %s has no LogCook line (not a cook log)" % os.path.basename(path), []
    sdir, slist = load_stock(stock)
    if stock and sdir is None and slist is None: return "NOT-RUN", "the stock content %s is not there: cannot tell what exists" % os.path.basename(stock), []
    seen = {}
    for a, b in RX.findall(text):
        if b.startswith("/Game/"): seen.setdefault(b, []).append(a)
    bad, none, shots = [], [], []
    for pkg, askers in seen.items():
        rel = pkg[len("/Game/"):]
        if is_shot(pkg): shots.append((pkg, askers)); continue
        have = (rel in slist) if slist is not None else in_dir(sdir, rel)
        have = have or in_dir(handoff, rel)
        (bad if have else none).append((pkg, askers))
    rec = ["%s%s missing in the cook, in no copy: %s (asked by %s%s)" % (map_name + " " if map_name else "", platform, p, a[0], " +%d" % (len(a) - 1) if len(a) > 1 else "") for p, a in none]
    rec += ["%s%s preview picture missing: %s" % (map_name + " " if map_name else "", platform, p) for p, a in shots]
    if bad:
        names = "; ".join("%s (asked by %s)" % (p, a[0].rsplit("/", 1)[-1]) for p, a in bad[:4])
        return "FAIL", "%d package(s) missing in the cook although the file exists in stock content or the hand-off: %s%s%s" % (len(bad), names, " ..." if len(bad) > 4 else "", ("; " + hint) if hint else ""), rec
    return "OK", "%d packages missing in no copy, %d preview pictures (record only)" % (len(none), len(shots)), rec


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("log"); ap.add_argument("--since", type=float, default=0); ap.add_argument("--stock", default=""); ap.add_argument("--handoff", default="")
    ap.add_argument("--map", default=""); ap.add_argument("--platform", default=""); ap.add_argument("--record", default=""); ap.add_argument("--hint", default="")
    a = ap.parse_args()
    v, line, rec = judge(a.log, a.since, a.stock, a.handoff, a.platform, a.map, a.hint)
    if a.record and rec:
        with open(a.record, "w") as f: f.write("\n".join(rec) + "\n")
    elif a.record and v == "OK":
        open(a.record, "w").close()
    print("COOK-MISSING-GUARD %s %s" % (v, line))
    sys.exit({"OK": 0, "FAIL": 1}.get(v, 2))


if __name__ == "__main__":
    main()
