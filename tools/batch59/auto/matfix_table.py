#!/usr/bin/env python3
"""matfix_table.py -- which maps need NEW materials written into the shared content tree (the lent laptop's tree is read-only: such a job ends in "MATSTANDIN-FIX-CHECK FAIL").
S/matfix.tsv: map TAB number of materials that are missing / stand-ins / incomplete against the author's data (matstandin.scan) TAB date.
  matfix_table.py --state S fill [--open-only] [--limit N]   compute the rows that are missing for the open queue rows (Blitz first, then CTF/DM); prints the hit rate
  matfix_table.py --state S show                              the hit rate of the table against the open rows
Library: count(S, map) -> n or None (cannot be computed here), known(S) -> {map: n}, ensure(S, map) -> n or None (computed and stored when missing).
Paths: <base>/mapsrc-out/<Map>/mapsrc and the content tree MAPPORT_CONTENT (env, or mapport_host.env of <base>); base = S/../../.. (the mapport dir)."""
import os, re, sys, time
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE); sys.path.insert(0, os.path.normpath(os.path.join(HERE, "..", "..", "..")))
import autolib as A


def base(S): return os.environ.get("MATFIX_BASE") or os.path.normpath(os.path.join(S, "..", "..", ".."))


def content_root(S):
    c = os.environ.get("MAPPORT_CONTENT")
    if c: return c
    try:
        m = re.search(r"MAPPORT_CONTENT=(\S+)", open(os.path.join(base(S), "mapport_host.env")).read()); return m.group(1) if m else ""
    except OSError: return ""


def known(S):
    return {r[0]: int(r[1]) for r in A.read_tsv(os.path.join(S, "matfix.tsv"), 3, False) if r[1].isdigit()}


def count(S, m):
    """number of materials of the map that would have to be written; None = cannot be told here (no source or no content tree)"""
    src = os.path.join(base(S), "mapsrc-out", m, "mapsrc"); cr = content_root(S)
    if not os.path.isdir(os.path.join(src, "materials")) or not cr or not os.path.isdir(cr): return None
    try:
        import matstandin
        return sum(1 for x in matstandin.scan(src, cr) if x[2] != "ok")
    except Exception:
        return None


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
