#!/usr/bin/env python3
"""pak_gate.py: what is checked on a finished pak BEFORE it may cost a bot test.  Called by bq.py done (host-a); command line: pak_gate.py MAP PAK [--state S].
  nav-links       the cooked navigation graph is unfinished or has no team door link (nav_links_check.py --cooked on recovered/<Map>/cooked; else on the saved level)
                  -> bq queues the graph repair by itself, once; a second time it is trouble
  start-no-floor  the build's FLOOR-CHECK names player starts without floor below them (work-mapport/<Map>_rebake.status, last line of that check)
                  -> trouble: ground was lost in the conversion (FR-LostMemories: 9 of 16 starts, 285 of 285 deaths were falls)
                  accepted by hand (the author's own gap): batch59/claims/<Map>/acceptfloor
gate() -> (class, evidence, notes); class "" = to the bot test.  A check that cannot run never holds a pak: it gives a note (event GATE-NOTE)."""
import glob, os, re, subprocess, sys, time
HERE = os.path.dirname(os.path.abspath(__file__))


def tool():
    for p in (os.environ.get("AUTO_NAVCHECK", ""), os.path.join(HERE, "..", "nav_links_check.py"), os.path.join(HERE, "..", "..", "..", "nav_links_check.py")):
        if p and os.path.isfile(p):
            return p
    return None


def nav(m, pak):
    rec = os.path.dirname(os.path.dirname(os.path.abspath(pak)))
    ck = [p for p in glob.glob(os.path.join(glob.escape(rec), "cooked", "Linux", "**", "RecoveredMaps", glob.escape(m) + ".umap"), recursive=True)]
    saved = os.path.join(rec, m + ".umap")
    ck = [p for p in ck if not os.path.isfile(saved) or os.path.getmtime(p) >= os.path.getmtime(saved) - 60] or []      # left over from an older build: not this pak's
    t = tool()
    if not t or not (ck or os.path.isfile(saved)):
        return "NAV-LINKS-CHECK NA no %s" % ("checker" if not t else "level beside the pak")
    try:
        r = subprocess.run([sys.executable, t, ck[0], "--cooked"] if ck else [sys.executable, t, saved], capture_output=True, text=True, timeout=180)
        return (r.stdout.strip().splitlines() or ["NAV-LINKS-CHECK NA no output"])[-1]
    except Exception as e:
        return "NAV-LINKS-CHECK NA %s" % e


def floor(S, m):
    W = os.path.dirname(os.path.dirname(os.path.abspath(S)))
    try:
        L = [l.strip() for l in open(os.path.join(W, m + "_rebake.status"), errors="replace") if "FLOOR-CHECK" in l]
    except OSError:
        L = []
    return (L[-1] if L else "FLOOR-CHECK NA no line in the build status"), os.path.isfile(os.path.join(os.path.dirname(os.path.abspath(S)), "claims", m, "acceptfloor"))


NODE_RATIO_FAIL = 0.5      # below half the author nodes is a FAIL (Garden 49 of 1290); 0.5 to 0.8 stays a note (LavaGiant 274 of 506 = 0.54 was wrong too, 499 of 506 is right)


def node_ratio_verdict(ours, author):
    """-> "FAIL" (our graph has under NODE_RATIO_FAIL of the author's path nodes), "OK", or "NA" (a number is missing).  A finding for the reviewers like the note; no release waits for it."""
    if not ours or not author:
        return "NA"
    return "FAIL" if ours / float(author) < NODE_RATIO_FAIL else "OK"


def node_ratio(ours, author):
    """-> (ratio or None, note).  ours/author path nodes: below 0.8 a finding for the reviewers (never a hold), below 0.6 look for ground without navmesh."""
    if not ours or not author:
        return None, ""
    r = ours / float(author)
    if r >= 0.8:
        return r, ""
    if r < NODE_RATIO_FAIL:
        return r, "NODE-RATIO FAIL %.2f ours=%d author=%d (under %.2f of the author's graph (can still go out when bots pass with captures from both sides): a floor without collision geometry or a nav build that started too early)" % (r, ours, author, NODE_RATIO_FAIL)
    return r, "NODE-RATIO %.2f ours=%d author=%d%s" % (r, ours, author, " look for ground without navmesh" if r < 0.6 else "")


def nodes_of(navline):
    """path nodes counted in the cooked level, from the NAV-LINKS-CHECK line (nodes=N, only printed for a cooked level)."""
    mo = re.search(r"\bnodes=(\d+)", navline or "")
    return int(mo.group(1)) if mo else None


