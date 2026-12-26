#!/usr/bin/env python3
"""publish_gate.py MAP LINUX_SHA256 --verdicts headless.tsv[,remote_headless.tsv] [--exceptions publish_exceptions.tsv]: may this map be published?
publish_ready.sh asks this itself for every ready record: a ready record or an empty flag file says nothing about the bots (FR-LavaGiant went public on
2026-12-26 with "no route" in 4 of 4 runs because a look loop set the record ready).  The Linux pak is the tested one, the other systems follow it.
  OK      the last headless verdict of exactly this checksum is PASS, WEAK or DOOR
  OK      a written exception for exactly this checksum: map <TAB> sha256 <TAB> who <TAB> date <TAB> reason (all five filled, reason of 20 characters or more)
  REFUSE  anything else: route=no, NO-CAPTURE, FAIL, STUCK, FALLS, CRASH, NOTJUDGED, LOAD-OK, no verdict, unreadable list
Prints one line; exit 0 = publish, 1 = refuse."""
import re, sys
GOOD = ("PASS", "WEAK", "DOOR")


def table(path):
    with open(path, errors="replace") as f:
        return [l.rstrip("\n").split("\t") for l in f if l.strip() and not l.startswith("#")]


def verdict(rows, m, sha):
    """(verdict, reason) of the last row of this map and checksum; columns by the header line"""
    if not rows or "sha256" not in rows[0] or "verdict" not in rows[0]:
        raise ValueError("no header line")
    h = rows[0]; i, v, r = h.index("sha256"), h.index("verdict"), h.index("reason"); t = h.index("time") if "time" in h else None
    hit = [x for x in rows[1:] if len(x) > max(i, v, r) and x[0] == m and x[i] == sha]
    if t is not None:                                  # two test runners write two tables: the later test counts, not the later line
        hit.sort(key=lambda x: x[t] if len(x) > t else "")
    return (hit[-1][v], hit[-1][r]) if hit else None


def decide(m, sha, verdicts, exceptions=None):
    if not re.fullmatch(r"[0-9a-f]{64}", sha or ""):
        return False, "no checksum of the tested Linux pak in the record"
    exc = None
    if exceptions:
        try:
            for x in table(exceptions):
                if len(x) >= 5 and x[0] == m and x[1] == sha and x[2].strip() and x[3].strip() and len(x[4].strip()) >= 20:
                    exc = x
        except OSError:
            pass
    try:
        rows = []
        for n, f in enumerate(verdicts.split(",")):        # the first list is a must; a helper runner's list (same columns, no header line) may not exist yet
            try:
                rows += table(f)
            except FileNotFoundError:
                if n == 0: raise
        got = verdict(rows, m, sha)
    except (OSError, ValueError) as e:
        return False, "the verdict list cannot be read (%s)" % e
    said = "%s%s" % (got[0], " (%s)" % got[1][:80] if got[1] else "") if got else "no bot verdict for this checksum"
    if got and got[0] in GOOD:
        return True, "bot verdict %s" % said
    if exc:
        return True, "exception by %s, %s: %s [bots: %s]" % (exc[2], exc[3], exc[4][:160], said)
    return False, said


def main(a):
    o = {k: a[a.index(k) + 1] if k in a else None for k in ("--verdicts", "--exceptions")}
    ok, why = decide(a[0], a[1], o["--verdicts"] or "", o["--exceptions"])
    print("PUBLISH-GATE %s %s: %s" % ("OK" if ok else "REFUSE", a[0], why))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
