#!/usr/bin/env python3
"""basepack.py <command> --plat linux|win|mac [...]  - shared map base packs, one per platform (docs/BASEPACK.md).

Runs on a Linux host that has a UE 5.9 UnrealPak.  State under --root (or $BP_ROOT):
  state/<plat>/inv/<pak>.json.gz   one inventory per published map pak: asset path, content sha1, sizes
  state/<plat>/pack.json           the frozen pack: parts and every file in them (append only)
  blobs/<plat>/<sha1>              content of shared assets that are not in a part yet
  packs/<plat>/<part>.pak
Commands:
  update   read new and changed paks of a release (--assets: `gh release view TAG --json assets`), each read once
  cut      pack the pending shared assets into a new part, when due (--force: now)
  measure  pack size, net saving and break-even for several thresholds
  manifest write manifest-<plat>.json.gz (--out)
  unpublished / mark-published <part>   parts not uploaded yet
  reset    drop all parts and start the next generation (only before any client uses them)
  repack   <map pak> --out <pak>   map pak without the files the pack holds, checked byte for byte
"""
import argparse, collections as C, gzip, hashlib, json, os, re, shutil, struct, subprocess, sys, tempfile, time

HERE = os.path.dirname(os.path.abspath(__file__))
for d in (HERE, os.path.join(HERE, "..", "..", "cook")):
    sys.path.insert(0, d)
from pak_read import Pak, PakError

CFG = json.load(open(os.path.join(HERE, "config.json")))
EXT = re.compile(r"\.(uasset|uexp|ubulk|uptnl|umap)$", re.I)
MAPPAK = re.compile(r"^(.+?)(-Recovered)?-(Linux|Mac|Windows)NoEditor\.pak$")


def sha(path, algo="sha256"):
    h = hashlib.new(algo)
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def jload(p, default=None):
    if not os.path.exists(p):
        return default
    with (gzip.open if p.endswith(".gz") else open)(p, "rt") as f:
        return json.load(f)


def jdump(obj, p):
    os.makedirs(os.path.dirname(p) or ".", exist_ok=True)
    t = p + ".tmp"
    with (gzip.open if p.endswith(".gz") else open)(t, "wt") as f:
        json.dump(obj, f, separators=(",", ":"), sort_keys=True)
    os.replace(t, p)


def stored_sha1(pk, name):
    """the sha1 in the header in front of the entry's data (covers the stored, compressed bytes)"""
    pk.f.seek(pk.ent[name]["offset"] + 28)
    return pk.f.read(20).hex()


class State:
    def __init__(self, root, plat, base_lists=()):
        self.root, self.plat = root, plat
        self.dir = os.path.join(root, "state", plat)
        self.inv_dir = os.path.join(self.dir, "inv")
        self.blobs = os.path.join(root, "blobs", plat)
        self.packs = os.path.join(root, "packs", plat)
        for d in (self.inv_dir, self.blobs, self.packs):
            os.makedirs(d, exist_ok=True)
        self.pack_file = os.path.join(self.dir, "pack.json")
        self.pack = jload(self.pack_file) or {"generation": 1, "parts": [], "files": {}}
        self.frozen = {EXT.sub("", p).lower() for p in self.pack["files"]}
        # paths the client's own base pak ships never go into a map base pack
        base_file = os.path.join(self.dir, "client-base.txt")
        if base_lists:
            lines = set()
            for f in base_lists:
                lines |= {l.strip().lower() for l in open(f, encoding="utf-8", errors="replace") if l.strip()}
            if len(lines) < 1000:
                sys.exit("client base list too short: %d lines" % len(lines))
            with open(base_file, "w") as f:
                f.write("\n".join(sorted(lines)) + "\n")
        self.base = set()
        if os.path.exists(base_file):
            self.base = {EXT.sub("", l.strip()) for l in open(base_file)}
        self.inv = {}
        for f in sorted(os.listdir(self.inv_dir)):
            if f.endswith(".json.gz"):
                r = jload(os.path.join(self.inv_dir, f))
                self.inv[r["pak"]] = r
        self.index()

    # ---- packages: the .uasset/.uexp/.ubulk of one asset stay together
    @staticmethod
    def packages(rec):
        """-> {stem.lower(): [(path, sha1, size, stored)]}"""
        out = C.defaultdict(list)
        for f in rec["files"]:
            if EXT.search(f[0]):
                out[EXT.sub("", f[0]).lower()].append(tuple(f[:4]))
        return out

    def eligible(self, stem, files):
        return stem not in self.base and not any(f[0].lower().endswith(".umap") for f in files)

    @staticmethod
    def variant(files):
        return tuple(sorted((EXT.search(f[0]).group(1).lower(), f[1]) for f in files))

    def index(self):
        self.users = C.defaultdict(set)     # (stem, variant) -> maps
        self.sample = {}                    # (stem, variant) -> files
        for rec in self.inv.values():
            self.add(rec)

    def add(self, rec):
        for stem, files in self.packages(rec).items():
            if self.eligible(stem, files):
                k = (stem, self.variant(files))
                self.users[k].add(rec["map"])
                self.sample.setdefault(k, files)

    def best(self, min_maps, skip=frozenset()):
        """one variant per path: the one most maps have, if at least min_maps"""
        best = {}
        for (stem, var), maps in self.users.items():
            if len(maps) >= min_maps and stem not in skip:
                cur = best.get(stem)
                if cur is None or (len(maps), var) > (len(self.users[(stem, cur)]), cur):
                    best[stem] = var
        return best

    def save_pack(self):
        jdump(self.pack, self.pack_file)


