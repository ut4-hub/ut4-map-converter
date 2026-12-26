#!/usr/bin/env python3
"""viewpoints.py <map dir with mapsrc/> <out viewpoints.json> [--pak <cooked pak>] [--engine 5.9] [--platform Linux]

Per-map camera viewpoints for screenshot verification, derived from mapsrc
alone (no engine).  A renderer teleports a spectator with
`BugItGo x y z pitch yaw roll` to each entry and takes a screenshot of the
COOKED map, so a person can check lighting and layout by eye.

Entries (6-10): each team's player-start cluster (eye height, facing as
authored), the flag spawner / delivery point / flag bases (looked at from
4 m back and above), the map's own intro (LineUpZone) and spectator cameras,
and one high overview looking down 45 degrees.
Units: cm, degrees, UE convention (X forward, Z up; rot = pitch, yaw, roll).
"""
import sys, os, json, math, re, argparse

def leaf(c): return (c or "").rsplit(".", 1)[-1]
def V(d, dflt=(0.0, 0.0, 0.0)):
    return (float(d.get("X", dflt[0])), float(d.get("Y", dflt[1])), float(d.get("Z", dflt[2]))) if isinstance(d, dict) else dflt
def R(d):
    return (float(d.get("Pitch", 0.0)), float(d.get("Yaw", 0.0)), float(d.get("Roll", 0.0))) if isinstance(d, dict) else (0.0, 0.0, 0.0)
def rot_vec(r, v):
    p, y, ro = (math.radians(a) for a in r)
    cp, sp, cy, sy, cr, sr = math.cos(p), math.sin(p), math.cos(y), math.sin(y), math.cos(ro), math.sin(ro)
    x, yy, z = v
    return (cp * cy * x + (sr * sp * cy - cr * sy) * yy + (-(cr * sp * cy) - sr * sy) * z,
            cp * sy * x + (sr * sp * sy + cr * cy) * yy + (cy * sr - cr * sp * sy) * z,
            sp * x + (-sr * cp) * yy + (cr * cp) * z)
def fwd(r):
    return rot_vec(r, (1.0, 0.0, 0.0))
def look(frm, to):
    dx, dy, dz = to[0] - frm[0], to[1] - frm[1], to[2] - frm[2]
    return (math.degrees(math.atan2(dz, math.hypot(dx, dy))), math.degrees(math.atan2(dy, dx)), 0.0)
def quat_fwd(q):
    x, y, z, w = (float(q.get(k, 0.0)) for k in ("X", "Y", "Z", "W"))
    return (1 - 2 * (y * y + z * z), 2 * (x * y + w * z), 2 * (x * z - w * y))
def vp(name, loc, rot, kind):
    return {"name": name, "kind": kind, "loc": [round(c, 1) for c in loc], "rot": [round(a, 1) for a in rot]}

