#!/usr/bin/env python3
"""mapsrc_batch.py <extract root> <out root> [--catalog maps.json] [--only A,B] [--commit SHA]

Export + verify mapsrc for every extracted map (extract_batch.sh output).
Author / UTCC link come from the ut4-map-sources catalog (docs/data/maps.json,
matched by name or variant); otherwise from the map's own level summary.
Writes <out>/batch.tsv (map, verdict, sizes, bundle sha256) and
<out>/publish.sh: the exact `oras push` per bundle for whoever holds the
registry token (the token is read from the environment, never written).
"""
import os, sys, json, re, subprocess, argparse
HERE = os.path.dirname(os.path.abspath(__file__))
ap = argparse.ArgumentParser()
ap.add_argument("extract"); ap.add_argument("out"); ap.add_argument("--catalog")
ap.add_argument("--only"); ap.add_argument("--commit", default="")
ap.add_argument("--gametype", default="auto", help="output gametype dir; auto = from the map name prefix")
ap.add_argument("--manifest", help="download manifest tsv (contentId, md5, filename): source link by pak md5")
ap.add_argument("--skip-done", action="store_true", help="skip maps already exported LOSSLESS in <out>")
a = ap.parse_args()
cat = {}
if a.catalog and os.path.exists(a.catalog):
    for m in json.load(open(a.catalog))["maps"]:
        for n in [m["name"]] + list(m.get("variants") or []):
            cat.setdefault(n.lower(), m)
GT = {"FR": "FlagRun", "DM": "Deathmatch", "CTF": "CTF", "DUEL": "Duel", "TDM": "TeamDeathmatch", "AS": "Assault",
      "SD": "Showdown", "TSD": "Showdown", "ICTF": "CTF", "BR": "BombingRun", "DOM": "Domination", "ONS": "Onslaught",
      "WAR": "Warfare", "ELIM": "Elimination", "KOTH": "KingOfTheHill", "LMS": "LastManStanding", "SIEGE": "Siege"}
def gametype_of(name):
    if a.gametype != "auto":
        return a.gametype
    pre = name.split("-", 1)[0].upper() if "-" in name else ""
    return GT.get(pre, "Other")
import manifest_tsv
by_md5, by_utcc = manifest_tsv.load(a.manifest), {}
for m in cat.values():
    if m.get("utcc"):
        by_utcc[str(m["utcc"])] = m
only = set(a.only.split(",")) if a.only else None
os.makedirs(a.out, exist_ok=True)
rows, pub = [], ["#!/usr/bin/env bash", "# publish mapsrc bundles (run by a holder of a write:packages token)",
                 '# usage: GH_TOKEN=$(gh auth token) bash publish.sh', "set -euo pipefail",
                 'echo "$GH_TOKEN" | oras login ghcr.io -u "${GH_USER:-ut4-hub}" --password-stdin', 'cd "$(dirname "$0")"']