# ---------------------------------------------------------------- update
def fetch(asset, cache, tmp):
    """-> (path of the pak, is a temporary download)"""
    want = (asset.get("digest") or "").replace("sha256:", "")
    if cache:
        p = os.path.join(cache, asset["name"])
        if want and os.path.isfile(p) and os.path.getsize(p) == asset["size"] and sha(p) == want:
            return p, False
    t = os.path.join(tmp, "download.tmp")      # not named *.pak: host clean-up tools leave it alone
    subprocess.run(["curl", "-fsSL", "--retry", "4", "--retry-all-errors", "--connect-timeout", "20",
                    "--speed-limit", "500000", "--speed-time", "20", "--limit-rate", CFG["download_limit"], "-o", t, asset["url"]], check=True)
    if os.path.getsize(t) != asset["size"] or (want and sha(t) != want):
        raise PakError("download differs from the release asset")
    return t, True


def update(st, a):
    assets = [x for x in json.load(open(a.assets))["assets"] if MAPPAK.match(x["name"])]
    if not assets:
        sys.exit("empty asset list, nothing changed")
    live = {x["name"] for x in assets}
    for name in [n for n in st.inv if n not in live]:
        os.remove(os.path.join(st.inv_dir, name + ".json.gz"))
        del st.inv[name]
        print("gone from the release: %s" % name)
    st.index()
    known = {f[4]: (f[1], f[2]) for r in st.inv.values() for f in r["files"]}
    todo = [x for x in assets if x["name"] not in st.inv or st.inv[x["name"]]["digest"] != x.get("digest")]
    todo.sort(key=lambda x: x["name"])
    if a.limit:
        todo = todo[:a.limit]
    t0, done, dl = time.time(), 0, 0
    tmp = os.path.join(st.root, "tmp", st.plat)
    os.makedirs(tmp, exist_ok=True)
    for asset in todo:
        if a.max_minutes and time.time() - t0 > a.max_minutes * 60:
            break
        if shutil.disk_usage(st.root).free < CFG["min_free_gb"] * 1e9:
            print("STOP: less than %d GB free" % CFG["min_free_gb"])
            break
        try:
            path, temp = fetch(asset, a.cache, tmp)
            dl += temp
            pk = Pak(path)
            files, data = [], {}
            for name in pk.names():
                if not EXT.search(name):
                    continue
                s = stored_sha1(pk, name)
                if s not in known:
                    d = pk.read(name)
                    known[s] = (hashlib.sha1(d).hexdigest(), len(d))
                e = pk.ent[name]
                files.append([name, known[s][0], known[s][1], e["csize"], s])
            rec = {"pak": asset["name"], "map": MAPPAK.match(asset["name"]).group(1),
                   "digest": asset.get("digest"), "size": asset["size"], "files": files}
            old = st.inv.get(rec["pak"])
            st.inv[rec["pak"]] = rec
            if old:
                st.index()
            else:
                st.add(rec)
            # keep the content of what is now shared and not yet packed (min 2, whatever the threshold is set to)
            for stem, fl in st.packages(rec).items():
                if stem in st.frozen or not st.eligible(stem, fl) or len(st.users[(stem, st.variant(fl))]) < 2:
                    continue
                for f in fl:
                    blob = os.path.join(st.blobs, f[1])
                    if not os.path.exists(blob):
                        with open(blob + ".tmp", "wb") as out:
                            out.write(pk.read(f[0]))
                        os.replace(blob + ".tmp", blob)
            pk.f.close()
            jdump(rec, os.path.join(st.inv_dir, rec["pak"] + ".json.gz"))
            done += 1
        except (PakError, OSError, subprocess.CalledProcessError, struct.error) as e:
            st.inv.pop(asset["name"], None)
            st.index()
            print("FAIL %s: %s" % (asset["name"], e))
        finally:
            if os.path.exists(os.path.join(tmp, "download.tmp")):
                os.remove(os.path.join(tmp, "download.tmp"))
    print("update %s: read %d of %d new or changed (%d downloaded), %d paks in the inventory" % (st.plat, done, len(todo), dl, len(st.inv)))


