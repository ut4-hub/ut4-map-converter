#!/usr/bin/env python3
"""pak_gate.py: what is checked on a finished pak BEFORE it may cost a bot test.  Called by bq.py done (host-a); command line: pak_gate.py MAP PAK [--state S].
  nav-links       the cooked navigation graph is unfinished or has no team door link (nav_links_check.py --cooked on recovered/<Map>/cooked; else on the saved level)
                  -> bq queues the graph repair by itself, once; a second time it is trouble
  start-no-floor  the build's FLOOR-CHECK names player starts without floor below them (work-mapport/<Map>_rebake.status, last line of that check)
                  -> trouble: ground was lost in the conversion (FR-LostMemories: 9 of 16 starts, 285 of 285 deaths were falls)
                  accepted by hand (the author's own gap): batch59/claims/<Map>/acceptfloor
gate() -> (class, evidence, notes); class "" = to the bot test.  A check that cannot run never holds a pak: it gives a note (event GATE-NOTE)."""
import glob, os, re, subprocess, sys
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


def gate(S, m, pak):
    if os.environ.get("AUTO_PAK_GATE") == "0":
        return "", "", []
    notes = []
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
    n = nav(m, pak)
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
