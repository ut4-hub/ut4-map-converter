#!/usr/bin/env python3
"""score_steps.py LOG...   the team-score line of a headless Flag Run / CTF match, read from the sampled getall logs.

Per log: the score at the first sample, then every change between two samples with the FlagCaptures and the flag state around it.  How to read it (2026-12-26):
  +3 together with FlagCaptures +1 and a Held flag just before   a delivery (a capture)
  +1 at a round end, FlagCaptures unchanged                      a round that ran out of time (defenders' point)
  +3 with the flag Home and FlagCaptures unchanged               a round won without a flag (e.g. attackers all dead: FALLS maps)
The first sample can already show 3 for one team (runs with 8 or more bots) before anybody moved; that start value is not earned: start_score() returns it so
that the digest's team_score can leave it out."""
import re, sys


def samples(lines):
    """-> list of dict(score=[per team, in log order], caps=sum of FlagCaptures, obj=[flag states], state, rnd), one per `getall UTTeamInfo Score` sample"""
    out = []; cur = None
    for l in lines:
        m = re.search(r"\](\d+)\) UTTeamInfo\S* \S+\.Score = (-?\d+)", l)
        if m:
            if m.group(1) == "0": cur = dict(score=[], caps=0, obj=[], state=None, rnd=None); out.append(cur)
            if cur is not None: cur["score"].append(int(m.group(2)))
            continue
        if cur is None: continue
        m = re.search(r"\]\d+\) \w+ \S+\.(FlagCaptures|ObjectState|MatchState|CTFRound) = (\S+)", l)
        if not m: continue
        p, v = m.groups()
        if p == "FlagCaptures": cur["caps"] += int(v)
        elif p == "ObjectState": cur["obj"].append(v)
        elif p == "MatchState": cur["state"] = v
        elif p == "CTFRound": cur["rnd"] = v
    return out


def start_score(lines):
    """the team scores (summed) at the first sample: not earned in the match"""
    s = samples(lines)
    return sum(s[0]["score"]) if s else 0


def steps(lines):
    """-> list of dict(index, delta, caps_before, caps_after, flag_before, kind) for every change of the summed team score between two samples"""
    s = samples(lines); out = []
    for i in range(1, len(s)):
        a, b = s[i - 1], s[i]
        if len(a["score"]) != len(b["score"]): continue
        d = sum(b["score"]) - sum(a["score"])
        if d == 0: continue
        held = "Held" in a["obj"]
        kind = ("delivery" if b["caps"] > a["caps"] else "timeout" if d < 0 or d <= 2 else "round won without capture" if "Held" not in a["obj"] + b["obj"] else "round, flag held, no capture") if d > 0 else "reset"
        out.append(dict(index=i, delta=d, caps_before=a["caps"], caps_after=b["caps"], flag_before=",".join(a["obj"]) or "-", kind=kind))
    return out


if __name__ == "__main__":
    for f in sys.argv[1:]:
        L = open(f, errors="replace").read().splitlines()
        print("%s: start %d, %s" % (f.split("/")[-1], start_score(L), "; ".join("%+d (%s, caps %d->%d, flag %s)" % (x["delta"], x["kind"], x["caps_before"], x["caps_after"], x["flag_before"]) for x in steps(L)) or "no change"))