# ---------------------------------------------------------------- cut
def unrealpak(a, pak, rows, work):
    """rows: [(source file, mount relative path)]"""
    rsp = os.path.join(work, "pak.rsp")
    with open(rsp, "w") as f:
        for src, rel in rows:
            f.write('"%s" "../../../%s"\n' % (src, rel))
    r = subprocess.run([a.unrealpak, pak, "-create=" + rsp, "-compress", "-mountpoint=../../../"],
                       cwd=os.path.dirname(a.unrealpak), capture_output=True, text=True)
    if r.returncode or not os.path.isfile(pak):
        sys.exit("UnrealPak failed (%d): %s" % (r.returncode, r.stdout[-2000:]))


def cut(st, a):
    min_maps = CFG["min_maps"]
    best = st.best(min_maps, st.frozen)
    ready = []
    for stem, var in sorted(best.items()):
        files = st.sample[(stem, var)]
        if all(os.path.isfile(os.path.join(st.blobs, f[1])) for f in files):
            ready.append((stem, files))
        else:
            print("waiting (content not kept): %s" % stem)
    pending = sum(f[3] for _, fl in ready for f in fl)
    age = (time.time() - st.pack["parts"][-1]["time"]) / 3600 if st.pack["parts"] else 1e9
    if not ready or not (a.force or pending >= CFG["cut_min_mb"] * 1e6 or age >= CFG["cut_max_age_h"]):
        print("cut %s: %d assets pending (%.1f MB), not due" % (st.plat, len(ready), pending / 1e6))
        return
    groups, cur, size = [], [], 0
    for stem, files in ready:
        s = sum(f[3] for f in files)
        if cur and size + s > CFG["part_max_mb"] * 1e6:
            groups.append(cur)
            cur, size = [], 0
        cur.append((stem, files))
        size += s
    groups.append(cur)
    for g in groups:
        n = len(st.pack["parts"]) + 1
        # "0000-" sorts below every map name: a map pak mounted at the same order wins over the pack
        name = "0000-ut4-basepack-%s-g%d-p%04d.pak" % (st.plat, st.pack["generation"], n)
        out = os.path.join(st.packs, name)
        work = tempfile.mkdtemp(dir=os.path.join(st.root, "tmp"))
        try:
            rows, want = [], {}
            for stem, files in g:
                for f in files:
                    src = os.path.join(work, "c", f[0])
                    os.makedirs(os.path.dirname(src), exist_ok=True)
                    os.link(os.path.join(st.blobs, f[1]), src)
                    rows.append((src, f[0]))
                    want[f[0]] = (f[1], f[2])
            ver = os.path.join(work, name[:-4] + "-version.txt")
            with open(ver, "w", newline="") as fh:
                fh.write(CFG["netversion"] + "\r\n")
            rows.append((ver, "UnrealTournament/" + name[:-4] + "-version.txt"))
            if os.path.exists(out):
                os.remove(out)
            unrealpak(a, out, rows, work)
            pk = Pak(out)
            got = {x.lower(): x for x in pk.names()}
            for path, (h, _) in want.items():
                if path.lower() not in got or hashlib.sha1(pk.read(got[path.lower()])).hexdigest() != h:
                    sys.exit("part check failed: %s differs in %s" % (path, name))
            for path, (h, size) in want.items():
                st.pack["files"][path] = {"sha1": h, "size": size, "part": n}
            st.pack["parts"].append({"n": n, "name": name, "size": os.path.getsize(out), "sha256": sha(out),
                                     "time": int(time.time()), "assets": len(g), "files": len(want),
                                     "min_maps": min_maps, "published": False})
            st.save_pack()
            st.frozen |= {stem for stem, _ in g}
            print("cut %s: %s  %d assets  %.1f MB" % (st.plat, name, len(g), os.path.getsize(out) / 1e6))
        finally:
            shutil.rmtree(work)
    # blobs nothing pending needs any more (the content is in a part)
    keep = {f[1] for (stem, var), m in st.users.items() if len(m) >= 2 and stem not in st.frozen for f in st.sample[(stem, var)]}
    for b in os.listdir(st.blobs):
        if b not in keep:
            os.remove(os.path.join(st.blobs, b))


