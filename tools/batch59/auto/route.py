#!/usr/bin/env python3
"""route.py [--state S]  - the test verdicts decide where a map goes.  Reads what sync_tests.py pulled from host-c:
    S/pull/phase3.tsv    map, sha256, verdict, class, time
    S/pull/trouble.tsv   map, sha256, class, reason, replay_cmd, log
and S/test.queue (the map's CURRENT pak is its last line).  Writes
    S/phase3.list        map, sha256, mark (pass|weak|door), time        (one line per map; the mark from classes.tsv)
    S/trouble.tsv        map, sha256, class, reason, log, utc, mark, replay   (build failures from bq.py stay; a test row replaces the map's older test row)
Rules: a row whose sha is not the map's current pak is ignored; a map leaves trouble.tsv when its current pak is in phase3.list (a newer pak passed);
a class with mark "waits for server" (crash-soundwave) is trouble with that mark and no rebuild; a class not in classes.tsv is kept as it is with
mark "unknown class" (nothing is dropped).  The runner does the one retest itself: no retest is sent from here.  Idempotent; safe to run every minute."""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import autolib as A
import bq


P3C = ["map", "sha256", "verdict", "class", "time"]
TRC = ["map", "sha256", "class", "reason", "replay", "log"]


def route(S):
    cur = A.current_paks(S)
    cl = A.classes()
    p3 = {}
    for r in A.table(os.path.join(S, "pull", "phase3.tsv"), P3C, 5) + A.table(os.path.join(S, "pull", "remote_phase3.tsv"), P3C, 5):
        c = cur.get(r["map"])
        if c and c["sha256"] == r["sha256"]:
            cls = r["class"] or r["verdict"].lower()
            row = cl.get(cls) or cl.get(r["verdict"].lower()) or {}
            mark = row.get("mark") or (r["verdict"].lower() if r["verdict"].lower() in ("weak", "door") else "pass")
            p3[r["map"]] = [r["map"], r["sha256"], mark.lower() if mark.lower() in ("weak", "door", "pass") else r["verdict"].lower(), r["time"]]
    A.write_tsv(os.path.join(S, "phase3.list"), sorted(p3.values()))
    tr = bq.trouble_rows(S)
    new = {}
    for r in A.table(os.path.join(S, "pull", "trouble.tsv"), TRC, 4) + A.table(os.path.join(S, "pull", "remote_trouble.tsv"), TRC, 4):
        c = cur.get(r["map"])
        if not c or c["sha256"] != r["sha256"] or r["map"] in p3:
            continue
        row = cl.get(r["class"])
        mark = row["mark"] if row else "unknown class"
        old = next((t for t in tr if t["map"] == r["map"] and t["class"] == r["class"] and t["sha256"] == r["sha256"]), None)
        new[r["map"]] = {"map": r["map"], "sha256": r["sha256"], "class": r["class"], "reason": r["reason"], "log": r["log"], "utc": old["utc"] if old else A.utc(),
                         "mark": "LIMIT" if old and old["mark"] == "LIMIT" else mark, "replay": r["replay"]}
    out = []
    for t in tr:
        if t["map"] in p3:
            continue                                                   # the current pak passed
        if t["map"] in new and t["sha256"] != "-":
            continue                                                   # a test row replaces the map's older test row
        out.append(t)
    out += [v for v in new.values()]
    # a build-failure row (sha "-") is superseded by a test verdict of a later pak
    out = [t for t in out if not (t["sha256"] == "-" and t["map"] in new)]
    A.write_tsv(os.path.join(S, "trouble.tsv"), [[t[c] for c in bq.TROUBLE_COLS] for t in out], bq.TROUBLE_COLS)
    return len(p3), len(out)


def main(argv):
    a = list(argv)
    S = A.state_dir(bq.opt(a, "--state"))
    with A.lock(S):
        n3, nt = route(S)
    print("route: %d in phase3.list, %d in trouble.tsv" % (n3, nt))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
