#!/usr/bin/env python3
"""utcc_records.py <data dir> [--write] [--host user@ip] [--exclude names.txt] [--manifest manifest.tsv] [--paks dir]
                   [--stage DIR] [--only A,B]

Engine-free stage (UTCC pak -> extract -> mapsrc, no editor): classify every pak / extracted map under
<data dir>/{extract,mapsrc-out} and, with --write, write one MAPSRC-ONLY publish record per verified map:

  <stage>/ready/<Map>.json   ready_record.py format (publish_ready.sh drains it): status ready, paks {} (never a
                             playable map), mapsrc dir, bundle tarball + sha256 + ref, origin "utcc-extract",
                             plus record_type "mapsrc-only", gametype, utcc_id(s), utcc_url, author, source_pak, bundle.size
  <stage>/index.tsv          one line per record
  <stage>/failures.tsv       one line per pak / map that got NO ready record, with its class

A record is written only when: extract DONE, mapsrc exported, provenance audit.roundtrip_lossless is true and the
bundle tarball on disk hashes to bundle.json's sha256.  Maps named in --exclude (converted elsewhere) get no record.
A pak name shared by two UTCC entries with DIFFERENT content was extracted once: its record is written pending (held);
so is a map whose mapsrc holds a text file over --max-file-mb (GitHub rejects a push with a file over 100 MB).
--defer names.txt: maps awaiting a re-dump (dumper with cubemap pixels / static parameters) get no record until
extract/<Map>/REDUMP_V2 exists (written by utcc_redump.sh after the new export verified LOSSLESS).  A record is rewritten
when the bundle sha256 or the sha256 of mapsrc/assets.json changes (mapsrc_assets_sha256; dump_version 1 or 2).
Without --write nothing is written: the same classification is printed as a status summary (utcc_status.sh).
<stage> defaults to <data dir>/utcc-stage.  Nothing here publishes anything.
"""
import os, sys, json, glob, hashlib, argparse, subprocess, collections, time
HERE = os.path.dirname(os.path.abspath(__file__)); REPO = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, REPO)
import manifest_tsv
ap = argparse.ArgumentParser()
ap.add_argument("data"); ap.add_argument("--write", action="store_true"); ap.add_argument("--host", default="")
ap.add_argument("--exclude"); ap.add_argument("--manifest"); ap.add_argument("--paks"); ap.add_argument("--stage"); ap.add_argument("--only")
ap.add_argument("--defer", help="names awaiting a re-dump with the newer dumper: no record until extract/<Map>/REDUMP_V2 exists")
ap.add_argument("--max-file-mb", type=float, default=95, help="a mapsrc text file larger than this holds the record (pending)")
a = ap.parse_args()
D = os.path.abspath(a.data); X = os.path.join(D, "extract"); O = os.path.join(D, "mapsrc-out")
S = os.path.abspath(a.stage or os.path.join(D, "utcc-stage")); RD = os.path.join(S, "ready")
only = set(a.only.split(",")) if a.only else None
excl = set(l.strip().lower() for l in open(a.exclude)) if a.exclude and os.path.exists(a.exclude) else set()
def mapname(f):
    for s in ("-WindowsNoEditor.pak", ".pak"):
        if f.endswith(s): return f[:-len(s)]
    return f
def sha256(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""): h.update(b)
    return h.hexdigest()
def rd(p):
    try: return open(p).read().strip()
    except OSError: return ""
# manifest rows (all statuses) by utcc id and by md5; pak files by download id
rows = []
if a.manifest and os.path.exists(a.manifest):
    L = [l.rstrip("\n").split("\t") for l in open(a.manifest, encoding="utf-8", errors="replace") if l.strip()]
    rows = [dict(zip([c.strip().lower() for c in L[0]], r)) for r in L[1:]]
by_md5 = collections.defaultdict(list)
for r in rows:
    if r.get("status") == "ok" and r.get("md5_actual"): by_md5[r["md5_actual"].lower()].append(r)
by_id = {r.get("utcc_id"): r for r in rows}
pak_of = {}                                             # map name -> [(utcc id, pak path)]
if a.paks:
    for p in sorted(glob.glob(os.path.join(a.paks, "*", "*.pak"))):
        pak_of.setdefault(mapname(os.path.basename(p)), []).append((os.path.basename(os.path.dirname(p)), p))