def reset(st, a):
    for part in st.pack["parts"]:
        pk = Pak(os.path.join(st.packs, part["name"]))
        names = {x.lower(): x for x in pk.names()}
        for path, f in st.pack["files"].items():
            if f["part"] == part["n"]:
                with open(os.path.join(st.blobs, f["sha1"]), "wb") as out:
                    out.write(pk.read(names[path.lower()]))
    for part in st.pack["parts"]:
        os.remove(os.path.join(st.packs, part["name"]))
    st.pack = {"generation": st.pack["generation"] + 1, "parts": [], "files": {}}
    st.save_pack()
    print("reset %s: now generation %d" % (st.plat, st.pack["generation"]))


# ---------------------------------------------------------------- numbers
def measure(st, thresholds):
    total = sum(f[3] for r in st.inv.values() for f in r["files"])
    rows = []
    for t in thresholds:
        best = st.best(t)
        pack = sum(f[3] for s, v in best.items() for f in st.sample[(s, v)])
        removed = sum(f[3] for r in st.inv.values() for s, fl in st.packages(r).items()
                      if best.get(s) == st.variant(fl) for f in fl)
        n = len(st.inv)
        rows.append({"min_maps": t, "paks": n, "map_paks_bytes": total, "assets": len(best), "pack_bytes": pack,
                     "removed_bytes": removed, "net_bytes": removed - pack,
                     "net_percent": round(100 * (removed - pack) / total, 1) if total else 0,
                     "break_even_maps": round(pack / (removed / n)) if removed else None})
    return rows


def manifest(st, a):
    maps_of = C.defaultdict(set)
    frozen = {}
    for path, f in st.pack["files"].items():
        frozen.setdefault(EXT.sub("", path).lower(), {})[EXT.search(path).group(1).lower()] = f["sha1"]
    removed = total = 0
    for rec in st.inv.values():
        for stem, fl in st.packages(rec).items():
            if stem in frozen and st.variant(fl) == tuple(sorted(frozen[stem].items())):
                maps_of[stem].add(rec["map"])
                removed += sum(f[3] for f in fl)
        total += sum(f[3] for f in rec["files"])
    pack = sum(p["size"] for p in st.pack["parts"])
    jdump({"format": 1, "platform": st.plat, "generation": st.pack["generation"], "min_maps": CFG["min_maps"],
           "parts": [{k: v for k, v in p.items() if k != "published"} for p in st.pack["parts"]],
           "files": [dict(path=p, maps=sorted(maps_of[EXT.sub("", p).lower()]), **f) for p, f in sorted(st.pack["files"].items())],
           "totals": {"map_paks": len(st.inv), "map_paks_bytes": total, "removable_bytes": removed, "pack_bytes": pack,
                      "net_bytes": removed - pack}}, a.out)
    print("manifest %s: %d parts, %d files, pack %.1f MB, removable %.1f MB of %.1f MB" %
          (st.plat, len(st.pack["parts"]), len(st.pack["files"]), pack / 1e6, removed / 1e6, total / 1e6))


