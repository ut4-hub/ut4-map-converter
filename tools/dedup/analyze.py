#!/usr/bin/env python3
"""analyze.py <data dir> <out dir>   - the numbers of docs/ASSET-DUPLICATION.md (see tools/dedup/README.md for the inputs).
Reads h59*.tsv, horig*.tsv, hbase.tsv (pak_hashes.py) and r*.tsv (mapsrc_refs.py, in priority order by name);
writes report.txt, asset-duplication-top.tsv and asset-name-reuse.tsv into <out dir>."""
import sys, os, re, glob, collections as C, statistics as st
D, OUT = sys.argv[1], sys.argv[2]
EXT = re.compile(r"\.(uasset|umap|uexp|ubulk|uptnl)$", re.I)
TEST = re.compile(r"^(T-.*|FR-T\d+)$")
GB, MB = 1e9, 1e6
rep = open(os.path.join(OUT, "report.txt"), "w")
def P(*a): print(*a, file=rep)
def gametype(m):
    p = re.split(r"[-_]", m)[0].upper()
    return p if p in ("FR", "CTF", "DM", "AS", "BT", "BR") else "other"
def read_paks(pattern):
    """-> {(map, platform): {asset key: [(ext, sha1, stored, unpacked)]}}, display names"""
    maps, names = {}, {}
    for f in sorted(glob.glob(os.path.join(D, pattern))):
        for line in open(f, encoding="utf-8", errors="replace"):
            r = line.rstrip("\n").split("\t")
            if r[1] == "!ERROR": continue
            base = os.path.basename(r[0])
            m = re.match(r"(.+?)(-Recovered)?-(Linux|Mac|Windows)NoEditor", base)
            name = m.group(1) if m else re.sub(r"(-WindowsNoEditor)?(\.pak)+$", "", base)
            plat = m.group(3) if m else "Windows"
            if TEST.match(name) or r[1].endswith("-version.txt"): continue
            e = EXT.search(r[1])
            key = EXT.sub("", r[1]); k = key.lower(); names.setdefault(k, key)
            maps.setdefault((r[0], name, plat), {}).setdefault(k, []).append(
                ((e.group(1).lower() if e else ""), r[4], int(r[2]), int(r[3])))
    out, seen = {}, set()
    for (path, name, plat), a in sorted(maps.items()):
        for v in a.values(): v.sort()
        sig = (plat, hash(tuple(sorted((k, tuple(x[1] for x in v)) for k, v in a.items()))))
        if sig in seen: continue                                   # the same pak stored twice
        seen.add(sig); n, i = name, 2
        while (n, plat) in out: n, i = "%s#%d" % (name, i), i + 1  # two different paks, one name
        out[(n, plat)] = a
    return out, names
ver = lambda v: tuple(x[1] for x in v)
size = lambda v: sum(x[2] for x in v)
def folder(k, depth=3):
    p = k.split("/")[:-1]
    if p[:1] == ["engine"]: depth = 3
    if p[:3] == ["unrealtournament", "content", "restrictedassets"]: depth = 4
    return "/".join(p[:depth]) or "/"
def short(k): return k.replace("unrealtournament/content/", "/Game/").replace("engine/content/", "/Engine/")
def dup_stats(maps, label):
    """totals, by folder, distribution; returns {asset: Counter(version)} and {(asset, version): bytes}"""
    vers, vsize, files = C.defaultdict(C.Counter), {}, {}
    total = nfile = 0
    for a in maps.values():
        for k, v in a.items():
            vers[k][ver(v)] += 1; vsize[(k, ver(v))] = size(v)
            for x in v: total += x[2]; nfile += 1; files[x[1]] = x[2]
    uniq = sum(files.values()); N = len(maps)
    P("\n## %s: %d maps" % (label, N))
    P("stored bytes %.3f GB, %d entries; unique by sha1 %.3f GB, %d; duplicate %.3f GB = %.1f%%" %
      (total / GB, nfile, uniq / GB, len(files), (total - uniq) / GB, 100 * (total - uniq) / total))
    nv = sum(len(c) for c in vers.values())
    P("distinct asset paths %d, distinct (path, content) %d" % (len(vers), nv))
    return vers, vsize, total, N
