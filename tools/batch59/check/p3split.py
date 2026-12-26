#!/usr/bin/env python3
"""p3split.py - a walk spec whose console command list is longer than one client start can take (the limit is 14000 characters) is cut into several specs, run one after the other and judged together.
No step is ever dropped: every chunk starts with the spec's leading warm item(s) (a teleport that costs almost nothing) and takes as many of the following steps as fit.
  p3split.py split <spec.json> <budget> <out prefix> [<budget of the first chunk>]   writes <prefix>.1.json, <prefix>.2.json ...; prints how many (1 = fits as it is)
  p3split.py merge <out.res> <in.res> ...   one result of the chunk results (same format as a single walk result): the steps of all chunks in order, one WALK-CHECK line
                                            (FAIL if any step died, INCONCLUSIVE if a chunk could not be judged), the volume line and KillZ of the first chunk that has them
  p3split.py cost <spec.json>               the length of the command list of that spec"""
import sys, os, re, json, subprocess
HD = os.path.dirname(os.path.abspath(__file__))


def cost(items):
    import tempfile
    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as t:
        json.dump(items, t)
    try:
        out = subprocess.run([sys.executable, "-I", os.path.join(HD, "p3_mkwalk.py"), t.name], capture_output=True, text=True).stdout.split("\n")
        return len(out[1]) if len(out) > 1 else 10 ** 9
    finally:
        os.unlink(t.name)


def split(spec, budget, first=None):
    lead = []
    while spec and spec[0]["t"] == "warm":
        lead.append(spec[0]); spec = spec[1:]
    chunks, cur = [], []
    for it in spec:
        lim = first if (first is not None and not chunks) else budget
        if cur and cost(lead + cur + [it]) > lim:
            chunks.append(cur); cur = []
        cur.append(it)
    if cur or not chunks:
        chunks.append(cur)
    return [lead + c for c in chunks]


def merge(out, ins):
    steps, vol, kz, hdr = [], None, None, None
    died = tot = norun = notj = 0; inconc = False
    for k, f in enumerate(ins):
        for l in open(f, errors="replace").read().split("\n"):
            if l.startswith("== "):
                hdr = hdr or l
            elif l.startswith("WALK-CHECK"):
                m = re.search(r"died=(\d+) of (\d+)", l)
                if m: died += int(m[1]); tot += int(m[2])
                norun += int((re.search(r"not_run=(\d+)", l) or [0, 0])[1]); notj += int((re.search(r"not_judged=(\d+)", l) or [0, 0])[1])
                inconc = inconc or "INCONCLUSIVE" in l or not m
            elif l.startswith("VOLUME-CLIENT"):
                vol = vol or l
            elif l.startswith("KillZ"):
                kz = kz or l
            elif l.strip() and not (k and re.match(r"\S+\s+warm\b", l)):       # the warm step of the later chunks is the same teleport again
                steps.append(l)
    v = "FAIL" if died else "INCONCLUSIVE" if inconc or norun else "NOT-JUDGED" if notj else "OK"
    lines = [hdr or "== ?"] + steps + ["WALK-CHECK %s died=%d of %d%s%s  (%d client runs)" % (v, died, tot, " not_run=%d" % norun if norun else "", " not_judged=%d" % notj if notj else "", len(ins))]
    if vol: lines.append(vol)
    if kz: lines.append(kz)
    open(out, "w").write("\n".join(lines) + "\n")


if __name__ == "__main__":
    a = sys.argv[1:]
    if a[:1] == ["cost"]:
        print(cost(json.load(open(a[1]))))
    elif a[:1] == ["split"]:
        ch = split(json.load(open(a[1])), int(a[2]), int(a[4]) if len(a) > 4 else None)
        for i, c in enumerate(ch, 1):
            json.dump(c, open("%s.%d.json" % (a[3], i), "w"))
        print(len(ch))
    elif a[:1] == ["merge"]:
        merge(a[1], a[2:])
    else:
        print(__doc__); sys.exit(2)