def author_route_note(S, m, ours=None):
    """AUTHOR-ROUTE note + one row per (map, source checksum) in <S>/author_route.tsv.  Never raises, never holds: ("", "") when the source is not here.  -> (AUTHOR-ROUTE note, NODE-RATIO note or "").
    The source is mapsrc-out/<Map> (nav.json.gz + mapsrc/map.json) beside the work folder, or AUTO_MAPSRC/<Map>."""
    try:
        import hashlib
        sys.path[:0] = [os.path.join(HERE, "..", "check"), os.path.join(HERE, "..")]      # repo: check/; host: the legs lie in work-mapport
        import author_route as AR
        W = os.path.dirname(os.path.dirname(os.path.abspath(S)))
        src = os.path.join(os.environ.get("AUTO_MAPSRC") or os.path.join(os.path.dirname(W), "mapsrc-out"), m)
        nav, mp = os.path.join(src, "bundle", "level", "nav.json.gz"), os.path.join(src, "mapsrc", "map.json")
        if not (os.path.isfile(nav) and os.path.isfile(mp)):
            return ("", "")
        h = hashlib.sha256()
        for p in (nav, mp):
            with open(p, "rb") as f:
                for blk in iter(lambda: f.read(1 << 20), b""):
                    h.update(blk)
        ck = h.hexdigest()[:12]
        d = AR.evaluate(AR._load(nav), AR._load(mp), name=m)
        ratio, rnote = node_ratio(ours, d.get("total"))
        tsv = os.path.join(S, "author_route.tsv")
        have = set()
        try:
            for l in open(tsv, errors="replace"):
                p = l.rstrip("\n").split("\t")
                if len(p) > 3:
                    have.add((p[1], p[2], p[8] if len(p) > 8 else "-"))
        except OSError:
            pass
        if (m, ck, str(ours or "-")) not in have:
            row = [time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), m, ck, d["verdict"], ",".join(d.get("legs", [])),
                   "%s/%s" % (d.get("reached", "-"), d.get("total", "-")), d.get("unlimited", "-"), (d.get("why", "") or "-").replace("\t", " ")[:160],
                   str(ours or "-"), str(d.get("total", "-")), "%.2f" % ratio if ratio is not None else "-"]
            os.makedirs(S, exist_ok=True)
            new = not os.path.isfile(tsv)
            with open(tsv, "a") as f:
                if new:
                    f.write("time\tmap\tsource_sha12\tverdict\tlegs\treached\tunlimited\twhy\tours_nodes\tauthor_nodes\tratio\n")
                f.write("\t".join(row) + "\n")
        return ("AUTHOR-ROUTE %s source=%s %s" % (d["verdict"], ck, ",".join(d.get("legs", [])))[:160], rnote)
    except Exception as e:
        return ("AUTHOR-ROUTE NA %s" % str(e)[:80], "")


def gate(S, m, pak):
    if os.environ.get("AUTO_PAK_GATE") == "0":
        return "", "", []
    notes = []
    n = nav(m, pak)
    ar = author_route_note(S, m, nodes_of(n))
    for x in ar:
        if x:
            notes.append(x)
    fl, acc = floor(S, m)
    mo = re.search(r"FLOOR-CHECK FAIL fall=(\d+).*?\[[^\]]*\bstart:(\d+)", fl)
    # DEEP = there is floor, only far below (FR-Spacecadet_01: the unused default PlayerStart at the origin, 1604 uu up): the check's own line holds the release, not the test
    named = re.findall(r"START:([^ (]+)\([^)]*\)(\w*)", fl)
    lost = bool(mo) and int(mo.group(1)) > 0 and (not named or any(not d.startswith(("deep", "high")) for _, d in named))
    if mo and not lost:
        notes.append(fl[:160])
    if lost and not acc:
        return "start-no-floor", "%s player start(s) without floor: %s" % (mo.group(2), fl[:300]), notes
    if " NA" in fl:
        notes.append(fl[:120])
    if n.startswith("NAV-LINKS-CHECK FAIL"):
        return "nav-links", n[:300], notes
    if n.startswith("NAV-LINKS-CHECK NA"):
        notes.append(n[:120])
    return "", "", notes


if __name__ == "__main__":
    a = sys.argv[1:]; S = "."
    if "--state" in a:
        i = a.index("--state"); S = a[i + 1]; del a[i:i + 2]
    print(gate(S, a[0], a[1]))