# ---------------------------------------------------------------- repack
def repack(st, a):
    pk = Pak(a.pak)
    held = {p.lower(): f for p, f in st.pack["files"].items()}
    groups = C.defaultdict(list)
    for name in pk.names():
        groups[EXT.sub("", name).lower() if EXT.search(name) else name.lower()].append(name)
    want = {n: hashlib.sha1(pk.read(n)).hexdigest() for n in pk.names()}
    drop = set()
    for stem, names in groups.items():      # a whole asset or nothing
        if all(n.lower() in held and held[n.lower()]["sha1"] == want[n] for n in names) and stem not in st.base:
            drop |= set(names)
    work = tempfile.mkdtemp(dir=os.path.join(st.root, "tmp"))
    try:
        rows = []
        for n in pk.names():
            if n in drop:
                continue
            src = os.path.join(work, "c", n)
            os.makedirs(os.path.dirname(src), exist_ok=True)
            with open(src, "wb") as f:
                f.write(pk.read(n))
            rows.append((src, n))
        out = os.path.abspath(a.out)
        if os.path.exists(out):
            sys.exit("%s exists" % out)
        unrealpak(a, out, rows, work)
    finally:
        shutil.rmtree(work)
    # the check reads the new pak and the real pack parts, not the manifest
    have = {}
    for part in st.pack["parts"]:
        p = os.path.join(st.packs, part["name"])
        q = Pak(p)
        for n in q.names():
            have[n.lower()] = (q, n)
    new = Pak(out)
    for n in new.names():
        have[n.lower()] = (new, n)          # the map pak mounts over the pack
    bad = [n for n in want if n.lower() not in have or hashlib.sha1(have[n.lower()][0].read(have[n.lower()][1])).hexdigest() != want[n]]
    if bad:
        os.remove(out)
        sys.exit("repack check FAILED: %d files differ or are missing, e.g. %s" % (len(bad), bad[:3]))
    print("repack OK %s: %d files, %d from the pack; %d -> %d bytes; all %d byte-identical" %
          (os.path.basename(a.pak), len(want), len(drop), os.path.getsize(a.pak), os.path.getsize(out), len(want)))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=["update", "cut", "measure", "manifest", "unpublished", "mark-published", "reset", "repack"])
    ap.add_argument("pak", nargs="?")
    ap.add_argument("--plat", required=True, choices=["linux", "win", "mac"])
    ap.add_argument("--root", default=os.environ.get("BP_ROOT"))
    ap.add_argument("--unrealpak", default=os.environ.get("BP_UNREALPAK"))
    ap.add_argument("--assets")
    ap.add_argument("--base", action="append", default=[])
    ap.add_argument("--cache", help="directory with copies of the release paks (used when size and sha256 match)")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--max-minutes", type=int, default=0)
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--out")
    ap.add_argument("--thresholds", default="2,3,5")
    a = ap.parse_args()
    if not a.root:
        ap.error("--root or BP_ROOT")
    os.makedirs(os.path.join(a.root, "tmp"), exist_ok=True)
    st = State(a.root, a.plat, a.base)
    if a.cmd == "update":
        update(st, a)
    elif a.cmd == "cut":
        cut(st, a)
    elif a.cmd == "measure":
        print(json.dumps({"plat": a.plat, "rows": measure(st, [int(x) for x in a.thresholds.split(",")])}))
    elif a.cmd == "manifest":
        manifest(st, a)
    elif a.cmd == "unpublished":
        for p in st.pack["parts"]:
            if not p["published"]:
                print(p["name"])
    elif a.cmd == "mark-published":
        for p in st.pack["parts"]:
            if p["name"] == a.pak:
                p["published"] = True
        st.save_pack()
    elif a.cmd == "reset":
        reset(st, a)
    elif a.cmd == "repack":
        repack(st, a)


if __name__ == "__main__":
    main()
