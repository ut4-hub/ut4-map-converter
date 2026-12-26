#!/usr/bin/env python3
"""unpublished.py [--state S] [--no-fetch]  - S/UNPUBLISHED.md: every Blitz map that is not public, one line each: last test, what is missing, who is next.
status.py renews it every 10 minutes.  "Public" is read from the asset lists of the three map releases (S/release/<linux|mac|win>.tsv, fetched every 20 minutes
without a login), never from the archive: 11 maps pulled from the release still have their old pak there (2026-12-26: the page said 62 published, the release had 59)."""
import json, os, re, sys, time, urllib.request
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import autolib as A
REPO = os.environ.get("AUTO_RELEASE_REPO", "ut4-hub/ut4-install"); SYSTEMS = ("linux", "mac", "win"); FETCH_S = int(os.environ.get("AUTO_RELEASE_FETCH_S", "1200"))
ASSET = re.compile(r"(-Recovered)?-(Linux|Mac|Windows)NoEditor\.pak$")


def fetch(S, get=None):
    """the asset lists; a failed fetch keeps the old file (its age stands on the page)"""
    def g(u):
        return json.load(urllib.request.urlopen(urllib.request.Request("https://api.github.com/repos/%s/%s" % (REPO, u), headers={"Accept": "application/vnd.github+json"}), timeout=20))
    get = get or g; os.makedirs(os.path.join(S, "release"), exist_ok=True)
    for o in SYSTEMS:
        p = os.path.join(S, "release", o + ".tsv")
        if os.path.exists(p) and time.time() - os.path.getmtime(p) < FETCH_S:
            continue
        try:
            i, rows, n = get("releases/tags/maps-%s-v2" % o)["id"], [], 1
            while True:
                x = get("releases/%d/assets?per_page=100&page=%d" % (i, n)); rows += x; n += 1
                if len(x) < 100: break
            rows = [r for r in rows if r.get("state", "uploaded") == "uploaded"]
            if rows: A.write_text(p, "".join("%s\t%s\t%s\n" % (r["name"], (r.get("digest") or "").replace("sha256:", ""), r["updated_at"]) for r in sorted(rows, key=lambda r: r["name"])))
        except Exception as e:
            print("release list %s not fetched: %s" % (o, str(e)[:120]), file=sys.stderr)


def public(S, o="linux"):
    """{map: sha256} of the release; None when its list was never fetched"""
    try:
        return {ASSET.sub("", l.split("\t")[0]): l.rstrip("\n").split("\t")[1] for l in open(os.path.join(S, "release", o + ".tsv")) if ASSET.search(l.split("\t")[0])}
    except OSError:
        return None


def rd(p):
    try: return open(p, errors="replace").read().strip()
    except OSError: return ""


def pulled(hold):
    """True for a hold of a map that was taken offline (a line of it starts with PULL): whatever the ready record says, the map is not released"""
    return any(l.lstrip().startswith("PULL") for l in hold.splitlines())


def step(m, q, t, rec, sha, tested, hold, nav, note, handoff):
    """(what is missing, who is next): the first open step decides"""
    if note: return note, "closed"
    if q and q["state"] == "running": return "%s running on %s since %s" % (q["type"], q["host"], q["since"][11:16]), "pipeline"
    if q and q["state"] == "blocked": return "blocked: " + q["note"][:110], "coordinator"
    if q: return "%s, place %s: %s" % ("short repair" if q["type"] == "repair" else "full build", q["prio"], q["reason"][:110]), "pipeline"
    if not sha: return "no build" + (": " + t["reason"][:100] if t else ""), "troubleshooting"
    if rec.get("status") == "ready" and not pulled(hold):
        miss = [k for k, d in (("Windows", "win64"),) if not os.path.exists(os.path.join(handoff, m, d, "DONE"))]
        return "released, waits for the upload" + (" (no %s cook in the hand-off yet)" % "/".join(miss) if miss else ""), "publishing"
    if not tested: return "bot test of the new pak", "pipeline"
    if tested not in ("PASS", "WEAK", "DOOR"): return "fails its bot test (%s)%s" % (tested, ": " + t["reason"][:110] if t else ""), "troubleshooting"
    if nav == "unfinished": return "unfinished path graph, no repair queued", "coordinator"
    chk = "awaiting the client check" in str(rec.get("reason") or "")
    return ("client check, look, drop" if chk else "look and drop") + (" | hold: " + hold.replace("\n", " ")[:110] if hold else ""), "reviewer"


