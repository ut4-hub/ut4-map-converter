#!/usr/bin/env python3
"""cook_missing_report.py -- REPORT MODE (no gate): packages a cook log says "does not exist".

The cook prints "Package <A> has a dependency on package <B> which does not exist" and goes on; nobody read those lines, so a map was cooked without a material or texture of the stock game
(Ceres 2026-12-26: /Game/StarterContent/Materials/M_Rock_Sandstone, missing in the Mac tree; 10 maps needed at least one RestrictedAssets file).  This lists them per map and platform:
  kind      material / texture / mesh / sound / particle / blueprint / other (from the name)
  stock     the package exists in the stock content copy (--stock): the pak could have had it -> a gate would end the build as TROUBLE naming the file
  handoff   the package exists in the map's own hand-off folder (--handoff/<Map>/Content): likewise
  used by   the packages that asked for it (first three)
Without stock and without hand-off the file is missing at the author's too (or in no copy we have): one line in the record.
usage: cook_missing_report.py [--stock DIR] [--handoff DIR] [--public FILE] [--out TSV] LOG...     (the platform is read from the log name: *_cook_Linux.log, *_cook_mac.log, *_cook_win*.log)"""
import argparse, collections, os, re

RX = re.compile(r"Package (\S+) has a dependency on package (\S+) which does not exist")
KINDS = (("material", re.compile(r"(^|/)(M|MI|MM|MF)_|Material", re.I)), ("texture", re.compile(r"(^|/)(T|TX|Tex)_|Texture|_[DNMRS]$|Cubemap|HDR", re.I)),
         ("mesh", re.compile(r"(^|/)(SM|SK|SKM)_|Mesh", re.I)), ("sound", re.compile(r"(^|/)(S|A|SC|SW)_|Sound|Audio|Cue|Wave", re.I)),
         ("particle", re.compile(r"(^|/)(P|PS)_|Particle|Emitter", re.I)), ("blueprint", re.compile(r"(^|/)(BP|ABP)_|Blueprint", re.I)))


PREFIX = (("material", re.compile(r"^(M|MI|MM|MF)_")), ("texture", re.compile(r"^(T|TX)_")), ("mesh", re.compile(r"^(SM|SK|SKM)_")), ("sound", re.compile(r"^(S|A|SC|SW)_")),
          ("particle", re.compile(r"^(P|PS)_")), ("blueprint", re.compile(r"^(BP|ABP)_")))


def kind(pkg):
    leaf = pkg.rsplit("/", 1)[-1]
    for k, rx in PREFIX:
        if rx.search(leaf): return k            # the asset prefix of the name first (SM_Pipe01_N is a mesh, not a texture)
    for k, rx in KINDS:
        if rx.search(leaf): return k
    for k, rx in KINDS:
        if rx.search(pkg): return k
    return "other"


def platform(name):
    n = os.path.basename(name)
    for key, p in (("_cook_Linux", "Linux"), ("_cook_mac", "Mac"), ("_cook_win", "Windows"), ("cook.log", "Windows")):
        if key in n: return p
    return "?"


def map_of(path):
    n = os.path.basename(path)
    m = re.match(r"(.+?)_cook_(Linux|mac|win\w*)\.log$", n)
    return m.group(1) if m else (os.path.basename(os.path.dirname(path)) or n)


def has_pkg(root, pkg):
    """a package /Game/a/b exists below root (root/a/b.* in any extension)"""
    if not root or not pkg.startswith("/Game/"): return False
    d, b = os.path.split(os.path.join(root, pkg[len("/Game/"):]))
    try: return any(os.path.splitext(f)[0] == b for f in os.listdir(d))
    except OSError: return False


def scan(path):
    """-> {missing package: [users]} of one log"""
    out = collections.OrderedDict()
    try:
        for line in open(path, errors="replace"):
            m = RX.search(line)
            if m: out.setdefault(m.group(2), []).append(m.group(1))
    except OSError:
        pass
    return out


def rows(logs, stock="", handoff="", public=()):
    res = []
    for lg in logs:
        mp, pf = map_of(lg), platform(lg)
        for pkg, users in scan(lg).items():
            if not pkg.startswith("/Game/"): continue         # engine packages: not ours to ship
            st = has_pkg(stock, pkg); ho = has_pkg(os.path.join(handoff, mp, "Content") if handoff else "", pkg)
            res.append(dict(map=mp, public=mp in public, platform=pf, pkg=pkg, kind=kind(pkg), stock=st, handoff=ho, users=sorted(set(users))[:3], n=len(set(users))))
    res.sort(key=lambda r: (not r["public"], r["map"], r["platform"], not (r["stock"] or r["handoff"]), r["pkg"]))
    return res


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("logs", nargs="+"); ap.add_argument("--stock", default=""); ap.add_argument("--handoff", default="")
    ap.add_argument("--public", default=""); ap.add_argument("--out", default="")
    a = ap.parse_args()
    pub = set(l.strip() for l in open(a.public)) if a.public and os.path.exists(a.public) else set()
    rs = rows(a.logs, a.stock, a.handoff, pub)
    lines = ["map\tpublic\tplatform\tmissing package\tkind\tin stock\tin hand-off\tasked by (n)"]
    for r in rs: lines.append("\t".join((r["map"], "yes" if r["public"] else "no", r["platform"], r["pkg"], r["kind"], "yes" if r["stock"] else "no", "yes" if r["handoff"] else "no", "%s (%d)" % (", ".join(r["users"]), r["n"]))))
    fix = [r for r in rs if r["stock"] or r["handoff"]]
    lines.append("# %d lines, %d maps; %d could be shipped (in stock or hand-off: a gate would say TROUBLE), %d are in no copy we have (a record line)" % (len(rs), len({r["map"] for r in rs}), len(fix), len(rs) - len(fix)))
    txt = "\n".join(lines) + "\n"
    if a.out: open(a.out, "w").write(txt)
    else: print(txt, end="")


if __name__ == "__main__":
    main()
