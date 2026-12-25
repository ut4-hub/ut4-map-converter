#!/usr/bin/env python3
"""nav_links_check.py <map.umap> [--cooked]      does the saved / cooked navigation have the special links bots need?
UTRecastNavMesh keeps team door, jump pad and lift links as UTReachSpec_Team / _JumpPad / _Lift objects.  On 2026-12-25 about half of the paks had
none of them (all or nothing: lost while the graph was built), while nav_probe.py (points on the mesh) said OK: bots never used a door, pad or lift.
Prints one line  NAV-LINKS-CHECK OK|FAIL|INFO ...   FAIL = the map has team doors and not one team link.  Without team doors: INFO when pads or lifts
have no link at all (legitimate for a pad or lift no path needs).  --cooked: counts from the cooked export table (cooked_pkg.py), else by name table."""
import sys, os, re, collections
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))


def counts(path, cooked):
    if cooked:
        import cooked_pkg
        n = collections.Counter(e["class"] for e in cooked_pkg.read(path)["exports"])
        return {"doors": sum(v for k, v in n.items() if "TeamDoor" in k), "pads": sum(v for k, v in n.items() if re.search(r"JumpPad\w*_C$", k)),
                "lifts": sum(v for k, v in n.items() if re.search(r"Lift\w*_C$", k)), "team": n["UTReachSpec_Team"], "pad": n["UTReachSpec_JumpPad"], "lift": n["UTReachSpec_Lift"], "nodes": n["UTPathNode"]}
    b = open(path, "rb").read(); has = lambda pat: int(re.search(pat, b) is not None)
    return {"doors": has(rb"\w*TeamDoor\w*_C\0"), "pads": has(rb"\w*JumpPad\w*_C\0"), "lifts": has(rb"\w*Lift\w*_C\0"), "team": has(rb"\0UTReachSpec_Team\0"),
            "pad": has(rb"\0UTReachSpec_JumpPad\0"), "lift": has(rb"\0UTReachSpec_Lift\0"), "nodes": has(rb"\0UTPathNode\0")}


def reach(path):
    """How far did UT's jump link pass get?  It walks the path nodes in order; a map saved too early has no jump link from some node on.
    -> (nodes, nodes with a jump link, share of the node order up to the last one with a link).  Reads the export table (cooked or saved by the editor)."""
    import cooked_pkg
    ex = cooked_pkg.read(path)["exports"]; num = lambda e: int(e["name"].rsplit("_", 1)[1]) if e["name"][-1:].isdigit() and "_" in e["name"] else 0
    ids = sorted(num(e) for e in ex if e["class"] == "UTPathNode")
    has = {num(ex[e["outer"] - 1]) for e in ex if e["class"] == "UTReachSpec_HighJump" and e["outer"] > 0}
    if not ids: return 0, 0, 0.0
    last = max((i for i, n in enumerate(ids) if n in has), default=-1)
    return len(ids), len(has), (last + 1) / len(ids)


def unfinished(nodes, linked, share):
    """True when the empty tail cannot be chance: at least a tenth of the nodes, and 8 linked nodes would be expected in it."""
    if not nodes: return False
    tail = nodes * (1 - share); dens = linked / max(1.0, nodes * share)
    return share < 0.9 and (tail * dens >= 8 or share == 0.0 and nodes >= 200)


def verdict(c):
    if not c["nodes"]: return "FAIL", "the map has no path nodes"
    if c["doors"] and not c["team"]: return "FAIL", "team doors without any link: bots cannot use doors, pads or lifts"
    if not c["doors"] and (c["pads"] or c["lifts"]) and not (c["pad"] or c["lift"]): return "INFO", "no link for any pad or lift"
    return "OK", ""


if __name__ == "__main__":
    ck = "--cooked" in sys.argv; p = [a for a in sys.argv[1:] if not a.startswith("--")][0]
    try: c = counts(p, ck); v, why = verdict(c)
    except Exception as e: print("NAV-LINKS-CHECK NA %s: %s" % (type(e).__name__, e)); sys.exit(0)
    try:
        r = reach(p); why += "%s jump links: %d of %d nodes, pass reached %.0f %%" % (";" if why else "", r[1], r[0], 100 * r[2])
        if v != "FAIL" and unfinished(*r): v = "FAIL"; why += ": the graph was saved before it was finished"
    except Exception as e: why += " (jump pass not readable: %s)" % e
    print("NAV-LINKS-CHECK %s doors=%d team_links=%d pads=%d pad_links=%d lifts=%d lift_links=%d%s%s" % (v, c["doors"], c["team"], c["pads"], c["pad"], c["lifts"], c["lift"], "" if ck else " (present=1)", " " + why if why else ""))
    sys.exit(3 if v == "FAIL" else 0)
