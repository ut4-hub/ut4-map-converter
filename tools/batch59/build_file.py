#!/usr/bin/env python3
"""build_file.py <Map> [--write DIR] : the build file of one released map, <Map>.build.json, to lie beside its mapsrc.

It says how this pak came to be, so the steps can be replayed later from public data alone:
  converter   the git blob of every leg this build ran with (<Map>_legs.txt) and the LEVEL/CHECK legs that lacked a fix (<Map>_legbehind.txt); "unknown" where nothing was recorded
  level_sha256, pak_sha256   of the release record
  steps       the builds of the map up to this pak, from auto/build.done.tsv: mode (full/repair), the queue row's env (REPAIR_ONLY=..., last column), result
  corrections the per-map lines of the accept tables (killz_ok, volumes_ok, stair_ok, missing_ok, collision_ok, coverage_ok, door_unlock, drift_ok) that
              name this map (and this pak or level checksum where the line has one)
  gates       the Blitz gate verdicts of this level (blitz_gates.json) and the checks of the release record
Names of steps and checks only: no addresses or paths, and no host name given in MAPPORT_PRIVATE_WORDS (host, lane, log columns are never read).
Reads $MAPPORT_WORK (or --work) ; writes nothing unless --write DIR is given (then DIR/<Map>.build.json)."""
import os, sys, json, re, argparse

_WORDS = [w for w in re.split(r"[|,\s]+", os.environ.get("MAPPORT_PRIVATE_WORDS", "")) if w]       # host names of the caller (not in git): cut out too
PRIVATE = re.compile(r"((?:/mnt|/home|/Users|/tmp)/\S*|\b\d{1,3}\.\d{1,3}\.\d{1,3}\.\d{1,3}\b" + "".join("|" + re.escape(w) for w in _WORDS) + ")")

def rd(p):
    try: return open(p, encoding="utf-8", errors="replace").read()
    except OSError: return ""

def tsv(p):
    return [l.split("\t") for l in rd(p).splitlines() if l.strip() and not l.startswith("#")]

def clean(x):
    """a free text field of a correction line: paths and host names are cut out"""
    return PRIVATE.sub("<private>", x)

def legs(W, M):
    """the git blob of every leg THIS build ran with (<Map>_legs.txt, written by leg_drift.py at the start of the build); no file = "unknown" (nothing is guessed)"""
    t = rd(os.path.join(W, M + "_legs.txt"))
    if not t.strip(): return "unknown"
    return {os.path.basename(l.split("\t")[1]): l.split("\t")[0] for l in t.splitlines() if "\t" in l}

def legs_behind(W, M):
    """the LEVEL/CHECK legs of this build that lacked a fix of the repository (leg_drift.py: <Map>_legbehind.txt: file, class, subject); no file = "unknown" """
    p = os.path.join(W, M + "_legbehind.txt")
    if not os.path.exists(p): return "unknown"
    return [{"file": c[0], "class": c[1], "lacks": c[2]} for c in (l.split("\t") for l in rd(p).splitlines()) if len(c) >= 3]

def build(W, M):
    rec = json.loads(rd(os.path.join(W, "ready", M + ".json")) or "{}")
    lin = (rec.get("paks") or {}).get("linux") or {}
    pak, lvl = lin.get("sha256") or "", lin.get("level_sha256") or ""
    B = os.path.join(W, "batch59")
    done = [r for r in tsv(os.path.join(B, "auto", "build.done.tsv")) if len(r) >= 9 and r[1] == M]
    # the builds since the last full one, ending with the one that made this pak (its sha is column 8); later rows of other paks are not this pak's story
    end = max([i for i, r in enumerate(done) if pak and r[7] == pak] or [len(done) - 1] if done else [-1])
    start = max([i for i, r in enumerate(done[:end + 1]) if r[2] == "full"] or [0]) if done else 0
    steps = [{"mode": r[2], "env": (r[9] if len(r) > 9 else "-"), "result": r[8], "rc": r[5], "utc": r[0]} for r in done[start:end + 1]] if done else []
    corr = {}
    for f in ("killz_ok", "volumes_ok", "stair_ok", "missing_ok", "collision_ok", "coverage_ok", "publish_exceptions", "exception_named"):
        for r in tsv(os.path.join(B, f + ".tsv")):
            if r and r[0] == M and (len(r) < 2 or not re.fullmatch(r"[0-9a-f]{64}", r[1]) or r[1] in (pak, lvl)):
                corr.setdefault(f, []).append(clean("\t".join(r)))
    for f in ("door_unlock", "drift_ok"):
        for p in (os.path.join(W, f + ".tsv"), os.path.join(os.path.dirname(os.path.abspath(__file__)), f + ".tsv")):
            for r in tsv(p):
                if r and r[0] == M: corr.setdefault(f, []).append(clean("\t".join(r)))
    g = json.loads(rd(os.path.join(W, M + "-blitz_gates.json")) or "{}")
    gates = {"level_sha256": g.get("level_sha256"), "verdict": g.get("verdict"), "summary": g.get("gate_summary"),
             "for_this_level": bool(lvl) and g.get("level_sha256") == lvl} if g else None
    return {"schema": "ut4-build-file/1", "map": M, "pak_sha256": pak, "level_sha256": lvl, "released_utc": rec.get("built_utc"),
            "mapsrc_bundle_sha256": (rec.get("bundle") or {}).get("sha256"),
            "converter": {"legs": legs(W, M), "legs_behind": legs_behind(W, M)},
            "steps": steps if steps else "unknown", "corrections": corr, "gates": gates, "checks": rec.get("checks")}

def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("map"); ap.add_argument("--work", default=os.environ.get("MAPPORT_WORK") or ""); ap.add_argument("--write")
    a = ap.parse_args()
    if not a.work: print("no work dir: give --work or set MAPPORT_WORK"); return 2
    d = build(a.work, a.map)
    if not d["pak_sha256"]: print("%s: no release record with a Linux pak sha256" % a.map); return 1
    txt = json.dumps(d, indent=1, sort_keys=True) + "\n"
    bad = PRIVATE.findall(txt)
    if bad: print("REFUSED: the file would name a private thing (%s)" % bad[:3]); return 1
    if a.write:
        os.makedirs(a.write, exist_ok=True); p = os.path.join(a.write, a.map + ".build.json"); open(p, "w").write(txt); print("wrote", p)
    else: sys.stdout.write(txt)
    return 0

if __name__ == "__main__":
    sys.exit(main())
