#!/usr/bin/env python3
"""landscape_scan.py <mapsrc-out dir> [Map ...]   (pure python, read-only)

One line per source map that has a Landscape: every Landscape actor's root transform as the landscape leg will
use it (landscape_xform.py) next to what the mapsrc's landscape.json says (ONE rootLoc / rootScale, no rotation),
and which variant of "landscape root transform lost" the map has:
  default-scale  root without RelativeScale3D (= 128,128,256), landscape.json says something else
  rotation       root rotated
  multi          more than one Landscape actor with components
  scale-differs  landscape.json's scale is not the actor's (other than the default case)
  loc-differs    landscape.json's location is not the actor's
  unmatched=n    height grids that belong to no LandscapeComponent of the dump
--points "x,y;x,y" prints, for the named maps, the ground height under each point before / after (needs the bundle).
--nodes   counts the author's path-node points (the QA's "ORIGINAL-WALKABLE oracle" set: UTPathNode components and
          reach-spec JumpStart / JumpEnd, one per 150 uu cell) that have landscape ground between 300 below and 150
          above them, before / after; with --cqa <file> also for that QA status' NODE-FAIL points.
--fixture <file> writes the reduced dump (Landscape actors, their roots and components) + landscape.json (+ the
          height grids under --points) for the unit test.
"""
import os, sys, json, argparse
HERE = os.path.dirname(os.path.abspath(__file__))
for p in (HERE, os.path.dirname(os.path.dirname(HERE))):
    if p not in sys.path: sys.path.insert(0, p)
import mapsrc, landscape_xform as lx

def load(root, name, heights=False):
    S = os.path.join(root, name, "mapsrc"); B = os.path.join(root, name, "bundle")
    land = mapsrc.load_src(os.path.join(S, "landscape.json"))
    comps = land.get("components") or []
    if not comps:
        return None
    m, bk = mapsrc.load_buckets(S, B)
    ex = mapsrc.rebuild_exports(bk, m["package"], m.get("$order"))
    if heights:
        for c in comps:
            c["heights"] = mapsrc.read_png16(os.path.join(B, c["file"]))
    return land, comps, ex

def variants(land, comps, actors, unmatched):
    v = []
    live = [a for a in actors if a["comps"]]
    rl = land.get("rootLoc") or [0, 0, 0]; rs = land.get("rootScale") or [100, 100, 100]
    if any(a["scale_defaulted"] and tuple(rs) != lx.DEFAULT_SCALE for a in live): v.append("default-scale")
    if any(max(abs(x) for x in a["rot"]) > 1e-4 for a in live): v.append("rotation")
    if len(live) > 1: v.append("multi")
    if any((not a["scale_defaulted"]) and max(abs(a["xf"][2][i] - rs[i]) for i in range(3)) > 1e-3 for a in live): v.append("scale-differs")
    if any(max(abs(a["xf"][0][i] - rl[i]) for i in range(3)) > 1e-2 for a in live): v.append("loc-differs")
    if unmatched: v.append("unmatched=%d" % len(unmatched))
    return v