def main():
    ap = argparse.ArgumentParser(); ap.add_argument("mapdir"); ap.add_argument("out")
    ap.add_argument("--dump", default=os.environ.get("MAPPORT_JSON", ""), help="the author's actors dump (BSP tree): an objective camera inside solid is moved")
    ap.add_argument("--floor", default=os.environ.get("MAPPORT_FLOORCHECK", ""), help="the floor check tsv (x, y, z_pawn_centre, verdict): the objective cameras stand where a pawn does")
    ap.add_argument("--pak"); ap.add_argument("--engine", default=""); ap.add_argument("--platform", default="Linux")
    a = ap.parse_args()
    S = os.path.join(a.mapdir, "mapsrc") if os.path.isdir(os.path.join(a.mapdir, "mapsrc")) else a.mapdir
    m = json.load(open(os.path.join(S, "map.json"), encoding="utf-8"))
    # ALL level actors: a heavy one (landscape, foliage, a big Blueprint) is in bundle/level/bsp.json.gz, not in map.json
    sys.path[:0] = [os.path.dirname(os.path.abspath(__file__)), os.path.join(os.environ.get("MAPPORT_DATA", "."), "ut4-map-converter")]
    try:                                     # mapsrc.py runs from the host's clone, not from the work dir
        import mapsrc
        ACTORS = mapsrc.level_actors(a.mapdir)[1]
    except (ImportError, AttributeError) as ex:
        print("warning: no current mapsrc.py (%s): actors of map.json only" % ex, file=sys.stderr); ACTORS = m["actors"]
    prov = json.load(open(os.path.join(S, "provenance.json")))
    by_id = {}
    def idx(o):
        by_id[o["id"]] = o
        for s in o.get("sub", []): idx(s)
    for o in ACTORS: idx(o)
    def root_of(o):
        r = (o.get("props") or {}).get("RootComponent")
        return by_id.get(r["$ref"]) if isinstance(r, dict) and "$ref" in r else None
    _w = {}
    def world(o, depth=0):
        """(loc, rot) of an actor: its root component, composed with the actor it is attached to"""
        if o["id"] in _w: return _w[o["id"]]
        rc = root_of(o); p = (rc or {}).get("props") or {}
        loc, rot = V(p.get("RelativeLocation")), R(p.get("RelativeRotation"))
        par = p.get("AttachParent")
        if isinstance(par, dict) and "$ref" in par and depth < 4:
            pa = by_id.get(par["$ref"].split(".")[0])
            if pa is not None and pa["id"] != o["id"]:
                pl, pr = world(pa, depth + 1)
                d = rot_vec(pr, loc)
                loc = (pl[0] + d[0], pl[1] + d[1], pl[2] + d[2]); rot = (pr[0] + rot[0], pr[1] + rot[1], pr[2] + rot[2])
        _w[o["id"]] = (loc, rot); return _w[o["id"]]
    out, pts = [], []
    starts, objectives, cams, lineups = {}, [], [], []
    for o in ACTORS:
        c = leaf(o["class"]); props = o.get("props") or {}
        if root_of(o) is None: continue
        loc, rot = world(o)
        if c in ("StaticMeshActor",) or "PlayerStart" in c or "Pickup" in c or "WeaponBase" in c:
            pts.append(loc)
        if "PlayerStart" in c:
            # a team start with no TeamNum in its delta sits at the class default (0 = red)
            t = props.get("TeamNum", props.get("TeamIndex", 0 if "Team" in c else 255))
            starts.setdefault(int(t) if isinstance(t, (int, float)) else 255, []).append((loc, rot, o["name"]))
        elif any(k in c for k in ("FlagSpawner", "DeliveryPoint", "FlagBase", "CTFFlagBase")):
            objectives.append((c, loc, rot, o["name"]))
        elif "SpectatorCamera" in c or c == "CameraActor":
            cams.append((c, loc, rot, o["name"]))
        elif "LineUpZone" in c:
            lineups.append((o, loc, rot))
    for t, lst in sorted(starts.items()):
        cx = [sum(l[0][i] for l in lst) / len(lst) for i in range(3)]
        loc, rot, nm = min(lst, key=lambda l: sum((l[0][i] - cx[i]) ** 2 for i in range(3)))
        tn = {0: "red", 1: "blue"}.get(t, "team%d" % t if t != 255 else "ffa")
        out.append(vp("start_%s" % tn, (loc[0], loc[1], loc[2] + 50.0), (0.0, rot[1], 0.0), "player_start"))
    # free-for-all maps: a few starts spread across the map (farthest-point sampling)
    ffa = starts.get(255, [])
    if len(starts) == 1 and len(ffa) > 1:
        chosen = [out[0]["loc"]]
        for k in range(min(3, len(ffa) - 1)):
            best = max(ffa, key=lambda l: min(sum((l[0][i] - c[i]) ** 2 for i in range(3)) for c in chosen))
            chosen.append([best[0][0], best[0][1], best[0][2] + 50.0])
            out.append(vp("start_ffa_%d" % (k + 2), (best[0][0], best[0][1], best[0][2] + 50.0), (0.0, best[1][1], 0.0), "player_start"))
    region = None
    if a.dump and os.path.exists(a.dump):
        try:
            import bsp_region, source_floor, viewpoint_camera
            _dump = json.load(open(a.dump, encoding="utf-8"))
            if bsp_region._tree(_dump) is not None:
                region = lambda x, y, z: bsp_region.region(_dump, x, y, z, source_floor._pt_in_poly)
        except Exception as ex:
            print("warning: no solid test for the objective cameras (%r)" % (ex,), file=sys.stderr)
    points = []
    if a.floor and os.path.exists(a.floor):
        import csv
        for r in csv.DictReader(open(a.floor, encoding="utf-8"), delimiter="\t"):
            try:
                if r.get("verdict") == "OK": points.append((float(r["x"]), float(r["y"]), float(r["z_pawn_centre"])))
            except (KeyError, ValueError): pass
    for c, loc, rot, nm in objectives[:3]:
        f = fwd((0.0, rot[1], 0.0))
        cam = (loc[0] + f[0] * 450.0, loc[1] + f[1] * 450.0, loc[2] + 260.0)
        cams_ = [(cam, "")]
        try:
            import viewpoint_camera
            cams_ = viewpoint_camera.cameras(loc, rot[1], points, region)
            for cm, note in cams_: print("VIEWPOINT-CHECK%s %s: %s" % (" WARN" if note.startswith("WARN") else "", nm, note.replace("WARN ", "", 1)))
        except ImportError:
            pass
        for k, (cam, note) in enumerate(cams_[:2 if "DeliveryPoint" in c else 1]):
            nm2 = re.sub(r"_C$", "", c) + ("" if k == 0 else "_opposite")
            out.append(vp(nm2, cam, look(cam, (loc[0], loc[1], loc[2] + 60.0)), "objective"))
    for o, loc, rot in lineups[:2]:
        ct = (o.get("props") or {}).get("CameraLocation")
        if isinstance(ct, dict) and isinstance(ct.get("Translation"), dict):
            d = rot_vec(rot, V(ct["Translation"]))
            cam = (loc[0] + d[0], loc[1] + d[1], loc[2] + d[2])
            fw = rot_vec(rot, quat_fwd(ct.get("Rotation") or {"W": 1.0}))
            zt = str((o.get("props") or {}).get("ZoneType", "lineup")).split("::")[-1]
            out.append(vp("lineup_%s" % zt, cam, look(cam, (cam[0] + fw[0], cam[1] + fw[1], cam[2] + fw[2])), "intro_camera"))
    for c, loc, rot, nm in sorted(cams, key=lambda x: x[0] != "UTSpectatorCamera")[:max(0, 9 - len(out))][:3]:
        out.append(vp("camera_%s" % nm, loc, rot, "map_camera"))
    if pts:
        def pct(i, q):
            s = sorted(p[i] for p in pts); return s[min(len(s) - 1, int(q * (len(s) - 1)))]
        lo = [pct(i, 0.03) for i in range(3)]; hi = [pct(i, 0.97) for i in range(3)]
        c = [(lo[i] + hi[i]) / 2.0 for i in range(3)]
        rad = max(hi[0] - lo[0], hi[1] - lo[1], 2000.0) * 0.6
        cam = (c[0] - rad * 0.7071, c[1] - rad * 0.7071, hi[2] + rad)
        out.append(vp("overview", cam, look(cam, c), "overview"))
    mm = re.search(r"utcustomcontent\.com/map/(\d+)", prov.get("source_url") or "")
    doc = {"map": m["name"], "title": m.get("title"), "author": m.get("author"), "gametype": m.get("gametype"),
           "origin": m.get("origin"), "utcc_id": int(mm.group(1)) if mm else None, "source_url": prov.get("source_url"),
           "map_url": "/Game/RecoveredMaps/%s" % m["name"],
           "pak": {"path": a.pak, "engine": a.engine, "platform": a.platform} if a.pak else None,
           "console": "BugItGo x y z pitch yaw roll", "viewpoints": out[:10]}
    # hand-added viewpoints survive a regeneration: any existing viewpoint whose kind this script does not generate
    # (e.g. "interior_light", "manual") is carried over, placed before the overview
    GENERATED = ("player_start", "objective", "intro_camera", "map_camera", "overview")
    try:
        old = json.load(open(a.out)); old = old.get("viewpoints", old) if isinstance(old, dict) else old
        keep = [v for v in old if isinstance(v, dict) and v.get("kind") not in GENERATED and v.get("loc")]
    except Exception:
        keep = []
    if keep:
        names = {v["name"] for v in doc["viewpoints"]}; keep = [v for v in keep if v.get("name") not in names]
        k = next((i for i, v in enumerate(doc["viewpoints"]) if v["kind"] == "overview"), len(doc["viewpoints"]))
        doc["viewpoints"][k:k] = keep
    json.dump(doc, open(a.out, "w"), indent=1)
    print("viewpoints %s: %d (%s)" % (m["name"], len(doc["viewpoints"]), ", ".join(v["name"] for v in doc["viewpoints"])))

if __name__ == "__main__":
    main()
