"""Sweep: sky actors of the SOURCES (Blueprint classes from the class dumps, plain actors from map.json), by the same rule as
bp_templates.is_sky_plan / sky_sources (a name word sky/skybox/nebula/starfield/starsphere/star/space/galaxy in the actor, class, component,
mesh or override-material name, or a mesh component scaled >= SKY_BIG).  Pure python, read-only.
usage: sky_actor_sweep.py <mapsrc-out dir> [Map ...] > JSON  (one row per map with at least one sky actor)"""
import sys, os, json, re, glob, collections
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, os.path.dirname(os.path.dirname(HERE)))
import bp_templates as bt

def base(ref):
    n = (ref or {}).get("ObjectName") if isinstance(ref, dict) else ref
    m = re.match(r"^[^']*'(.*)'$", n or "")
    return (m.group(1) if m else (n or "")).rsplit("/", 1)[-1].rsplit(".", 1)[-1]

def dumps(mdir):
    """the class dumps of a map: bundle/other/*.json, or the same files inside <Map>.mapsrc-bundle.tar.gz (read in memory)"""
    other = os.path.join(mdir, "bundle", "other")
    for fp in glob.glob(os.path.join(other, "*.json")):
        try: yield json.load(open(fp, encoding="utf-8"))
        except Exception: pass
    if not os.path.isdir(other):
        import tarfile
        for tp in glob.glob(os.path.join(mdir, "*.mapsrc-bundle.tar.gz")):
            try:
                with tarfile.open(tp) as t:
                    for mem in t:
                        if mem.isfile() and mem.name.startswith("other/") and mem.name.endswith(".json"):
                            try: yield json.load(t.extractfile(mem))
                            except Exception: pass
            except Exception: pass

def bp_classes(mdir):
    out = {}
    for ex in dumps(mdir):
        g = next((e for e in ex if isinstance(e, dict) and e.get("Type") == "BlueprintGeneratedClass"), None)
        if g is None: continue
        comps = []
        for e in ex:
            if (e.get("Name") or "").endswith("_GEN_VARIABLE"):
                p = e.get("Properties") or {}
                sc = p.get("RelativeScale3D") or {}
                big = max([abs(float(sc.get(k, 1) or 1)) for k in "XYZ"]) if isinstance(sc, dict) and sc else 1.0
                out_c = {"name": e["Name"][:-13], "type": e.get("Type"), "mesh": base(p.get("StaticMesh")) or base(p.get("SkeletalMesh")),
                         "mats": [base(x) for x in (p.get("OverrideMaterials") or [])], "scale": big,
                         "rotates": e.get("Type") == "RotatingMovementComponent"}
                comps.append(out_c)
        out[g["Name"]] = comps
    return out

def main(root, only):
    res = {}
    for m in sorted(only or [d for d in os.listdir(root) if os.path.isdir(os.path.join(root, d, "mapsrc"))]):
        try: mp = json.load(open(os.path.join(root, m, "mapsrc", "map.json"), encoding="utf-8"))
        except Exception: continue
        bpc = bp_classes(os.path.join(root, m))
        rows = []
        for a in mp.get("actors", []):
            cl = (a.get("class") or "").rsplit(".", 1)[-1]
            if "Volume" in cl or cl in bt.SKY_NOT: continue
            if cl in bpc:
                cs = bpc[cl]
                names = [cl, a.get("name")] + [c["name"] for c in cs] + [c["mesh"] for c in cs if c["mesh"]] + [x for c in cs for x in c["mats"]]
                big = any(c["scale"] >= bt.SKY_BIG and c["type"].endswith("MeshComponent") for c in cs)
                if bt.sky_judge(names, big):
                    meshes = [c for c in cs if c["mesh"]]
                    rows.append({"actor": a.get("name"), "class": cl, "kind": "blueprint", "meshes": len(meshes), "rotating": any(c["rotates"] for c in cs),
                                 "big": big, "components": sorted(c["name"] for c in cs if c["mesh"])[:40],
                                 "sk": {"actor": a.get("name"), "class": cl, "bp": True, "meshes": sorted(c["mesh"] for c in meshes), "movers": sum(1 for c in cs if c["rotates"])}})
                continue
            ms, big, mats = [], False, set()
            for s in a.get("sub") or []:
                if (s.get("class") or "").endswith("StaticMeshComponent"):
                    p = s.get("props") or {}
                    mm = (p.get("StaticMesh") or {}).get("$asset", "") if isinstance(p.get("StaticMesh"), dict) else ""
                    if mm: ms.append(mm.rsplit("/", 1)[-1].split(".")[0])
                    for om in p.get("OverrideMaterials") or []:       # the materials the source sets on the sky mesh (the live actor must carry them)
                        oa = om.get("$asset", "") if isinstance(om, dict) else ""
                        if oa: mats.add(oa.split(".")[0])
                    sc = p.get("RelativeScale3D") or {}
                    if isinstance(sc, dict) and sc and max(abs(float(sc.get(k, 1) or 1)) for k in "XYZ") >= bt.SKY_BIG: big = True
            if bt.sky_judge([a.get("name"), cl] + ms, big and bool(ms)) and (ms or not (a.get("class") or "").startswith("/Script/")):
                rows.append({"actor": a.get("name"), "class": cl, "kind": "native/stock", "meshes": len(ms), "rotating": False, "big": big, "components": sorted(ms)[:6],
                             "sk": {"actor": a.get("name"), "class": cl, "bp": False, "meshes": sorted(ms), "movers": 0, "mats": sorted(mats)}})
        if rows: res[m] = rows
    json.dump(res, sys.stdout)
main(sys.argv[1], sys.argv[2:])