def write(S, now=None, handoff=None):
    import bq
    now = now or time.time(); B = os.path.normpath(os.path.join(S, "..")); W = os.path.normpath(os.path.join(B, "..")); handoff = handoff or os.environ.get("AUTO_HANDOFF", "/mnt/ut4-ddc/handoff")
    pub = {o: public(S, o) for o in SYSTEMS}
    if pub["linux"] is None: return
    uni = rd(os.path.join(S, "universe.txt")).split(); q = {r["map"]: r for r in bq.load(S)}; cur = A.current_paks(S); tr = {}
    for t in bq.trouble_rows(S): tr.setdefault(t["map"], t)
    notes = {r[0]: r[1] for r in A.read_tsv(os.path.join(S, "never.tsv"), 2, False)}          # maps that are not to be published: <map> TAB <reason>
    ver = {}
    rows_ = []
    for f in (os.path.join(B, "headless.tsv"), os.path.join(S, "pull", "remote_headless.tsv")):        # the helper runners' verdicts land only in the second file
        for l in rd(f).splitlines():
            c = l.split("\t")
            if len(c) > 13: rows_.append((c[15] if len(c) > 15 else "", c[0], c[1], c[13]))
    for _t, m_, sha_, v_ in sorted(rows_, key=lambda r: r[0]): ver.setdefault((m_, sha_), []).append(v_)      # oldest first: the last one is the later test
    try: nav = {m: c["state"] for m, c in json.load(open(os.path.join(S, "navcache.json"))).items()}
    except (OSError, ValueError): nav = {}
    rows, who = [], {}
    for m in uni:
        if m in pub["linux"]: continue
        try: rec = json.load(open(os.path.join(W, "ready", m + ".json")))
        except (OSError, ValueError): rec = {}
        sha = (cur.get(m) or {}).get("sha256", ""); v = ver.get((m, sha), []); t = tr.get(m)
        tested = "PASS" if "PASS" in v else v[-1] if v else ""
        if t and t.get("sha256", "") in ("", sha) and tested != "PASS" and t["mark"] in ("WEAK", "DOOR"): tested = t["mark"]
        miss, w = step(m, q.get(m), t, rec, sha, tested, rd(os.path.join(B, "claims", m, "hold")), nav.get(m, ""), notes.get(m), handoff)
        who[w] = who.get(w, 0) + 1
        rows.append((float(q[m]["prio"]) if m in q else 0.0, m, tested or ("not tested" if sha else "never built"), miss, w))
    order = {"publishing": 0, "reviewer": 1, "coordinator": 2, "troubleshooting": 3, "pipeline": 4, "closed": 5}
    rows.sort(key=lambda r: (order.get(r[4], 9), r[0], r[1]))
    goal = [m for m in uni if m not in notes]; age = int(now - os.path.getmtime(os.path.join(S, "release", "linux.tsv"))) // 60
    L = ["# Blitz maps that are not public", "", "generated %s, release lists %d min old" % (A.utc(now), age), "",
         "- public: Linux %d, Mac %s, Windows %s of %d to be published" % tuple([sum(m in (pub[o] or {}) for m in goal) if pub[o] is not None else "?" for o in SYSTEMS] + [len(goal)]),
         "- not public: %d (%s; closed = decided, not to be published)" % (len(rows), ", ".join("%s %d" % (k, who[k]) for k in sorted(who, key=lambda k: order.get(k, 9))))]
    for o in ("mac", "win"):
        d = [m for m in goal if m in pub["linux"] and m not in (pub[o] or {m: 1})]
        if d: L.append("- public on Linux but not on %s: %s" % (o, ", ".join(d)))
        why = {r[0]: r[2] for r in A.read_tsv(os.path.join(S, "cookfail.tsv"), 4, False) if r[1] == o}     # cook failures written by the Mac/Windows legs
        for m in d:
            if m in why: L.append("- public on Linux but not on %s: %s because: %s" % (o, m, why[m]))
    # ready records the publisher skips because a pak of the record is FAILED (publish_ready.sh names them in its log; 2026-12-26 FudgeFactory was ready for an hour and never uploaded)
    try:
        import glob as _g
        for f in sorted(_g.glob(os.path.join(W, "ready", "*.json"))):
            try: r = json.load(open(f))
            except Exception: continue
            fl = ["paks.%s.%s" % (k, c) for k, v in sorted((r.get("paks") or {}).items()) for c in ("cook", "pak") if v.get(c) == "FAILED"]
            if r.get("status") == "ready" and fl: L.append("- ready but not published (the publisher skips it): %s because: %s FAILED in the record" % (r.get("map") or os.path.basename(f)[:-5], ", ".join(fl)))
    except Exception:
        pass
    L += ["", "| map | last test of this pak | missing until release | next |", "|---|---|---|---|"] + ["| %s | %s | %s | %s |" % (m, v, x.replace("|", "/"), w) for _, m, v, x, w in rows]
    A.write_text(os.path.join(S, "UNPUBLISHED.md"), "\n".join(L) + "\n")


if __name__ == "__main__":
    a = sys.argv[1:]; S = a[a.index("--state") + 1] if "--state" in a else os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "batch59", "auto")
    if "--no-fetch" not in a: fetch(S)
    write(S); print(open(os.path.join(S, "UNPUBLISHED.md")).read())
