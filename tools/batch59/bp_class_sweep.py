"""Sweep of map-local Blueprint classes (mapsrc-out/<Map>/bundle/other class dumps + mapsrc/map.json actors).
usage: sweep_bp.py <mapsrc-out dir> [Map ...]  -> JSON on stdout.  Pure python, read-only."""
import sys, os, json, re, glob, collections
RISK = re.compile(r"ApplyDamage|ApplyRadialDamage|ApplyPointDamage|TakeDamage|DamageType|Kill|PainVolume|Hurt|Dmg|Suicide|Death", re.I)
def main(root, only):
    out = {}
    for m in sorted(only or [d for d in os.listdir(root) if d.startswith("FR-")]):
        other = os.path.join(root, m, "bundle", "other")
        classes = {}
        for fp in glob.glob(os.path.join(other, "*.json")):
            try: ex = json.load(open(fp, encoding="utf-8"))
            except Exception: continue
            g = next((e for e in ex if isinstance(e, dict) and e.get("Type") == "BlueprintGeneratedClass"), None)
            if g is None: continue
            cdo = next((e for e in ex if e.get("Name") == "Default__" + g["Name"]), None)
            if cdo is None: continue
            mm = re.match(r"^[^']*'(.*)'$", cdo.get("Class") or ""); 
            if not mm: continue
            path = mm.group(1)
            comps = [e.get("Type") for e in ex if (e.get("Name") or "").endswith("_GEN_VARIABLE") or e.get("Outer") == "Default__" + g["Name"]]
            funcs = [e["Name"] for e in ex if e.get("Type") == "Function" and e.get("Outer") == g["Name"]]
            sup = (g.get("SuperStruct") or {}).get("ObjectName", "")
            props = [e["Name"] for e in ex if e.get("Type", "").endswith("Property")]
            classes[g["Name"]] = {"super": sup, "comps": comps, "funcs": funcs, "vars": props, "path": path.split(".")[0].split("Content/")[-1],
                                  "graph": any(f.startswith("ExecuteUbergraph") for f in funcs),
                                  "timeline": bool((g.get("Properties") or {}).get("Timelines"))}
        if not classes: continue
        try: mp = json.load(open(os.path.join(root, m, "mapsrc", "map.json"), encoding="utf-8"))
        except Exception: mp = {"actors": []}
        placed = collections.Counter()
        for a in mp.get("actors", []):
            cl = (a.get("class") or "").rsplit(".", 1)[-1]
            if cl in classes: placed[cl] += 1
        rows = []
        for n, c in sorted(classes.items()):
            cnt = placed.get(n, 0)
            if not cnt: continue
            tags = []
            if any(t == "SkeletalMeshComponent" for t in c["comps"]): tags.append("skeletal")
            if any(t in ("PointLightComponent", "SpotLightComponent") for t in c["comps"]): tags.append("light")
            ev = [f for f in c["funcs"] if f.startswith(("BndEvt__", "ReceiveActorBeginOverlap", "ReceiveHit", "ReceiveTick", "ReceiveActorOnReleased"))]
            hit = [f for f in ev if re.search(r"Overlap|Hit", f)]
            if c["graph"] and (RISK.search(n) or any(RISK.search(v) for v in c["vars"] + c["funcs"])): tags.append("damage-in-graph")
            if re.search(r"UTPainVolume|UTKillZ|PhysicsVolume|PainCausing|UTTrigger|Volume", c["super"]): tags.append("volume-parent:" + c["super"])
            if hit and c["graph"]: tags.append("overlap/hit-graph")
            if c["graph"] and hit and any(re.search(r"AsUT(Character|Player)|UTCharacter", v) for v in c["vars"]): tags.append("player-cast+overlap/hit")
            rows.append({"class": n, "n": cnt, "super": c["super"], "tags": tags, "comps": sorted(set(c["comps"])), "timeline": c["timeline"], "graph": c["graph"]})
        dmg = [n for n, c in classes.items() if re.search(r"DmgType", c["super"])]
        if rows: out[m] = {"classes": len(classes), "placed_classes": rows, "dmgtypes": dmg}
    json.dump(out, sys.stdout)
main(sys.argv[1], sys.argv[2:])