def folder_table(maps, top=18):
    tot, seen, uni = C.Counter(), set(), C.Counter()
    for a in maps.values():
        for k, v in a.items():
            f = folder(k); tot[f] += size(v)
            for x in v:
                if x[1] not in seen: seen.add(x[1]); uni[f] += x[2]
    P("\n| folder | in all paks GB | unique GB | duplicate GB |\n|---|---|---|---|")
    for f in sorted(tot, key=lambda f: uni[f] - tot[f])[:top]:
        P("| %s | %.3f | %.3f | %.3f |" % (short(f + "/")[:-1], tot[f] / GB, uni[f] / GB, (tot[f] - uni[f]) / GB))
def freq_table(vers, vsize, N):
    P("\n| same content in at least | assets | one copy of each, MB | bytes in all paks, GB |\n|---|---|---|---|")
    for lab, t in (("2 maps", 2), ("5 maps", 5), ("10 maps", 10), ("5%", .05), ("10%", .10), ("25%", .25), ("50%", .50)):
        m = t if t >= 1 else max(2, -int(-t * N // 1))
        sel = [(k, v, c) for k, cc in vers.items() for v, c in cc.items() if c >= m]
        P("| %s (%d) | %d | %.1f | %.3f |" % (lab, m, len({k for k, _, _ in sel}), sum(vsize[(k, v)] for k, v, _ in sel) / MB,
                                             sum(vsize[(k, v)] * c for k, v, c in sel) / GB))
def packs(maps, vers, vsize, total, N, thresholds):
    P("\n| pack: content in at least | assets | pack MB | removed from map paks GB | net saving, all %d maps GB | net %% | maps to break even | net for a player with 1 / 5 / 20 / 50 maps, MB (+ = downloads more) |" % N)
    P("|---|---|---|---|---|---|---|---|")
    for lab, t in thresholds:
        m = t if t >= 1 else max(2, -int(-t * N // 1))
        pack = {}
        for k, cc in vers.items():
            v, c = cc.most_common(1)[0]
            if c >= m: pack[k] = v
        psize = sum(vsize[(k, v)] for k, v in pack.items())
        per = [sum(size(x) for k, x in a.items() if pack.get(k) == ver(x)) for a in maps.values()]
        rem, mean = sum(per), sum(per) / len(per)
        P("| %s (%d) | %d | %.0f | %.3f | %.3f | %.1f | %.0f | %s |" % (lab, m, len(pack), psize / MB, rem / GB, (rem - psize) / GB,
          100 * (rem - psize) / total, psize / mean if mean else 0, " / ".join("%+.0f" % ((psize - n * mean) / MB) for n in (1, 5, 20, 50))))
def conflicts(vers, vsize, maps):
    bad = {k: cc for k, cc in vers.items() if len(cc) > 1}
    P("\npaths with more than one content: %d of %d; map copies that differ from the most common content: %d (%.3f GB)" %
      (len(bad), len(vers), sum(sum(c.values()) - c.most_common(1)[0][1] for c in bad.values()),
       sum(sum(vsize[(k, v)] * n for v, n in cc.most_common()[1:]) for k, cc in bad.items()) / GB))
    fc = C.Counter(folder(k) for k in bad)
    P("by folder: " + "; ".join("%s %d" % (short(f + "/")[:-1], n) for f, n in fc.most_common(10)))
    shared = {k for k, cc in vers.items() if sum(cc.values()) >= 10}
    P("of the %d paths present in >=10 maps, %d have more than one content" % (len(shared), len(shared & set(bad))))
    ex = C.Counter(); same_len = diff_len = 0
    first = {}
    for a in maps.values():
        for k, v in a.items():
            if k in bad: first.setdefault((k, ver(v)), v)
    for k, cc in bad.items():
        a = first[(k, cc.most_common(1)[0][0])]
        for v, _ in cc.most_common()[1:]:
            b = first[(k, v)]
            if [(x[0], x[3]) for x in a] == [(x[0], x[3]) for x in b]: same_len += 1
            else: diff_len += 1
            da = {x[0]: x[1] for x in a}
            ex["+".join(sorted(x[0] for x in b if da.get(x[0]) != x[1])) or "file set"] += 1
    P("variants vs the most common one: same unpacked length %d, different length %d; differing parts: %s" %
      (same_len, diff_len, ", ".join("%s %d" % i for i in ex.most_common(6))))
    P("\n| most-shared paths with several contents | maps | contents | share of most common |\n|---|---|---|---|")
    for k in sorted(bad, key=lambda k: -sum(bad[k].values()))[:12]:
        t = sum(bad[k].values())
        P("| %s | %d | %d | %.0f%% |" % (short(k), t, len(bad[k]), 100 * bad[k].most_common(1)[0][1] / t))

# ---- 5.9 paks
m59, n59 = read_paks("h59*.tsv")
base, _ = read_paks("hbase.tsv"); base = next(iter(base.values()))
results = {}
for plat in ("Linux", "Windows", "Mac"):
    maps = {n: a for (n, p), a in m59.items() if p == plat}
    vers, vsize, total, N = dup_stats(maps, "5.9 built paks, " + plat)
    P("maps by type: " + ", ".join("%s %d" % i for i in C.Counter(map(gametype, maps)).most_common()))
    th = (("2 maps", 2), ("5 maps", 5), ("10 maps", 10), ("5%", .05), ("10%", .10), ("25%", .25), ("50%", .50))
    if plat == "Linux":
        results = (maps, vers, vsize, total, N)
        folder_table(maps); freq_table(vers, vsize, N); packs(maps, vers, vsize, total, N, th); conflicts(vers, vsize, maps)
    else:
        packs(maps, vers, vsize, total, N, (("2 maps", 2), ("10%", .10), ("25%", .25)))
maps, vers, vsize, total, N = results
# ---- the published subset (names from rel-linux.tsv, the release's asset list)
rel = {re.sub(r"(-Recovered)?-LinuxNoEditor\.pak$", "", l.split("\t")[0]) for l in open(os.path.join(D, "rel-linux.tsv")) if "NoEditor.pak" in l}
pm = {n: a for n, a in maps.items() if n in rel}
pv, ps, pt, pn = dup_stats(pm, "published Linux map paks (subset of the above)")
packs(pm, pv, ps, pt, pn, (("5 maps", 5), ("10 maps", 10), ("10%", .10)))
# ---- base pak against map paks
inbase = C.Counter(); by = C.Counter(); notin = C.Counter()
for a in maps.values():
    for k, v in a.items():
        top = "RestrictedAssets" if "/restrictedassets/" in k else "StarterContent" if "/startercontent/" in k else None
        if k in base:
            c = "same bytes" if ver(base[k]) == ver(v) else "different bytes"; inbase[c] += 1; by[c] += size(v)
        elif top: notin[top] += 1; by[top] += size(v)
bt = C.Counter()
for k, v in base.items():
    for s in ("restrictedassets", "startercontent"):
        if "/%s/" % s in k: bt[s] += 1
P("\n## Base pak (Linux)\nassets %d, %.2f GB; restrictedassets %d, startercontent %d" % (len(base), sum(map(size, base.values())) / GB, bt["restrictedassets"], bt["startercontent"]))
P("map pak copies of a path the base pak has: same bytes %d (%.3f GB), different bytes %d (%.3f GB)" % (inbase["same bytes"], by["same bytes"] / GB, inbase["different bytes"], by["different bytes"] / GB))
for t in ("RestrictedAssets", "StarterContent"):
    P("%s copies in map paks that the base pak does NOT have: %d, %.3f GB" % (t, notin[t], by[t] / GB))
# ---- original 4.15 paks
orig, on = read_paks("horig*.tsv")
orig = {n: a for (n, p), a in orig.items()}
overs, ovsize, ototal, ON = dup_stats(orig, "original 4.15 community paks (Windows)")
folder_table(orig, 14); freq_table(overs, ovsize, ON)
packs(orig, overs, ovsize, ototal, ON, (("2 maps", 2), ("5 maps", 5), ("1%", .01), ("25 maps", 25), ("5%", .05), ("10%", .10), ("25%", .25)))
conflicts(overs, ovsize, orig)
# ---- source records
def norm(n): return re.sub(r"(-windowsnoeditor|-recovered)$", "", n.lower().split("#")[0])
recs = {}
for f in sorted(glob.glob(os.path.join(D, "r*.tsv"))):
    this = C.defaultdict(list)
    for line in open(f, encoding="utf-8", errors="replace"):
        r = line.rstrip("\n").split("\t")
        if len(r) == 7 and not TEST.match(r[0]) and not r[3].startswith("?/heightmaps/"): this[r[0]].append(r[1:])
    for m, l in this.items(): recs.setdefault(m, l)
seen, uniq = set(), {}
for m, l in sorted(recs.items()):                                   # one record per source pak
    sha = l[0][0]
    if sha != "-" and sha in seen: continue
    seen.add(sha); uniq[m] = l
recs = uniq; R = len(recs)
def pkg(path): return path.replace("/Game/", "unrealtournament/content/").replace("/Engine/", "engine/content/").lstrip("/").lower()
flat = {}
for k in list(base) + list(n59) + list(on):
    flat.setdefault(k.replace("unrealtournament/content/", "game/").replace("engine/content/", "engine/").replace("/", "_"), k)
refs = C.defaultdict(set); hashes = C.defaultdict(C.Counter); ext = C.Counter(); cls = {}; unk = C.defaultdict(set); src = {}
for m, l in recs.items():
    for sha, kind, path, klass, h, n in l:
        if path.startswith("?/"):
            stem = path.split("/", 2)[2]; k = flat.get(stem.lower())
            if k is None: unk[stem.lower()].add(m); continue
        else: k = pkg(path)
        refs[k].add(m); cls.setdefault(k, klass)
        if kind == "B": hashes[k][h] += 1; src[(norm(m), k)] = h
        else: ext[k] += 1
P("\n## source records: %d maps; by type: %s" % (R, ", ".join("%s %d" % i for i in C.Counter(map(gametype, recs)).most_common())))
names = C.defaultdict(set); npaths = C.defaultdict(set)
for k, ms in refs.items(): n = k.rsplit("/", 1)[-1]; names[n] |= ms; npaths[n].add(k)
for lab, d in (("asset path", refs), ("asset name (leaf, any folder)", names)):
    P("%s: %d distinct; " % (lab, len(d)) + "; ".join(">=%s %d" % (x, sum(1 for s in d.values() if len(s) >= (y if y >= 1 else y * R)))
      for x, y in (("2", 2), ("5", 5), ("10", 10), ("5%", .05), ("10%", .10), ("25%", .25), ("50%", .50))))
P("names used under more than one path: %d" % sum(1 for n in npaths if len(npaths[n]) > 1))
P("unresolved bundle file stems (no path): %d, shared by >=2 maps %d" % (len(unk), sum(1 for s in unk.values() if len(s) > 1)))
def status(k):
    h = hashes.get(k)
    if k in base: return "in base pak"
    if not h: return "name only (no bytes in records)"
    if sum(h.values()) < 2: return "one copy with bytes"
    if len(h) == 1: return "verified same" + ("" if not ext[k] else " (where bytes exist)")
    return "differs: %d contents" % len(h)
st_count = C.Counter(status(k).split(":")[0].split(" (")[0] for k, s in refs.items() if len(s) >= 2)
P("paths in >=2 maps, by what is known of their content: " + ", ".join("%s %d" % i for i in st_count.most_common()))
multi = [k for k in refs if sum(hashes[k].values()) >= 2]
P("paths with source bytes in >=2 maps: %d, identical in all of them %d, differing %d" % (len(multi), sum(len(hashes[k]) == 1 for k in multi), sum(len(hashes[k]) > 1 for k in multi)))
# sizes: 5.9 measured, else 4.15 original scaled by the ratio seen on assets measured in both
def med(vers, vsize, k):
    cc = vers.get(k)
    return vsize[(k, cc.most_common(1)[0][0])] if cc else None
s59 = {}
for (n, p), a in m59.items():
    if p == "Linux":
        for k, v in a.items(): s59.setdefault(k, C.Counter())[ver(v)] += 1; vsize[(k, ver(v))] = size(v)
both = [k for k in s59 if k in overs and "/recoveredmaps/" not in k]
ratio = sum(med(s59, vsize, k) for k in both) / max(1, sum(med(overs, ovsize, k) for k in both))
P("5.9/4.15 stored size on %d assets present in both: %.2f" % (len(both), ratio))
def est(k):
    if k in base: return 0, "in base"
    a = med(s59, vsize, k)
    if a is not None: return a, "measured 5.9"
    a = med(overs, ovsize, k)
    if a is not None: return a * ratio, "estimated from 4.15"
    return None, "no size"
P("\n| referenced by at least | paths | in base pak | not in base: measured 5.9 size | estimated from 4.15 | no size | not-in-base MB | of which sources verified same / differ / name only |\n|---|---|---|---|---|---|---|---|")
for lab, t in (("2 maps", 2), ("5 maps", 5), ("10 maps", 10), ("5%", .05), ("10%", .10), ("25%", .25), ("50%", .50)):
    m = t if t >= 1 else max(2, -int(-t * R // 1))
    sel = [k for k, s in refs.items() if len(s) >= m]
    e = {k: est(k) for k in sel}; c = C.Counter(x[1] for x in e.values())
    out = [k for k in sel if k not in base]
    sc = C.Counter(status(k).split(":")[0].split(" (")[0] for k in out)
    P("| %s (%d) | %d | %d | %d | %d | %d | %.0f | %d / %d / %d |" % (lab, m, len(sel), c["in base"], c["measured 5.9"], c["estimated from 4.15"], c["no size"],
      sum(x[0] or 0 for x in e.values()) / MB, sc["verified same"], sc["differs"], sc["name only"]))
# determinism: one source content cooked into several 5.9 paks
grp = C.defaultdict(C.Counter)
for (n, p), a in m59.items():
    for k, v in a.items():
        h = src.get((norm(n), k))
        if h and p == "Linux": grp[(k, h)][ver(v)] += 1
g = [c for c in grp.values() if sum(c.values()) >= 2]
P("\n## determinism\nrecovered assets with equal source bytes in >=2 built Linux paks: %d groups; one cooked content %d, several %d; map copies not equal to the group's most common: %d of %d" %
  (len(g), sum(len(c) == 1 for c in g), sum(len(c) > 1 for c in g), sum(sum(c.values()) - c.most_common(1)[0][1] for c in g), sum(sum(c.values()) for c in g)))
# ---- whole corpus estimate: reweight the measured per-map saving by game type
corpus = C.Counter(map(gametype, set(map(norm, recs)) and recs)); 
P("\n## whole-corpus estimate (measured saving per map of each game type x number of source records of that type)")
for lab, t in (("5%", .05), ("10%", .10), ("25%", .25)):
    m = max(2, -int(-t * N // 1))
    pack = {k: cc.most_common(1)[0][0] for k, cc in vers.items() if cc.most_common(1)[0][1] >= m}
    psize = sum(vsize[(k, v)] for k, v in pack.items())
    per, tot = C.defaultdict(list), C.defaultdict(list)
    for n, a in maps.items():
        per[gametype(n)].append(sum(size(x) for k, x in a.items() if pack.get(k) == ver(x))); tot[gametype(n)].append(sum(map(size, a.values())))
    allper = [x for l in per.values() for x in l]; alltot = [x for l in tot.values() for x in l]
    rem = sum(c * st.mean(per.get(g, allper)) for g, c in corpus.items()); size_all = sum(c * st.mean(tot.get(g, alltot)) for g, c in corpus.items())
    P("pack %s (%.0f MB): map paks %.1f GB, removed %.1f GB, net %.1f GB (%.1f%%)" % (lab, psize / MB, size_all / GB, rem / GB, (rem - psize) / GB, 100 * (rem - psize) / size_all))
    P("  per type, mean removed MB per map: " + ", ".join("%s %.1f (%d built)" % (g, st.mean(l) / MB, len(l)) for g, l in sorted(per.items())))
cov = {norm(n) for n in recs} | {norm(n) for n in orig} | {norm(n) for (n, p) in m59}
P("\ncoverage: 5.9 built %d maps (any platform), original paks %d, source records %d, union by name %d" % (len({norm(n) for n, p in m59}), ON, R, len(cov)))
# ---- tables
def row(*a): return "\t".join(str(x) for x in a) + "\n"
with open(os.path.join(OUT, "asset-duplication-top.tsv"), "w") as f:
    f.write(row("asset", "built59_maps", "built59_contents", "built59_bytes_one_copy", "built59_duplicate_bytes", "original415_paks", "original415_contents",
                "source_ref_maps", "source_contents", "content_status", "in_base_pak"))
    rank = sorted(s59, key=lambda k: -sum(vsize[(k, v)] * (c - 1) for v, c in s59[k].items()))[:500]
    for k in rank:
        cc = s59[k]
        f.write(row(short(k), sum(cc.values()), len(cc), vsize[(k, cc.most_common(1)[0][0])],
                    sum(vsize[(k, v)] * (c - 1) for v, c in cc.items()), sum(overs.get(k, {}).values()), len(overs.get(k, ())),
                    len(refs.get(k, ())), len(hashes.get(k, ())), status(k), "yes" if k in base else "no"))
with open(os.path.join(OUT, "asset-name-reuse.tsv"), "w") as f:
    f.write(row("asset", "class", "maps_referencing", "share", "maps_with_source_bytes", "distinct_source_contents", "content_status", "bytes59_one_copy", "size_source"))
    for k in sorted(refs, key=lambda k: (-len(refs[k]), k))[:1000]:
        e = est(k)
        f.write(row(short(k), cls.get(k, "-"), len(refs[k]), "%.3f" % (len(refs[k]) / R), sum(hashes[k].values()), len(hashes[k]), status(k),
                    "-" if e[0] is None else int(e[0]), e[1]))
