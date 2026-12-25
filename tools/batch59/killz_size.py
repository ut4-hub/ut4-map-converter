# killz_size.py <workdir> <out.json>: offline sizing of auto_killz across built maps (reads only <Map>_killz.txt,
# <Map>_oow.txt and <Map>-actors.json; no editor).  One row per map: recorded floor / KillZ, source KillZ, volume z ranges.
# killz_rule.py is taken from the work dir, this script's dir or the repo root.
import json, glob, os, re, sys
_d = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [_d, os.path.dirname(os.path.dirname(_d)), sys.argv[1]]
import killz_rule as K
W = sys.argv[1]; rows = []
def grab(p, rx):
    try: s = open(p, errors="replace").read()
    except Exception: return None
    mm = re.search(rx, s); return mm
for kf in sorted(glob.glob(os.path.join(W, "*_killz.txt"))):
    mp = os.path.basename(kf)[:-len("_killz.txt")]
    r = {"map": mp, "killz_mtime": int(os.path.getmtime(kf))}
    g = grab(kf, r"walkable refs=(\d+) lowest_floor_z=(-?[\d.]+)\s+KillZ: (-?[\d.]+) -> (-?[\d.]+) \(margin (\d+)\)")
    if g: r.update(refs=int(g.group(1)), floor=float(g.group(2)), prev=float(g.group(3)), computed=float(g.group(4)), margin=float(g.group(5)))
    else: r["killz_txt"] = open(kf, errors="replace").read()[:200]
    g = grab(os.path.join(W, mp + "_oow.txt"), r"lowest geometry z=(-?[\d.]+) -> KillZ=(-?[\d.]+)")
    if g: r.update(geom_z=float(g.group(1)), oow_killz=float(g.group(2)))
    d = os.path.join(W, mp + "-actors.json")
    if os.path.exists(d):
        ex = json.load(open(d, encoding="utf-8"))
        r["src_killz"], r["authored"] = K.source_killz(ex)
        r["volumes"] = K.dump_volumes(ex)
        # walkable refs from the dump too (class-name match like the leg), as a cross-check of the recorded floor
        zs = []
        for e in ex:
            t = (e.get("Type") or "").lower()
            if e.get("Outer") == "PersistentLevel" and any(k in t for k in ("playerstart", "pickup", "weapon", "ammo", "health", "armor", "powerup", "flagbase", "flagspawner")):
                rc = K._ref(ex, (e.get("Properties") or {}).get("RootComponent")) or {}
                L = (rc.get("Properties") or {}).get("RelativeLocation")
                if L: zs.append(L.get("Z", 0.0))
        r["dump_refs"] = len(zs); r["dump_floor"] = min(zs) if zs else None
    else: r["nodump"] = True
    rows.append(r)
json.dump(rows, open(sys.argv[2], "w"), indent=0)
print(len(rows), "rows")
