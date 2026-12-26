#!/usr/bin/env python3
"""matfix_table.py -- which maps need NEW materials written into the shared content tree (the lent laptop's tree is read-only: such a job ends in "MATSTANDIN-FIX-CHECK FAIL").
S/matfix.tsv: map TAB number of materials that are missing / stand-ins / incomplete against the author's data (matstandin.scan) TAB date.
  matfix_table.py --state S fill [--open-only] [--limit N]   compute the rows that are missing for the open queue rows (Blitz first, then CTF/DM); prints the hit rate
  matfix_table.py --state S show                              the hit rate of the table against the open rows
Library: count(S, map) -> n or None (cannot be computed here), known(S) -> {map: n}, ensure(S, map) -> n or None (computed and stored when missing).
Paths: <base>/mapsrc-out/<Map>/mapsrc and the content tree MATFIX_CONTENT (of the laptop; see content_root); base = S/../../.. (the mapport dir).
  matfix_table.py --state S compute <materials root> <content root> <maps file>   on the laptop host/container: prints "map TAB n" lines to be added to S/matfix.tsv (matfix_table.py merge)"""
import os, re, sys, time
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE); sys.path.insert(0, os.path.normpath(os.path.join(HERE, "..", "..", "..")))
import autolib as A


def base(S): return os.environ.get("MATFIX_BASE") or os.path.normpath(os.path.join(S, "..", "..", ".."))


def content_root(S):
    """the content tree of the HOST THAT WILL BUILD (the laptop's own, not the queue host's: the queue host's tree already holds the materials earlier jobs wrote into it, so it would say 0 for a map
    the laptop still cannot build).  Only MATFIX_CONTENT names it; without it nothing is computed here and a map stays unknown (= not for the laptop)."""
    return os.environ.get("MATFIX_CONTENT", "")


def known(S):
    return {r[0]: int(r[1]) for r in A.read_tsv(os.path.join(S, "matfix.tsv"), 3, False) if r[1].isdigit()}


BSP_LIMIT = 2.0     # percent: the build's own BSP-MATERIAL-CHECK limit (rebuild_bsp_textured.py)


def treelist():
    """MATFIX_TREELIST: the host's content tree as one /Game/... package path per line (the laptop's own, made there); without it the BSP measure cannot be taken"""
    p = os.environ.get("MATFIX_TREELIST", "")
    return p if p and os.path.isfile(p) else ""


def bsp_share(S, m):
    """percent of the BSP surfaces of the map that name a material the host's tree (and the base pak) does not have = what BSP-MATERIAL-CHECK would find after the build;
    None = cannot be told here (no bundle or no tree list)"""
    import json, matfix_bsp
    b = base(S); d = os.path.join(b, "mapsrc-out", m)
    try:
        f = json.load(open(os.path.join(d, "mapsrc", "bundle.json")))["file"]
    except Exception:
        return None
    bundle = os.path.join(d, f); tl = treelist()
    if not os.path.isfile(bundle) or not tl: return None
    try:
        named, miss = matfix_bsp.share(bundle, matfix_bsp.present_fn(tl, os.path.join(b, "work-mapport", "basepak-mac.list")))
    except Exception:
        return None
    return 100.0 * miss / named if named else 0.0


def count(S, m):
    """what keeps a read-only host from this map: the materials that would have to be written (matstandin.scan) plus 1 when more than BSP_LIMIT percent of its BSP surfaces name a
    material the tree lacks (2026-12-26 CTF-Beatitude-UT99_metal-4, Gauntlet, CheckMate: 100 percent of the surfaces ended on the fallback); None = cannot be told here"""
    src = os.path.join(base(S), "mapsrc-out", m, "mapsrc"); cr = content_root(S)
    if not os.path.isdir(os.path.join(src, "materials")) or not cr or not os.path.isdir(cr): return None
    try:
        import matstandin
        n = sum(1 for x in matstandin.scan(src, cr) if x[2] != "ok")
    except Exception:
        return None
    sh = bsp_share(S, m)
    if sh is None: return None
    return n + (1 if sh > BSP_LIMIT else 0)


def ensure(S, m):
    k = known(S)
    if m in k: return k[m]
    n = count(S, m)
    if n is not None:
        with A.lock(S, "matfix.lock"):
            if m not in known(S): A.append_line(os.path.join(S, "matfix.tsv"), [m, str(n), A.utc()[:10]])
    return n


def open_maps(S):
    import bq
    rows = [r for r in bq.load(S) if r["state"] == "queued"]
    rows.sort(key=lambda r: (0 if r["map"].startswith("FR-") else 1, r["map"]))
    return [r["map"] for r in rows]


def rate(S):
    ms = open_maps(S); k = known(S); ctf = [m for m in ms if not m.startswith("FR-")]; blitz = [m for m in ms if m.startswith("FR-")]
    def line(name, l): return "%s: %d open, %d known, %d need no material (laptop can take), %d need some, %d unknown" % (name, len(l), sum(m in k for m in l), sum(k.get(m) == 0 for m in l), sum(k.get(m, 0) > 0 for m in l), sum(m not in k for m in l))
    return line("Blitz", blitz) + "\n" + line("CTF/DM", ctf)


def main(a):
    S = a[a.index("--state") + 1]; cmd = a[a.index("--state") + 2] if len(a) > a.index("--state") + 2 else "show"
    if cmd == "fill":
        lim = int(a[a.index("--limit") + 1]) if "--limit" in a else 10 ** 9; n = 0
        for m in open_maps(S):
            if m in known(S): continue
            if n >= lim: break
            ensure(S, m); n += 1
    print(rate(S)); return 0


if __name__ == "__main__": sys.exit(main(sys.argv[1:]))