for name in sorted(os.listdir(a.extract)):
    X = os.path.join(a.extract, name)
    if not os.path.exists(os.path.join(X, "DONE")) or (only and name not in only):
        continue
    if a.skip_done:
        try:
            if json.load(open(os.path.join(a.out, name, "mapsrc", "provenance.json")))["audit"]["roundtrip_lossless"]:
                continue
        except Exception:
            pass
    md5p = os.path.join(X, "pak.md5")
    row = by_md5.get(open(md5p).read().strip().lower()) if os.path.exists(md5p) else None
    row = row or {}
    if row and row.get("status", "ok").lower() != "ok":
        rows.append([name, "SKIPPED-" + row["status"], "", "", "", ""]); continue
    utcc = row.get("utcc_id")
    c = (by_utcc.get(utcc) if utcc else None) or cat.get(name.lower()) or {}
    utcc = utcc or c.get("utcc")
    author = row.get("author") or c.get("author")
    url = row.get("url") or ("https://utcustomcontent.com/map/%s" % utcc if utcc else None)
    gt = row.get("gametype") or ""
    if gt and a.gametype == "auto" and "," in gt:
        # several gametypes listed ("ELI,TDM,DM"): the output dir is ONE gametype - the one the map name's prefix
        # names when it is a known prefix, else the first listed.  (Joining them gave dirs like "ELITDMDM".)
        pre = name.split("-", 1)[0].upper() if "-" in name else ""
        first = gt.split(",")[0].strip()
        gt = GT.get(pre) or GT.get(first.upper(), re.sub(r"[^A-Za-z0-9]+", "", first) or None)
    else:
        gt = GT.get(gt.upper(), re.sub(r"[^A-Za-z0-9]+", "", gt.split("(")[0]) or None) if gt and a.gametype == "auto" else None
    cmd = [sys.executable, os.path.join(HERE, "mapsrc.py"), "export", X, a.out, "--gametype", gt or gametype_of(name),
           "--converter-commit", a.commit]
    if author: cmd += ["--author", author]
    if url: cmd += ["--utcc", url]
    O = os.path.join(a.out, name)
    tar = os.path.join(O, "%s.mapsrc-bundle.tar.gz" % name)
    # --skip-done: an export that is complete on disk (bundle tar of the recorded size) but has no verdict yet (the
    # verify crashed, or was interrupted) is only verified again, not exported again
    have = False
    if a.skip_done:
        try:
            _b = json.load(open(os.path.join(O, "mapsrc", "bundle.json")))
            _pv = json.load(open(os.path.join(O, "mapsrc", "provenance.json")))
            have = os.path.getsize(tar) == _b["size"] and _pv["audit"]["roundtrip_lossless"] is None \
                and _pv["source_pak"]["md5"] == open(md5p).read().strip().lower()
        except Exception:
            have = False
    r = None if have else subprocess.run(cmd, capture_output=True, text=True)
    if r is not None and (r.returncode != 0 or not os.path.exists(tar)):
        rows.append([name, "EXPORT-FAIL", "", "", "", (r.stderr or r.stdout).strip().splitlines()[-1][:120] if (r.stderr or r.stdout) else ""])
        continue
    v = subprocess.run([sys.executable, os.path.join(HERE, "mapsrc.py"), "verify", os.path.join(X, "actors.json"), O, tar, "--record"],
                       capture_output=True, text=True)
    b = json.load(open(os.path.join(O, "mapsrc", "bundle.json")))
    git_mb = sum(os.path.getsize(os.path.join(rt, f)) for rt, _d, fs in os.walk(os.path.join(O, "mapsrc")) for f in fs) / 1e6
    # a verify that printed no verdict crashed (disk full, unreadable bundle): that is not a MISMATCH of the map
    verdict = "LOSSLESS" if v.returncode == 0 else ("MISMATCH" if "-> MISMATCH" in v.stdout else "VERIFY-ERROR")
    rows.append([name, verdict, "%.1f" % git_mb, "%.1f" % (b["size"] / 1e6), b["sha256"],
                 (author or "") if verdict != "VERIFY-ERROR" else ((v.stderr or v.stdout).strip().splitlines() or [""])[-1][:120]])
    pub.append('oras push %s --artifact-type application/vnd.ut4.mapsrc.v1 "%s/%s:%s"' % (
        b["oci"]["ref"], name, b["file"], b["media_type"]))
    print(rows[-1][0], rows[-1][1], "git=%sMB bundle=%sMB" % (rows[-1][2], rows[-1][3]), flush=True)
with open(os.path.join(a.out, "batch.tsv"), "w") as f:
    f.write("map\tverdict\tgit_mb\tbundle_mb\tbundle_sha256\tauthor\n" + "".join("\t".join(r) + "\n" for r in rows))
open(os.path.join(a.out, "publish.sh"), "w").write("\n".join(pub) + "\n")
print("BATCH-EXIT maps=%d lossless=%d" % (len(rows), sum(1 for r in rows if r[1] == "LOSSLESS")))