defer = set(l.strip() for l in open(a.defer) if l.strip()) if a.defer and os.path.exists(a.defer) else set()
fails, recs, counts = [], [], collections.Counter()
def fail(name, cls, detail=""):
    fails.append((name, cls, detail.replace("\t", " ").replace("\n", " ")[:200])); counts[cls] += 1
# manifest rows that never yield a pak
for r in rows:
    if r.get("status") != "ok":
        fail(r.get("name", "?"), "NO-PAK-" + (r.get("status") or "?"), "utcc %s %s" % (r.get("utcc_id"), r.get("notes", "")))
names = sorted(set(os.listdir(X)) | set(pak_of))
for name in names:
    if only and name not in only: continue
    x = os.path.join(X, name); o = os.path.join(O, name); ids = pak_of.get(name, [])
    okids = [(i, p) for i, p in ids if (by_id.get(i) or {}).get("status", "ok") == "ok"]
    if ids and not okids: continue                      # counted above (manifest status not ok)
    md5 = rd(os.path.join(x, "pak.md5")).lower()
    # same pak name, different content: the other UTCC entries were never extracted
    other = [(i, p) for i, p in okids if (by_id.get(i) or {}).get("md5_actual", "").lower() not in ("", md5)] if md5 else []
    for i, p in other:
        fail(name, "SAME-NAME-OTHER-CONTENT", "utcc %s (%s) not extracted: extract/%s holds md5 %s" % (i, (by_id.get(i) or {}).get("url", ""), name, md5[:8]))
    if not os.path.exists(os.path.join(x, "DONE")):
        log = ""
        try: log = open(os.path.join(x, "extract.log"), errors="replace").read()
        except OSError: pass
        if not os.path.isdir(x): fail(name, "NOT-EXTRACTED", "no extract dir")
        elif "Out of memory" in log or "\nKilled" in log: fail(name, "OOM-AT-CAP", "map dump ran out of memory (RETRIED_BIG=%s)" % os.path.exists(os.path.join(x, "RETRIED_BIG")))
        elif "Could not find umap" in log: fail(name, "NOT-A-MAP", "pak has no umap (%s)" % ("0 files visible" if "Mounted. 0 files" in log else "no .umap among its files"))
        elif not log: fail(name, "NOT-EXTRACTED", "no extract.log")
        else: fail(name, "DUMPER-ERROR", (log.strip().splitlines() or [""])[-1])
        continue
    if name.lower() in excl:
        counts["DONE-ELSEWHERE (no record)"] += 1; continue
    if name in defer and not os.path.exists(os.path.join(x, "REDUMP_V2")):
        counts["AWAITING-REDUMP (no record yet)"] += 1; continue
    try:
        pv = json.load(open(os.path.join(o, "mapsrc", "provenance.json"))); b = json.load(open(os.path.join(o, "mapsrc", "bundle.json")))
    except Exception as ex:
        fail(name, "EXPORT-MISSING", str(ex)); continue
    ll = (pv.get("audit") or {}).get("roundtrip_lossless")
    if ll is None: fail(name, "UNVERIFIED", "exported, verify has no verdict yet"); continue
    if ll is not True: fail(name, "VERIFY-MISMATCH", "roundtrip not lossless"); continue
    tar = os.path.join(o, b["file"]); rp = os.path.join(RD, name + ".json")
    old = None
    try: old = json.load(open(rp))
    except Exception: pass
    # assets.json lists the sha256 of every mapsrc text file and bundle file: its hash changes with ANY change of the
    # export (a re-dump that only changes material text leaves the bundle sha256 as it was)
    asha = sha256(os.path.join(o, "mapsrc", "assets.json"))
    if old and (old.get("bundle") or {}).get("sha256") == b["sha256"] and old.get("record_type") == "mapsrc-only" and old.get("mapsrc_assets_sha256") == asha:
        recs.append(old); counts["record " + old["status"]] += 1; continue
    if not a.write:
        counts["verified, record not written yet"] += 1; continue
    if not os.path.exists(tar) or os.path.getsize(tar) != b["size"] or sha256(tar) != b["sha256"]:
        fail(name, "BUNDLE-SHA", "bundle tarball missing or not the bytes bundle.json records"); continue
    env = dict(os.environ, MAPPORT_DATA=D, MAPPORT_WORK=S, MAPPORT_RECOVERED=os.path.join(S, "no-paks"), MAPPORT_UE="/nonexistent", MAPPORT_UE_VERSION="")
    cmd = [sys.executable, os.path.join(REPO, "ready_record.py"), name, "--mapsrc", o, "--origin", "utcc-extract"]
    if a.host: cmd += ["--host", a.host]
    # GitHub rejects a push holding any file over 100 MB: such a mapsrc must not reach the publisher's commit
    bigf = [(os.path.getsize(os.path.join(o, "mapsrc", f)), f) for f in os.listdir(os.path.join(o, "mapsrc")) if os.path.isfile(os.path.join(o, "mapsrc", f))]
    bigf = [(n_, f) for n_, f in bigf if n_ > a.max_file_mb * 1e6]
    import re as _re
    if not _re.match(r"^[A-Za-z0-9._-]+$", name): cmd += ["--hold", "the pak file name is not a clean map name (%r): rename before it becomes a repo dir and a tag" % name]
    elif bigf: cmd += ["--hold", "mapsrc/%s is %d MB (over the %d MB git file limit): needs a split or LFS before it can be committed" % (max(bigf)[1], max(bigf)[0] / 1e6, a.max_file_mb)]
    elif other: cmd += ["--hold", "pak name shared with UTCC %s (different content, not extracted): decide which entry owns the name" % ",".join(i for i, _ in other)]
    r = subprocess.run(cmd, env=env, capture_output=True, text=True)
    try: rec = json.load(open(rp))
    except Exception:
        fail(name, "RECORD-ERROR", (r.stderr or r.stdout).strip()[-200:]); continue
    if rec.get("paks") or not rec.get("mapsrc") or not (rec.get("bundle") or {}).get("path"):
        os.remove(rp); fail(name, "RECORD-ERROR", "record is not mapsrc-only: %s" % (r.stdout.strip()[-150:])); continue
    same = [r_ for r_ in by_md5.get(md5, [])]
    rec["record_type"] = "mapsrc-only"; rec["engine"] = None; rec["mapsrc_assets_sha256"] = asha
    rec["dump_version"] = 2 if os.path.exists(os.path.join(x, "REDUMP_V2")) else 1
    try: rec["gametype"] = json.load(open(os.path.join(o, "mapsrc", "map.json"))).get("gametype")
    except Exception: rec["gametype"] = None
    rec["utcc_ids"] = sorted(set(r_["utcc_id"] for r_ in same), key=lambda s: int(s) if s.isdigit() else 0)
    rec["source_pak"] = pv.get("source_pak"); rec["bundle"]["size"] = b["size"]
    rec["converter_commit"] = (pv.get("tools") or {}).get("converter_commit")
    json.dump(rec, open(rp, "w"), indent=1)
    recs.append(rec); counts["record " + rec["status"]] += 1