def main():
    ap = argparse.ArgumentParser(); ap.add_argument("root"); ap.add_argument("maps", nargs="*"); ap.add_argument("--points", default=""); ap.add_argument("--nodes", action="store_true"); ap.add_argument("--cqa", default=""); ap.add_argument("--fixture", default="")
    a = ap.parse_args()
    names = a.maps or sorted(d for d in os.listdir(a.root) if os.path.exists(os.path.join(a.root, d, "mapsrc", "landscape.json")) or os.path.exists(os.path.join(a.root, d, "mapsrc", "landscape.json.gz")))
    pts = [tuple(float(x) for x in p.split(",")) for p in a.points.split(";") if p.strip()]
    bad = 0
    for name in names:
        try:
            r = load(a.root, name, heights=bool(pts) or a.nodes)
        except Exception as ex:
            print("%s\tERROR %r" % (name, ex)); bad += 1; continue
        if r is None:
            continue
        land, comps, ex = r
        actors = lx.landscape_actors(ex)
        placed, unmatched = lx.assign(comps, actors)
        v = variants(land, comps, actors, unmatched)
        if v: bad += 1
        print("%s\tcomps=%d actors=%d\t%s\tjson rootLoc=%s rootScale=%s" % (name, len(comps), len([x for x in actors if x["comps"]]), ",".join(v) or "same", land.get("rootLoc"), land.get("rootScale")))
        for ai, act in enumerate(actors):
            mine = [(c, placed[i][1]) for i, c in enumerate(comps) if placed[i] and placed[i][0] == ai]
            if not mine and not act["comps"]:
                continue
            t, q, s = act["xf"]
            lo = [1e30] * 3; hi = [-1e30] * 3; olo = [1e30] * 3; ohi = [-1e30] * 3
            for c, e in mine:
                hs = c.get("heights")
                b0, b1 = lx.comp_bounds(act["xf"], e, hs)
                hmin = min(min(r) for r in hs) if hs else lx.MID; hmax = max(max(r) for r in hs) if hs else lx.MID
                op = [lx.old_point(land.get("rootLoc"), land.get("rootScale"), c["bx"] + dx, c["by"] + dy, h) for dx in (0, c["size"]) for dy in (0, c["size"]) for h in (hmin, hmax)]
                for i in range(3):
                    lo[i] = min(lo[i], b0[i]); hi[i] = max(hi[i], b1[i])
                    olo[i] = min(olo[i], min(p[i] for p in op)); ohi[i] = max(ohi[i], max(p[i] for p in op))
            f = lambda x: "(%s)" % ",".join("%.0f" % y for y in x)
            print("  %s comps=%d (dump %d) loc=%s rot(p,y,r)=%s scale=%s%s  world %s..%s  was %s..%s" % (
                act["name"], len(mine), len(act["comps"]), f(t), "(%s)" % ",".join("%.4g" % y for y in act["rot"]), f(s),
                " [class default]" if act["scale_defaulted"] else "", f(lo), f(hi), f(olo), f(ohi)))
        for (px, py) in pts:
            new = []; old = []
            for i, c in enumerate(comps):
                if placed[i]:
                    z = lx.height_at(actors[placed[i][0]]["xf"], placed[i][1], c["heights"], px, py)
                    if z is not None: new.append("%.0f(%s)" % (z, actors[placed[i][0]]["name"]))
                oxf = (tuple(land["rootLoc"]), (0.0, 0.0, 0.0, 1.0), tuple(land["rootScale"]))
                z = lx.height_at(oxf, {"size": c["size"], "rel": (c["bx"], c["by"], 0.0)}, c["heights"], px, py)
                if z is not None: old.append("%.0f" % z)
            print("  point (%.0f,%.0f): ground before=%s after=%s" % (px, py, ",".join(old) or "NONE", ",".join(new) or "NONE"))
        def ground(px, py):
            new = []; old = []
            oxf = (tuple(land["rootLoc"]), (0.0, 0.0, 0.0, 1.0), tuple(land["rootScale"]))
            for i, c in enumerate(comps):
                if placed[i]:
                    z = lx.height_at(actors[placed[i][0]]["xf"], placed[i][1], c["heights"], px, py)
                    if z is not None: new.append(z)
                z = lx.height_at(oxf, {"size": c["size"], "rel": (c["bx"], c["by"], 0.0)}, c["heights"], px, py)
                if z is not None: old.append(z)
            return old, new
        if a.nodes:
            node_names = set(e.get("Name") for e in ex if e.get("Type") == "UTPathNode")
            npts = []; seen = set(); seen_cell = set()
            for e in ex:
                if e.get("Outer") in node_names and "Component" in str(e.get("Type", "")):
                    pp = (e.get("Properties") or {}).get("RelativeLocation")
                    if isinstance(pp, dict): npts.append((e.get("Outer"), pp.get("X", 0.0), pp.get("Y", 0.0), pp.get("Z", 0.0)))
            for e in ex:
                if e.get("Outer") in node_names and str(e.get("Type", "")).startswith("UTReachSpec"):
                    p = e.get("Properties") or {}
                    for key in ("JumpStart", "JumpEnd"):
                        v = p.get(key)
                        if isinstance(v, dict) and "X" in v:
                            cell = (int(v["X"] // 150), int(v["Y"] // 150), int(v["Z"] // 150))
                            if cell in seen_cell: continue
                            seen_cell.add(cell); npts.append(("%s.%s" % (e["Outer"], key), v["X"], v["Y"], v["Z"]))
            tot = ob = oa = 0
            for nm, x, y, z in npts:
                if nm in seen: continue
                seen.add(nm); tot += 1
                o, n = ground(x, y)
                ob += any(z - 300 <= g <= z + 150 for g in o); oa += any(z - 300 <= g <= z + 150 for g in n)
            print("  author node points=%d with landscape ground in [-300,+150]: before=%d after=%d" % (tot, ob, oa))
            if a.cqa and os.path.exists(a.cqa):
                import re
                f = [tuple(float(g) for g in mo.groups()) for mo in (re.search(r"NODE-FAIL.*?\((-?\d+),\s*(-?\d+),\s*(-?\d+)\)", l) for l in open(a.cqa, errors="ignore")) if mo]
                fb = fa = 0; left = []
                for x, y, z in f:
                    o, n = ground(x, y)
                    fb += any(z - 300 <= g <= z + 150 for g in o); k = any(z - 300 <= g <= z + 150 for g in n); fa += k
                    if not k: left.append("(%.0f,%.0f,%.0f)%s" % (x, y, z, "" if not n else " ground %s" % ",".join("%.0f" % g for g in n)))
                print("  QA NODE-FAIL points listed=%d with landscape ground in the window: before=%d after=%d; still without: %s" % (len(f), fb, fa, " ".join(left[:12]) or "none"))
        if a.fixture:
            keep = set(x["name"] for x in actors)
            red = []
            for e in ex:
                if e.get("Type") in lx.ACTOR_TYPES and e.get("Outer") == "PersistentLevel":
                    red.append({"Type": e["Type"], "Name": e["Name"], "Outer": e["Outer"], "Properties": {"RootComponent": (e.get("Properties") or {}).get("RootComponent")}})
                elif e.get("Outer") in keep and e.get("Type") in ("SceneComponent", "LandscapeComponent"):
                    pr = e.get("Properties") or {}
                    red.append({"Type": e["Type"], "Name": e["Name"], "Outer": e["Outer"], "Properties": {k: pr[k] for k in ("RelativeLocation", "RelativeRotation", "RelativeScale3D", "AttachParent", "SectionBaseX", "SectionBaseY", "ComponentSizeQuads", "HeightmapTexture") if k in pr}})
            need = set()
            for (px, py) in pts:
                for i, c in enumerate(comps):
                    if placed[i] and lx.height_at(actors[placed[i][0]]["xf"], placed[i][1], c["heights"], px, py) is not None: need.add(i)
            lc = []
            for i, c in enumerate(comps):
                d = {k: v for k, v in c.items() if k in ("bx", "by", "size", "tex")}
                if i in need: d["heights"] = c["heights"]
                elif "heights" in c: d["hmin"] = min(min(r) for r in c["heights"]); d["hmax"] = max(max(r) for r in c["heights"])
                lc.append(d)
            json.dump({"map": name, "exports": red, "landheights": {"rootLoc": land.get("rootLoc"), "rootScale": land.get("rootScale"), "comps": lc}}, open(a.fixture, "w"), separators=(",", ":"))
    return 1 if bad else 0

if __name__ == "__main__":
    sys.exit(main())
