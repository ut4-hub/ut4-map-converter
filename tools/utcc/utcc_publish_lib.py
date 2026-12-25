#!/usr/bin/env python3
"""Helper of publish_utcc.sh (never run by hand; nothing here talks to a network or runs git).

  parse   <record.json> [--config C]                 shell assignments for one record (+ REFUSE=<reason> when it must not go out)
  prepare <staged mapsrc dir> <record.json> <prep.json> [--digest sha256:..] [--config C]
          check the staged text against the record (mapsrc_text_sha256), put the bundle digest into bundle.json,
          store files over gz_over_mb as <file>.gz (deterministic), refuse a file still over max_file_mb
  compare <staged mapsrc dir> <repo mapsrc dir>      new | changed | unchanged  (a .gz is compared by its content)
  install <staged mapsrc dir> <repo mapsrc dir>      replace the repo dir by the staged one
  index   <record.json> <prep.json> <out index.json> [--digest D] [--config C]   the per-map entry for ut4-map-sources
"""
import os, sys, json, gzip, hashlib, shutil, shlex, re
HERE = os.path.dirname(os.path.abspath(__file__)); REPO = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, REPO); sys.path.insert(0, HERE)
import utcc_lib, mapsrc, gametypes

def opt(args, name, default=None):
    if name in args:
        i = args.index(name); v = args[i + 1]; del args[i:i + 2]; return v
    return default

def refuse_reason(r, cfg):
    """why a record must not be published by publish_utcc.sh (None = fine)"""
    m = r.get("map") or ""
    b = r.get("bundle") or {}
    if r.get("record_type") != "mapsrc-only": return "record_type is %r, not mapsrc-only (publish_ready.sh's job)" % r.get("record_type")
    if r.get("paks"): return "a mapsrc-only record must not carry paks"
    if not utcc_lib.CLEAN.match(m): return "map name %r is not a clean name" % m
    if not r.get("mapsrc") or not b.get("path") or not b.get("sha256"): return "no mapsrc dir or bundle in the record"
    want = "%s:%s" % (cfg["bundle_package"], utcc_lib.oci_tag(m))
    if not re.match(r"^" + re.escape(cfg["bundle_package"]) + r":[a-z0-9][a-z0-9._-]{0,120}-v[0-9]+$", b.get("ref") or "") or \
       re.sub(r"-v[0-9]+$", "", b["ref"]) != re.sub(r"-v[0-9]+$", "", want):
        return "bundle ref %r is not the tag of this map (%s)" % (b.get("ref"), want)
    if r.get("roundtrip_lossless") is not True: return "roundtrip_lossless is not true"
    if not r.get("mapsrc_text_sha256"): return "record has no mapsrc_text_sha256 (written by an older utcc_records.py: run utcc_status.sh records)"
    if r.get("gametype") not in gametypes.KNOWN:
        return "gametype %r is not in the fixed table (gametypes.py): run utcc_regametype.py --apply, then utcc_status.sh records" % r.get("gametype")
    return None

def cmd_parse(args):
    cfg = utcc_lib.load_config(opt(args, "--config")); r = json.load(open(args[0])); q = shlex.quote
    b = r.get("bundle") or {}
    out = {"MAP": r.get("map") or "", "STATUS": r.get("status") or "", "RTYPE": r.get("record_type") or "", "HOSTN": r.get("host") or "",
           "MSRC": r.get("mapsrc") or "", "BPATH": b.get("path") or "", "BSHA": b.get("sha256") or "", "BREF": b.get("ref") or "",
           "BSIZE": str(b.get("size") or ""), "GT": r.get("gametype") or "", "TSHA": r.get("mapsrc_text_sha256") or "",
           "DUMPV": str(r.get("dump_version") or ""), "REFUSE": "", "RKEY": "", "RREPO": "", "RREMOTE": "", "RBRANCH": "", "RCLONE": "", "RPATH": ""}
    if out["RTYPE"] == "mapsrc-only" and out["STATUS"] == "ready":
        out["REFUSE"] = refuse_reason(r, cfg) or ""
        if not out["REFUSE"]:
            d = utcc_lib.repo_for(r["map"], r["gametype"], cfg)
            out.update(RKEY=d["key"], RREPO=d["repo"], RREMOTE=d["remote"], RBRANCH=d["branch"], RCLONE=d["clone"], RPATH=d["path"])
    print(" ".join("%s=%s" % (k, q(v)) for k, v in out.items()))

