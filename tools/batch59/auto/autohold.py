#!/usr/bin/env python3
"""autohold.py --state S [--do] : lift the automatic holds that a newer bot verdict has answered.
A hold written by the pipeline ("auto hold <time>: no PASS/WEAK/DOOR bot verdict for exactly this pak (...)") only says that the verdict was missing.  When the map's CURRENT
pak has one now, the hold hides a releasable map (2026-12-26: 5 maps for two hours).  Only a file whose every line is such an automatic line is lifted; a line of a person or of
another check keeps it.  Nothing is released: the record still needs the reviewer.  Runs before every status page (status.py)."""
import argparse, os, re, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import autolib as A



def gate():
    """publish_gate.py, the rule the publishing uses: the converter root in the repo, one folder up in the installed work folder"""
    here = os.path.dirname(os.path.abspath(__file__))
    d = next(p for p in (os.path.join(here, "..", "..", ".."), os.path.join(here, "..")) if os.path.isfile(os.path.join(p, "publish_gate.py")))
    if d not in sys.path: sys.path.append(d)
    import publish_gate
    return publish_gate


AUTO = re.compile(r"^auto hold \d{4}-\d\d-\d\d.*bot verdict for exactly this pak")


def stale(S):
    """[(map, hold file, why)] of the automatic holds whose map has a good verdict for its current pak"""
    cl = os.path.join(S, "..", "claims")
    cur = A.current_paks(S)
    G = gate()
    table = next((p for p in (os.path.join(S, "headless.tsv"), os.path.join(S, "..", "headless.tsv")) if os.path.isfile(p)), None)
    out = []
    for m in sorted(os.listdir(cl)) if table and os.path.isdir(cl) else []:
        h = os.path.join(cl, m, "hold")
        if m not in cur or not os.path.isfile(h):
            continue
        lines = [l for l in open(h, encoding="utf-8", errors="replace").read().splitlines() if l.strip()]
        if not lines or not all(AUTO.match(l) for l in lines):
            continue
        good, why = G.decide(m, cur[m]["sha256"], table + "," + os.path.join(S, "pull", "remote_headless.tsv"), os.path.join(S, "..", "publish_exceptions.tsv"))
        if good:
            out.append((m, h, why))
    return out


def lift(S, do=True):
    done = []
    for m, h, why in stale(S):
        if do:
            os.rename(h, h + ".autolifted-" + time.strftime("%d%H%MZ", time.gmtime()))
        done.append("%s: %s" % (m, why))
    return done


if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("--state", required=True); ap.add_argument("--do", action="store_true"); a = ap.parse_args()
    for l in lift(a.state, a.do):
        print(("LIFTED " if a.do else "WOULD LIFT ") + l)
