#!/usr/bin/env python3
"""utcc_regametype.py <data dir> [--apply] [--manifest manifest.tsv] [--catalog maps.json] [--defer names.txt]
                        [--commit SHA] [--chunk 20] [--stage DIR]

Re-export (NO re-dump) every exported map whose map.json gametype is not the one gametypes.canonical() gives for its
name + manifest row: the joined values of the first exports ("TDMDM", "ELITDMDM") and the raw tokens ("AS2", "BT").
Without --apply it only lists them (map, gametype now, wanted).  With --apply, chunk by chunk: the map's ready record
is removed first (so nothing stages or drains a half-written export), mapsrc_batch.py re-exports and verifies it, and a
map that does not come back LOSSLESS is reported (it keeps no record).  Maps named in --defer are skipped until
extract/<Map>/REDUMP_V2 exists (the running re-dump re-exports them itself).  Idempotent: run it again after the
re-dump to pick up the maps that it exported with a raw token.  Run utcc_status.sh records afterwards.
Stop: touch <stage>/REGAMETYPE_STOP.
"""
import os, sys, json, re, argparse, subprocess
HERE = os.path.dirname(os.path.abspath(__file__)); REPO = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, REPO); sys.path.insert(0, HERE)
import manifest_tsv, gametypes
ap = argparse.ArgumentParser()
ap.add_argument("data"); ap.add_argument("--apply", action="store_true"); ap.add_argument("--manifest"); ap.add_argument("--catalog")
ap.add_argument("--defer"); ap.add_argument("--commit", default=""); ap.add_argument("--chunk", type=int, default=20); ap.add_argument("--stage")
ap.add_argument("--only")
a = ap.parse_args()
D = os.path.abspath(a.data); X = os.path.join(D, "extract"); O = os.path.join(D, "mapsrc-out")
S = os.path.abspath(a.stage or os.path.join(D, "utcc-stage"))
by_md5 = manifest_tsv.load(a.manifest)
defer = set(l.strip() for l in open(a.defer) if l.strip()) if a.defer and os.path.exists(a.defer) else set()
only = set(a.only.split(",")) if a.only else None
def header_gametype(name):
    try:
        m = re.search(r'"gametype": "([^"]*)"', open(os.path.join(O, name, "mapsrc", "map.json"), encoding="utf-8", errors="replace").read(4096))
        return m.group(1) if m else None
    except OSError:
        return "?"
todo, waiting = [], 0
for name in sorted(os.listdir(X)):
    x = os.path.join(X, name)
    if (only and name not in only) or not os.path.exists(os.path.join(x, "DONE")) or not os.path.isdir(os.path.join(O, name, "mapsrc")):
        continue
    try: row = by_md5.get(open(os.path.join(x, "pak.md5")).read().strip().lower())
    except OSError: row = None
    if not row or "gametype" not in row or row.get("status", "ok").lower() != "ok":
        continue
    want, have = gametypes.canonical(name, row.get("gametype")), header_gametype(name)
    if want == have:
        continue
    if name in defer and not os.path.exists(os.path.join(x, "REDUMP_V2")):
        waiting += 1; continue
    todo.append((name, have, want))
for t in todo: print("%s\t%s\t%s" % t)
print("REGAMETYPE to re-export=%d  awaiting their re-dump (skipped now)=%d" % (len(todo), waiting), flush=True)
if not a.apply or not todo:
    sys.exit(0)
bad = []
for i in range(0, len(todo), a.chunk):
    if os.path.exists(os.path.join(S, "REGAMETYPE_STOP")):
        print("stop file: stopping before chunk %d" % (i // a.chunk)); break
    ch = [t[0] for t in todo[i:i + a.chunk]]
    for n in ch:
        try: os.remove(os.path.join(S, "ready", n + ".json"))
        except OSError: pass
    cmd = [sys.executable, os.path.join(REPO, "mapsrc_batch.py"), X, O, "--only", ",".join(ch), "--commit", a.commit]
    if a.catalog: cmd += ["--catalog", a.catalog]
    if a.manifest: cmd += ["--manifest", a.manifest]
    r = subprocess.run(cmd, capture_output=True, text=True, cwd=D)
    for n in ch:
        try:
            pv = json.load(open(os.path.join(O, n, "mapsrc", "provenance.json"))); ok = pv["audit"]["roundtrip_lossless"] is True
        except Exception:
            ok = False
        want = dict((t[0], t[2]) for t in todo)[n]
        if not ok or header_gametype(n) != want:
            bad.append(n); print("FAIL %s: lossless=%s gametype=%s wanted=%s" % (n, ok, header_gametype(n), want))
    print("chunk %d/%d done (%d maps, failures so far %d) %s" % (i // a.chunk + 1, (len(todo) + a.chunk - 1) // a.chunk, len(ch), len(bad),
          (r.stdout.strip().splitlines() or [""])[-1]), flush=True)
print("REGAMETYPE-EXIT re-exported=%d failed=%d %s" % (len(todo) - len(bad), len(bad), " ".join(bad)))
sys.exit(1 if bad else 0)