def cmd_prepare(args):
    cfg = utcc_lib.load_config(opt(args, "--config")); digest = opt(args, "--digest")
    S, r, outp = args[0], json.load(open(args[1])), args[2]
    got = utcc_lib.text_sha(S)
    if got != r.get("mapsrc_text_sha256"):
        sys.exit("text differs from the record (staged %s, record %s): the export changed after the record was written" % (got[:12], (r.get("mapsrc_text_sha256") or "")[:12]))
    bj = os.path.join(S, "bundle.json"); b = json.load(open(bj))
    if b.get("sha256") != (r.get("bundle") or {}).get("sha256"):
        sys.exit("bundle.json sha256 differs from the record")
    if digest:
        b["oci"] = {"ref": r["bundle"]["ref"], "digest": digest, "published": True}
        mapsrc.dump_json(b, bj)
    gz = mapsrc.gz_large(S, int(cfg.get("gz_over_mb", 50) * 1000 * 1000))
    files, big = [], []
    for rt, _d, fs in os.walk(S):
        for f in fs:
            p = os.path.join(rt, f); files.append((os.path.relpath(p, S), os.path.getsize(p)))
            if os.path.getsize(p) > cfg.get("max_file_mb", 95) * 1000 * 1000: big.append((os.path.relpath(p, S), os.path.getsize(p)))
    prep = {"map": r["map"], "files": len(files), "bytes": sum(n for _f, n in files), "plain_bytes": r.get("mapsrc_bytes"),
            "gz": [{"file": f + ".gz", "plain_file": f, "plain_size": n, "plain_sha256": h, "size": g} for f, n, h, g in gz], "too_big": big}
    json.dump(prep, open(outp, "w"), indent=1)
    print("files=%d bytes=%d%s" % (prep["files"], prep["bytes"], "".join(" gz[%s %.0f->%.0f MB]" % (x["plain_file"], x["plain_size"] / 1e6, x["size"] / 1e6) for x in prep["gz"])))
    if big:
        sys.exit("still over the %s MB file limit after gzip: %s" % (cfg.get("max_file_mb", 95), ", ".join("%s %.0f MB" % (f, n / 1e6) for f, n in big)))

def _content_sha(p):
    h = hashlib.sha256()
    with (gzip.open(p, "rb") if p.endswith(".gz") else open(p, "rb")) as f:
        for blk in iter(lambda: f.read(1 << 20), b""): h.update(blk)
    return h.hexdigest()

def tree(d):
    return {os.path.relpath(os.path.join(rt, f), d): os.path.join(rt, f) for rt, _d, fs in os.walk(d) for f in fs}

def compare(staged, repo):
    """new | changed | unchanged.  provenance.json's export time alone is not a change; a .gz is compared by content
    (two zlib builds may compress the same bytes differently)"""
    if not os.path.isdir(repo): return "new"
    a, b = tree(staged), tree(repo)
    if set(a) != set(b): return "changed"
    for rel in sorted(a):
        if rel == "provenance.json":
            x, y = json.load(open(a[rel])), json.load(open(b[rel])); x.pop("exported_utc", None); y.pop("exported_utc", None)
            if x != y: return "changed"
        elif os.path.getsize(a[rel]) != os.path.getsize(b[rel]) and not rel.endswith(".gz"): return "changed"
        elif _content_sha(a[rel]) != _content_sha(b[rel]): return "changed"
    return "unchanged"

def install(staged, repo):
    os.makedirs(os.path.dirname(repo), exist_ok=True)
    shutil.rmtree(repo, ignore_errors=True); shutil.copytree(staged, repo)

def index_entry(r, prep, cfg, digest=None):
    d = utcc_lib.repo_for(r["map"], r["gametype"], cfg, env={})
    b = r["bundle"]
    return {"index_version": 1, "map": r["map"], "pak_map_name": r.get("pak_map_name") or utcc_lib.split_name(r["map"])[0], "gametype": r["gametype"],
            "author": r.get("author"),
            "utcc": {"url": r.get("utcc_url"), "ids": r.get("utcc_ids") or []},
            "provenance": {"origin": r.get("origin"), "record_type": r.get("record_type"), "source_pak": r.get("source_pak"),
                           "converter_commit": r.get("converter_commit"), "dump_version": r.get("dump_version"),
                           "roundtrip_lossless": r.get("roundtrip_lossless")},
            "bundle": {"ref": b["ref"], "digest": digest, "sha256": b["sha256"], "size": b.get("size"),
                       "media_type": "application/vnd.ut4.mapsrc.bundle.v1.tar+gzip"},
            "source": {"repo": d["repo"], "branch": d["branch"], "path": d["path"] + "/mapsrc",
                       "url": "https://github.com/%s/tree/%s/%s/mapsrc" % (d["repo"], d["branch"], d["path"]),
                       "mapsrc_text_sha256": r.get("mapsrc_text_sha256"), "mapsrc_assets_sha256": r.get("mapsrc_assets_sha256"),
                       "files": (prep or {}).get("files"), "bytes": (prep or {}).get("bytes"),
                       "gz": [{k: x[k] for k in ("file", "plain_size", "plain_sha256")} for x in (prep or {}).get("gz") or []]}}

def main():
    args = sys.argv[1:]
    if not args: sys.exit(__doc__)
    c, args = args[0], args[1:]
    if c == "parse": cmd_parse(args)
    elif c == "prepare": cmd_prepare(args)
    elif c == "compare": print(compare(args[0], args[1]))
    elif c == "install": install(args[0], args[1])
    elif c == "index":
        cfg = utcc_lib.load_config(opt(args, "--config")); digest = opt(args, "--digest")
        r = json.load(open(args[0])); prep = json.load(open(args[1])) if os.path.exists(args[1]) else None
        e = index_entry(r, prep, cfg, digest)
        os.makedirs(os.path.dirname(os.path.abspath(args[2])), exist_ok=True)
        new = json.dumps(e, indent=1, sort_keys=True, ensure_ascii=False) + "\n"
        old = open(args[2], encoding="utf-8").read() if os.path.exists(args[2]) else None
        if old != new: open(args[2], "w", encoding="utf-8").write(new)
        print("unchanged" if old == new else ("changed" if old else "new"))
    else: sys.exit(__doc__)

if __name__ == "__main__":
    main()