if a.write:
    with open(os.path.join(S, "index.tsv"), "w") as f:
        f.write("map\tstatus\tgametype\tauthor\tutcc_url\tutcc_ids\tbundle_sha256\tbundle_bytes\tpak_sha256\tmapsrc\tbundle\trecord\n")
        for r in sorted(recs, key=lambda r: r["map"]):
            f.write("\t".join(str(v or "") for v in (r["map"], r["status"], r.get("gametype"), r.get("author"), r.get("utcc_url"), ",".join(r.get("utcc_ids") or []),
                    r["bundle"]["sha256"], r["bundle"].get("size"), (r.get("source_pak") or {}).get("sha256"), r["mapsrc"], r["bundle"]["path"],
                    os.path.join(RD, r["map"] + ".json"))) + "\n")
    with open(os.path.join(S, "failures.tsv"), "w") as f:
        f.write("name\tclass\tdetail\n" + "".join("\t".join(x) + "\n" for x in sorted(fails)))
print("%s  paks=%d  extract dirs=%d  extracted(DONE)=%d" % (time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), sum(len(v) for v in pak_of.values()),
      len(os.listdir(X)), len(glob.glob(os.path.join(X, "*", "DONE")))))
for k, v in sorted(counts.items()): print("  %-36s %d" % (k, v))
ex = {}
for n, c, d in fails: ex.setdefault(c, "%s: %s" % (n, d))
for c in sorted(ex):
    if not c.startswith("NO-PAK-no-download"): print("  e.g. %-24s %s" % (c, ex[c][:150]))
# rate: extractions and records finished in the last hour (file times)
now = time.time()
def recent(pat): return sum(1 for p in glob.glob(pat) if now - os.path.getmtime(p) < 3600)
print("  last hour: extracted=%d records=%d" % (recent(os.path.join(X, "*", "DONE")), recent(os.path.join(RD, "*.json"))))
