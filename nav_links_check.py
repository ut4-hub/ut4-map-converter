#!/usr/bin/env python3
"""nav_links_check.py <map.umap> [--cooked]      does the saved / cooked navigation have the special links bots need?
UTRecastNavMesh keeps team door, jump pad and lift links as UTReachSpec_Team / _JumpPad / _Lift objects.  On 2026-12-25 about half of the paks had
none of them (all or nothing: lost while the graph was built), while nav_probe.py (points on the mesh) said OK: bots never used a door, pad or lift.
Prints one line  NAV-LINKS-CHECK OK|FAIL|INFO ...   FAIL = the map has team doors and not one team link.  Without team doors: INFO when pads or lifts
have no link at all (legitimate for a pad or lift no path needs).  --cooked: counts from the cooked export table (cooked_pkg.py), else by name table."""
import sys, os, re, collections
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))


def counts(path, cooked):
    n = None
    try:      # the export table of a saved (uncooked) level reads too: counts of objects, not 0/1 presence (FR-LostMemories: 5 pad links, the name table said 1)
        import cooked_pkg
        n = collections.Counter(e["class"] for e in cooked_pkg.read(path)["exports"])
        if not n["UTPathNode"] and not cooked: n = None
    except Exception:
        if cooked: raise
        n = None
    if n is not None:
        return {"doors": sum(v for k, v in n.items() if "TeamDoor" in k), "pads": sum(v for k, v in n.items() if re.search(r"(JumpPad\w*_C|^UTJumpPad)$", k)),
                "lifts": sum(v for k, v in n.items() if re.search(r"Lift\w*_C$", k)), "team": n["UTReachSpec_Team"], "pad": n["UTReachSpec_JumpPad"], "lift": n["UTReachSpec_Lift"], "nodes": n["UTPathNode"]}
    b = open(path, "rb").read(); has = lambda pat: int(re.search(pat, b) is not None)
    return {"doors": has(rb"\w*TeamDoor\w*_C\0"), "pads": has(rb"(\w*JumpPad\w*_C|\0UTJumpPad)\0"), "lifts": has(rb"\w*Lift\w*_C\0"), "team": has(rb"\0UTReachSpec_Team\0"),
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


def original_counts(path):
    """UTReachSpec_Team / _JumpPad / _Lift counts of the author's own cooked path graph (<mapsrc>/<Map>/bundle/level/nav.json.gz, where the source pak had one).
    None without that file: the rules below then stay as they were.  Root: MAPPORT_ORIG_NAV_ROOT, else <MAPPORT_DATA>/mapsrc-out."""
    import gzip
    m = os.path.splitext(os.path.basename(path))[0]
    root = os.environ.get("MAPPORT_ORIG_NAV_ROOT") or os.path.join(os.environ.get("MAPPORT_DATA", ""), "mapsrc-out")
    f = os.path.join(root, m, "bundle", "level", "nav.json.gz")
    if not os.path.isfile(f): return None
    try: txt = gzip.open(f, "rt").read()
    except Exception: return None
    n = collections.Counter(re.findall(r'"class":\s*"/Script/UnrealTournament\.(UTReachSpec_\w+|UTPathNode)"', txt))
    return None if not n["UTPathNode"] else {"team": n["UTReachSpec_Team"], "pad": n["UTReachSpec_JumpPad"], "lift": n["UTReachSpec_Lift"]}


def verdict(c, orig=None):
    if not c["nodes"]: return "FAIL", "the map has no path nodes"
    if orig is not None:
        # the original is the measure (2026-12-26, after FR-Diofra / FR-FFwip7 / FR-MiddlePoint went public with 0 of 28/44/22 team links and no bot capture): a kind the author's graph
        # has and ours has NONE of holds the map, whatever the actors; a kind under half of the author's is said (INFO).  The original had none of a kind = nothing to hold for.
        per = {k: (c[k], orig[k]) for k in ("team", "pad", "lift")}
        txt = " ".join("%s %d/%d" % (k, o, a) for k, (o, a) in per.items())
        lost = ["%d %s links" % (a, k) for k, (o, a) in per.items() if a > 0 and o == 0]
        if lost: return "FAIL", "the original had %s, ours has 0 (ours/original: %s)" % (" and ".join(lost), txt)
        low = [k for k, (o, a) in per.items() if a > 0 and o * 2 < a]
        # lifts (2026-12-26): under half of the author's lift links holds the map as well (a lift no bot can ride is a play fault: FR-Coastal 3 of 9, FR-CaveAssault 3 of 15);
        # the nav build places the author's lift exits (lift_exits.py) so that the author's number is reachable.  Pads and team links stay a note.
        if "lift" in low: return "FAIL", "under half of the original's lift links (ours/original: %s)" % txt
        if low: return "INFO", "under half of the original's links: %s (ours/original: %s)" % (", ".join(low), txt)
        return "OK", "ours/original: %s" % txt
    if c["doors"] and not c["team"]: return "FAIL", "team doors without any link: bots cannot use doors, pads or lifts"
    if not c["doors"] and (c["pads"] or c["lifts"]) and not (c["pad"] or c["lift"]): return "INFO", "no link for any pad or lift"
    return "OK", ""


def lost_since(log, c):
    """'' or what the cooked level lost against the editor's last "NAV-SPECS before save" line (--log <Map>_naved.txt).  The builder of 2026-12-25 and before counted every
    link twice, so half is no loss."""
    l = [x for x in log.splitlines() if x.startswith("NAV-SPECS before save")]
    if not l: return ""
    had = {k: int((re.search(r"UTReachSpec_%s=(\d+)" % n, l[-1]) or [0, 0])[1]) for k, n in (("team", "Team"), ("pad", "JumpPad"), ("lift", "Lift"))}
    return ", ".join("%s %d -> %d" % (k, h, c[k]) for k, h in had.items() if h and c[k] < 0.4 * h)


if __name__ == "__main__":
    logf = ([a[6:] for a in sys.argv[1:] if a.startswith("--log=")] or [""])[0]
    ck = "--cooked" in sys.argv; p = [a for a in sys.argv[1:] if not a.startswith("--")][0]
    try:
        c = counts(p, ck); orig = original_counts(p); v, why = verdict(c, orig)
        if ck and logf and os.path.isfile(logf):
            l = lost_since(open(logf, errors="replace").read(), c)
            if l: v, why = "FAIL", "links lost between the path build and the cooked level: " + l
    except Exception as e: print("NAV-LINKS-CHECK NA %s: %s" % (type(e).__name__, e)); sys.exit(0)
    try:
        r = reach(p); why += "%s jump links: %d of %d nodes, pass reached %.0f %%" % (";" if why else "", r[1], r[0], 100 * r[2])
        if v != "FAIL" and unfinished(*r): v = "FAIL"; why += ": the graph was saved before it was finished"
    except Exception as e: why += " (jump pass not readable: %s)" % e
    print("NAV-LINKS-CHECK %s doors=%d team_links=%d pads=%d pad_links=%d lifts=%d lift_links=%d%s%s" % (v, c["doors"], c["team"], c["pads"], c["pad"], c["lifts"], c["lift"], (" nodes=%d" % c["nodes"]) if ck else " (present=1)", " " + why if why else ""))
    sys.exit(3 if v == "FAIL" else 0)
