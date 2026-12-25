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
NAMES: a pak name shared by two UTCC entries with DIFFERENT content, or an unclean pak file name ("X (1)"), is
extracted and exported as <Map>__utcc<id> (utcc_pairs.sh; BOTH members of a pair carry the suffix); the plain name then
has no record.  Until that is done the plain name's record is written pending (held).  A record whose bundle tag would
equal another record's is held too.
LARGE TEXT: mapsrc files over the publish table's gz_over_mb are listed in the record (large_text_files); the publisher
(publish_utcc.sh) stores them as <file>.gz, so they no longer hold a record.
A record is also rewritten when the gametype in map.json or the mapsrc text (mapsrc_text_sha256: every mapsrc file but
provenance.json) changed: assets.json does not cover map.json, so a gametype-only re-export changes neither sha above.
--defer names.txt: maps awaiting a re-dump (dumper with cubemap pixels / static parameters) get no record until
extract/<Map>/REDUMP_V2 exists (written by utcc_redump.sh after the new export verified LOSSLESS).  A record is rewritten
when the bundle sha256 or the sha256 of mapsrc/assets.json changes (mapsrc_assets_sha256; dump_version 1 or 2).
Without --write nothing is written: the same classification is printed as a status summary (utcc_status.sh).
<stage> defaults to <data dir>/utcc-stage.  Nothing here publishes anything.
"""
import os, sys, json, glob, hashlib, argparse, subprocess, collections, time
HERE = os.path.dirname(os.path.abspath(__file__)); REPO = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, REPO); sys.path.insert(0, HERE)
import manifest_tsv, utcc_lib, re
ap = argparse.ArgumentParser()
ap.add_argument("data"); ap.add_argument("--write", action="store_true"); ap.add_argument("--host", default="")
ap.add_argument("--exclude"); ap.add_argument("--manifest"); ap.add_argument("--paks"); ap.add_argument("--stage"); ap.add_argument("--only")
ap.add_argument("--defer", help="names awaiting a re-dump with the newer dumper: no record until extract/<Map>/REDUMP_V2 exists")
ap.add_argument("--config", help="publish table (default tools/utcc/utcc_repos.json)")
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
pak_of, pak_by_id = {}, {}                              # map name -> [(utcc id, pak path)]; utcc id -> [(map name, pak path)]
if a.paks:
    for p in sorted(glob.glob(os.path.join(a.paks, "*", "*.pak"))):
        pak_of.setdefault(mapname(os.path.basename(p)), []).append((os.path.basename(os.path.dirname(p)), p))
        pak_by_id.setdefault(os.path.basename(os.path.dirname(p)), []).append((mapname(os.path.basename(p)), p))
CFG = utcc_lib.load_config(a.config); GZ_OVER = CFG.get("gz_over_mb", 50) * 1000 * 1000
def header_gametype(mapsrc):
    """gametype from the head of map.json (the header keys come first, one per line): no need to parse 200 MB"""
    try:
        m = re.search(r'"gametype": "([^"]*)"', open(os.path.join(mapsrc, "map.json"), encoding="utf-8", errors="replace").read(4096))
        return m.group(1) if m else json.load(open(os.path.join(mapsrc, "map.json"))).get("gametype")
    except Exception:
        return None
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
def text_sha(mapsrc, files):
    h = hashlib.sha256()
    for rel, _n in files: h.update(("%s %s\n" % (sha256(os.path.join(mapsrc, rel)), rel)).encode())
    return h.hexdigest()
defer = set(l.strip() for l in open(a.defer) if l.strip()) if a.defer and os.path.exists(a.defer) else set()
fails, recs, counts = [], [], collections.Counter()
def fail(name, cls, detail=""):
    fails.append((name, cls, detail.replace("\t", " ").replace("\n", " ")[:200])); counts[cls] += 1
# manifest rows that never yield a pak
for r in rows:
    if r.get("status") != "ok":
        fail(r.get("name", "?"), "NO-PAK-" + (r.get("status") or "?"), "utcc %s %s" % (r.get("utcc_id"), r.get("notes", "")))
xdirs = set(os.listdir(X))
names = sorted(xdirs | set(pak_of))
todo_recs = []
for name in names:
    if only and name not in only: continue
    base, sid = utcc_lib.split_name(name)
    x = os.path.join(X, name); o = os.path.join(O, name)
    # a suffixed name (<Map>__utcc<id>) is ONE UTCC entry: its pak is the one of that id
    ids = [(sid, p) for _n, p in pak_by_id.get(sid, [])] if sid else pak_of.get(name, [])
    okids = [(i, p) for i, p in ids if (by_id.get(i) or {}).get("status", "ok") == "ok"]
    if ids and not okids: continue                      # counted above (manifest status not ok)
    if not sid and okids and not os.path.exists(os.path.join(x, "DONE")):
        # the plain name was given up for suffixed names (a same-name pair, or an unclean pak name): every different
        # content of it is extracted under <Map>__utcc<id>, so the plain name is not a map of its own any more
        groups = {}
        for i, _p in okids: groups.setdefault((by_id.get(i) or {}).get("md5_actual", "").lower() or i, []).append(i)
        if all(any(utcc_lib.pub_name(name, i) in xdirs for i in g) for g in groups.values()):
            counts["RENAMED to <Map>__utcc<id> (no record under the pak name)"] += 1; continue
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
    ms = os.path.join(o, "mapsrc"); gt_now = header_gametype(ms); tstat, tfiles = text_state(ms)
    hold = None
    if not utcc_lib.CLEAN.match(name): hold = "the pak file name is not a clean map name (%r): export it as %s (utcc_pairs.sh)" % (name, utcc_lib.pub_name(name, okids[0][0] if okids else "?"))
    elif other: hold = "pak name shared with UTCC %s (different content, not extracted): both become <Map>__utcc<id> (utcc_pairs.sh)" % ",".join(i for i, _ in other)
    if old and (old.get("bundle") or {}).get("sha256") == b["sha256"] and old.get("record_type") == "mapsrc-only" and old.get("mapsrc_assets_sha256") == asha \
       and old.get("gametype") == gt_now and old.get("mapsrc_text_stat") == tstat and old.get("mapsrc_text_sha256") \
       and (old.get("status") == "pending") == bool(hold) and (not hold or old.get("reason") == hold) and old.get("status") in ("ready", "pending"):
        recs.append(old); counts["record " + old["status"]] += 1; continue
    if not a.write:
        counts["verified, record not written yet"] += 1; continue
    if not os.path.exists(tar) or os.path.getsize(tar) != b["size"] or sha256(tar) != b["sha256"]:
        fail(name, "BUNDLE-SHA", "bundle tarball missing or not the bytes bundle.json records"); continue
    env = dict(os.environ, MAPPORT_DATA=D, MAPPORT_WORK=S, MAPPORT_RECOVERED=os.path.join(S, "no-paks"), MAPPORT_UE="/nonexistent", MAPPORT_UE_VERSION="")
    cmd = [sys.executable, os.path.join(REPO, "ready_record.py"), name, "--mapsrc", o, "--origin", "utcc-extract"]
    if a.host: cmd += ["--host", a.host]
    if hold: cmd += ["--hold", hold]
    else: cmd += ["--release", "mapsrc-only record: export LOSSLESS, bundle hashed"] if old and old.get("status") == "pending" else []
    r = subprocess.run(cmd, env=env, capture_output=True, text=True)
    try: rec = json.load(open(rp))
    except Exception:
        fail(name, "RECORD-ERROR", (r.stderr or r.stdout).strip()[-200:]); continue
    if rec.get("paks") or not rec.get("mapsrc") or not (rec.get("bundle") or {}).get("path"):
        os.remove(rp); fail(name, "RECORD-ERROR", "record is not mapsrc-only: %s" % (r.stdout.strip()[-150:])); continue
    same = [r_ for r_ in by_md5.get(md5, [])]
    rec["record_type"] = "mapsrc-only"; rec["engine"] = None; rec["mapsrc_assets_sha256"] = asha
    # a released hold leaves ready_record's "released: ..." note as the reason: a mapsrc-only ready record has none
    if rec["status"] == "ready": rec["reason"] = None; rec.pop("notes", None)
    rec["mapsrc_text_stat"] = tstat; rec["mapsrc_text_sha256"] = text_sha(ms, tfiles); rec["mapsrc_bytes"] = tstat[1]
    rec["large_text_files"] = [{"file": r_, "size": n_} for r_, n_ in tfiles if n_ > GZ_OVER]
    rec["pak_map_name"] = mapname(rd(os.path.join(x, "pak.name"))) or base
    rec["dump_version"] = 2 if os.path.exists(os.path.join(x, "REDUMP_V2")) else 1
    rec["gametype"] = gt_now
    rec["utcc_ids"] = sorted(set(r_["utcc_id"] for r_ in same) | ({sid} if sid else set()), key=lambda s: int(s) if s.isdigit() else 0)
    rec["source_pak"] = pv.get("source_pak"); rec["bundle"]["size"] = b["size"]
    rec["converter_commit"] = (pv.get("tools") or {}).get("converter_commit")
    json.dump(rec, open(rp, "w"), indent=1)
    recs.append(rec); counts["record " + rec["status"]] += 1
# one bundle tag per record: two records that would publish to the same tag are both held
by_ref = collections.defaultdict(list)
for r in recs: by_ref[(r.get("bundle") or {}).get("ref")].append(r)
for ref, rs in by_ref.items():
    if len(rs) > 1:
        for r in rs:
            fail(r["map"], "TAG-COLLISION", "bundle tag %s is also the tag of %s" % (ref, ",".join(q["map"] for q in rs if q is not r)))
            if a.write and r["status"] == "ready":
                r["status"] = "pending"; r["reason"] = "bundle tag %s shared with %s" % (ref, ",".join(q["map"] for q in rs if q is not r))
                json.dump(r, open(os.path.join(RD, r["map"] + ".json"), "w"), indent=1)
if a.write:
    # a record file with no record in this pass (its map was renamed to <Map>__utcc<id>, is being re-exported, or no
    # longer verifies) must not stay drainable
    live = set(r["map"] for r in recs)
    if not only:
        for f in glob.glob(os.path.join(RD, "*.json")):
            if os.path.basename(f)[:-5] not in live:
                os.remove(f); counts["stale record file removed"] += 1
    if not only:                                     # --only rewrites single records, never the full lists
        with open(os.path.join(S, "index.tsv"), "w") as f:
            f.write("map\tstatus\tgametype\tauthor\tutcc_url\tutcc_ids\tbundle_sha256\tbundle_bytes\tpak_sha256\tmapsrc\tbundle\trecord\tmapsrc_bytes\tlarge_text_bytes\trepo\trepo_path\n")
            for r in sorted(recs, key=lambda r: r["map"]):
                rp_ = utcc_lib.repo_for(r["map"], r.get("gametype"), CFG)
                f.write("\t".join(str(v or "") for v in (r["map"], r["status"], r.get("gametype"), r.get("author"), r.get("utcc_url"), ",".join(r.get("utcc_ids") or []),
                        r["bundle"]["sha256"], r["bundle"].get("size"), (r.get("source_pak") or {}).get("sha256"), r["mapsrc"], r["bundle"]["path"],
                        os.path.join(RD, r["map"] + ".json"), r.get("mapsrc_bytes"), sum(x_["size"] for x_ in r.get("large_text_files") or []),
                        rp_["repo"], rp_["path"])) + "\n")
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
