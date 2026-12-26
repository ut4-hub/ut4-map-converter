#!/usr/bin/env python3
"""nologic_check.py -- actors without function in the release text.

audit_census.py writes <Map>-accounting.json "built_without_logic": {class path: {"n": N, "what": "timeline movement, rally activation"}} for
Blueprint classes the bp-actors leg rebuilt as plain actors whose author version has a graph.  Such an actor stands where the author put it but
does nothing (a trebuchet that never fires, a hatch that never opens).  A release names it: the release text mentions the class (or a word of
its name), or the caller gives a reason (--nologic-ok).  FR-CastleTest03 went out without a sentence although its trebuchets do not fire.
"""
import json, re

STOP = {"spawn", "class", "actor", "blueprint", "static", "light", "lights", "trigger"}


def leaf(cp):
    c = str(cp).rsplit(".", 1)[-1]
    return c[:-2] if c.endswith("_C") else c


def words(cls):
    """(core, tokens): the class name without BP_ / _C as letters only, and its camel / underscore words of 6 letters or more"""
    c = re.sub(r"(_BP|_bp)$", "", re.sub(r"^BP_", "", leaf(cls)))
    core = re.sub(r"[^a-z]", "", c.lower())
    toks = [t.lower() for t in re.findall(r"[A-Z]?[a-z]{2,}|[A-Z]{2,}(?![a-z])", c)]
    return core, [t for t in toks if len(t) >= 6 and t not in STOP]


def named(cls, text):
    t = re.sub(r"[^a-z]", "", (text or "").lower())
    core, toks = words(cls)
    return bool(core) and (core in t or any(k in t for k in toks))


def lines(acc):
    """['<class xN: what>', ...] of an accounting dict, sorted"""
    return ["%s x%d: %s" % (leaf(cp), v.get("n", 1), v.get("what", "")) for cp, v in sorted(((acc or {}).get("built_without_logic") or {}).items())]


def refusal(acc, text, nologic_ok):
    """None, or the sentence release_map.py refuses with"""
    bw = (acc or {}).get("built_without_logic") or {}
    if not bw or (nologic_ok or "").strip():
        return None
    open_ = ["%s x%d: %s" % (leaf(cp), v.get("n", 1), v.get("what", "")) for cp, v in sorted(bw.items()) if not named(cp, text)]
    if not open_:
        return None
    return "actors without function: %s, name them in --text or give --nologic-ok <reason>" % "; ".join(open_)


if __name__ == "__main__":
    import sys
    print(json.dumps(lines(json.load(open(sys.argv[1])))))
