#!/usr/bin/env python3
"""Shared by the UTCC stage tools: publish names (<Map>__utcc<id>) and the gametype -> repo table (utcc_repos.json).

  utcc_lib.py repo <Map> <Gametype> [--config utcc_repos.json]     print: key, repo, remote, branch, clone path, <Gametype>/<Map>
  utcc_lib.py table <index.tsv> [--config ...]                     maps / mapsrc bytes per repo (index.tsv of utcc_records.py)
"""
import os, re, sys, json, hashlib
HERE = os.path.dirname(os.path.abspath(__file__))
CONFIG = os.path.join(HERE, "utcc_repos.json")
SUFFIX = re.compile(r"^(?P<base>.+)__utcc(?P<id>\d+)$")
CLEAN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")

def split_name(name):
    """'DM-Mythic__utcc1579' -> ('DM-Mythic', '1579'); a plain name -> (name, None)"""
    m = SUFFIX.match(name)
    return (m.group("base"), m.group("id")) if m else (name, None)

def clean_base(pak_map_name):
    """the map name inside an unclean pak file name: 'CTF-Utulek-WindowsNoEditor (1)' -> 'CTF-Utulek'"""
    n = re.sub(r"\s*\(\d+\)$", "", pak_map_name.strip())
    n = re.sub(r"-WindowsNoEditor$", "", n)
    return re.sub(r"[^A-Za-z0-9._-]+", "_", n).strip("_.-") or "map"

def pub_name(pak_map_name, utcc_id):
    """the published name of a map that cannot keep its pak name (shared with another UTCC entry, or unclean)"""
    return "%s__utcc%s" % (clean_base(pak_map_name), utcc_id)

def oci_tag(name, version=1):
    return re.sub(r"[^a-z0-9._-]+", "-", name.lower()) + "-v%d" % version

def sha256_file(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""): h.update(b)
    return h.hexdigest()

def text_state(mapsrc):
    """([newest mtime_ns, bytes, files], [(rel, size)]) of the mapsrc text, provenance.json left out (its export time
    changes with every re-export)"""
    fl = []
    for rt, _d, fs in os.walk(mapsrc):
        for f in fs:
            p = os.path.join(rt, f); rel = os.path.relpath(p, mapsrc)
            if rel != "provenance.json": fl.append((rel, os.path.getsize(p), os.stat(p).st_mtime_ns))
    fl.sort()
    return [max([t for _r, _n, t in fl] or [0]), sum(n for _r, n, _t in fl), len(fl)], [(r, n) for r, n, _t in fl]

def text_sha(mapsrc, files=None):
    """one sha256 over the mapsrc text (every file but provenance.json): the record's mapsrc_text_sha256"""
    if files is None: files = text_state(mapsrc)[1]
    h = hashlib.sha256()
    for rel, _n in files: h.update(("%s %s\n" % (sha256_file(os.path.join(mapsrc, rel)), rel)).encode())
    return h.hexdigest()

def load_config(path=None):
    return json.load(open(path or os.environ.get("UTCC_REPOS_CONFIG") or CONFIG))

def _in_letters(name, spec):
    base = split_name(name)[0]
    rest = base.split("-", 1)[1] if "-" in base else base
    c = (rest[:1] or "0").upper()
    lo, hi = (spec.split("-") + [spec])[:2] if "-" in spec else (spec, spec)
    return lo.upper() <= c <= hi.upper()

def repo_for(name, gametype, cfg=None, env=None):
    """-> dict(key, repo, remote, branch, clone, path) for a map; the LAST rule without conditions is the default"""
    cfg = cfg or load_config(); env = os.environ if env is None else env
    base = split_name(name)[0]
    pre = base.split("-", 1)[0].upper() if "-" in base else ""
    for r in cfg["rules"]:
        if "prefix" in r and pre not in [p.upper() for p in r["prefix"]]: continue
        if "gametype" in r and gametype not in r["gametype"]: continue
        if "letters" in r and not _in_letters(name, r["letters"]): continue
        d = dict(cfg["repos"][r["repo"]]); d["key"] = r["repo"]
        d["clone"] = clone_path(d, env)
        d["path"] = "%s/%s" % (gametype or "Misc", name)
        return d
    raise SystemExit("utcc_repos.json has no default rule")

def clone_path(entry, env=None):
    env = os.environ if env is None else env
    return env.get(entry.get("clone_env") or "", "") or os.path.join(env.get("UTCC_REPOS_DIR") or os.path.expanduser("~/workspace"),
                                                                    entry["repo"].split("/")[-1])

if __name__ == "__main__":
    args = [x for x in sys.argv[1:]]
    cfgp = None
    if "--config" in args:
        i = args.index("--config"); cfgp = args[i + 1]; del args[i:i + 2]
    cfg = load_config(cfgp)
    if args[:1] == ["repo"]:
        d = repo_for(args[1], args[2], cfg)
        print("\t".join([d["key"], d["repo"], d["remote"], d["branch"], d["clone"], d["path"]]))
    elif args[:1] == ["table"]:
        L = [l.rstrip("\n").split("\t") for l in open(args[1])]
        H = L[0]; tot = {}
        for r in L[1:]:
            r = dict(zip(H, r)); d = repo_for(r["map"], r["gametype"], cfg)
            t = tot.setdefault(d["repo"], [0, 0, 0]); t[0] += 1; t[1] += int(r.get("mapsrc_bytes") or 0); t[2] += int(r.get("large_text_bytes") or 0)
        for k, (n, b, g) in sorted(tot.items()):
            print("%-28s records=%-5d mapsrc text (plain)=%.2f GB  of which in files over the gz limit=%.2f GB" % (k, n, b / 1e9, g / 1e9))
    else:
        sys.exit(__doc__)
