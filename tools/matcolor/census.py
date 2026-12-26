#!/usr/bin/env python3
"""Offline census of author materials without a colour source (what matcolor.decide says about every rebuilt Material).
usage: census.py --mapsrc DIR --stock stock_index.jsonl --stockpaths paths.txt [--areas areas.jsonl] [--out rows.tsv]
DIR holds <Map>/mapsrc/materials/*.json and <Map>/bundle/textures/*.meta.json (mapsrc-out of a host, or a copy of those parts).
A Material is "rebuilt by the leg" when its package is not in the content tree (stockpaths)."""
import os, sys, json, glob, re, argparse, collections
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
import matcolor

def load_stock(path):
    tcs, mats = {}, {}
    for l in open(path):
        r = json.loads(l)
        if r.get("class") == "Texture": tcs[r["pkg"]] = (r.get("tc") or [None])[0]
        elif r.get("class") == "Material": mats[r["pkg"]] = r
    return tcs, mats

def game_path(op):
    op = str(op or "").split(".")[0]
    for pre, to in (("UnrealTournament/Content/", "/Game/"), ("/UnrealTournament/Content/", "/Game/")):
        if op.startswith(pre): return to + op[len(pre):]
    return op

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--mapsrc", required=True); ap.add_argument("--stock", required=True)
    ap.add_argument("--stockpaths", required=True, help="every package path of the content tree, one per line (/Game/...)"); ap.add_argument("--areas"); ap.add_argument("--out")
    ap.add_argument("--prefix", default="FR-")
    a = ap.parse_args()
    stock_tc, stock_mat = load_stock(a.stock)
    tree = set(l.strip() for l in open(a.stockpaths))
    area = {}
    if a.areas:
        for l in open(a.areas):
            r = json.loads(l); area[r["map"]] = r["mats"]
    rows = []; unconfirmed = 0; maps = sorted(d for d in os.listdir(a.mapsrc) if d.startswith(a.prefix))
    for mp in maps:
        bund = {}
        for f in glob.glob(os.path.join(a.mapsrc, mp, "bundle", "textures", "*.meta.json")):
            j = json.load(open(f)); bund[j["target"]] = j.get("compression")
        tcf = lambda p: bund.get(p) or stock_tc.get(p)
        js = {}
        for f in glob.glob(os.path.join(a.mapsrc, mp, "mapsrc", "materials", "*.json")):
            j = json.load(open(f)); js[j.get("target")] = j
        children = collections.defaultdict(list)
        for t, j in js.items():
            if j.get("type") == "MaterialInstanceConstant":
                par = game_path(((j.get("properties") or {}).get("Properties") or {}).get("Parent", {}).get("ObjectPath"))
                children[par].append(t)
        def roll(t, seen=()):
            tot = [0, 0.0]; mm = area.get(mp, {}).get(t, [0, 0.0]); tot[0] += mm[0]; tot[1] += mm[1]
            for c in children.get(t, []):
                if c in seen: continue
                r = roll(c, seen + (t,)); tot[0] += r[0]; tot[1] += r[1]
            return tot
        for t, j in js.items():
            if j.get("type") != "Material": continue
            if t in tree: continue                        # in the content tree already: kept, not rebuilt by the leg
            props = (j.get("properties") or {}).get("Properties") or {}
            kind = matcolor_kind(props)
            refs = [str(r).split(".")[0] for r in j.get("textureRefs") or []]
            tcs = {r: tcf(r) for r in refs}
            d = matcolor.decide(j, tcs)          # the leg's own twin table (matcolor_stock.py)
            old_base, _ = matcolor.classify_textures_old(refs)
            pl, ar = roll(t)
            typed_base = typed_texture(refs, t) if kind != "pbr" else None
            rows.append(dict(map=mp, target=t, name=j["name"], kind=kind, old_base=old_base, old_role=matcolor.texture_role(old_base, tcs.get(old_base)) if old_base else "", action=d["action"], typed_base=typed_base, typed_role=matcolor.texture_role(typed_base, tcs.get(typed_base)) if typed_base else "", new_base=d["base"], twin=d["twin"], vec=d["colors"], why=d["why"], placements=pl, area=round(ar, 1)))
    if a.out:
        with open(a.out, "w") as f:
            keys = list(rows[0].keys()); f.write("\t".join(keys) + "\n")
            for r in rows: f.write("\t".join(str(r[k]) for k in keys) + "\n")
    summary(rows, unconfirmed)

def typed_texture(refs, target):
    """import_recovered.typed_texture without the exists() test"""
    own_dir = target.rsplit("/", 1)[0].lower(); cands = []
    for r in refs or []:
        pkg = str(r).split(".")[0]; n = pkg.rsplit("/", 1)[-1].lower()
        if "normal" in n or n.endswith("_n") or n.endswith("_nrm"): continue
        helper = any(k in n for k in ("noise", "mask", "gradient", "rough", "metal", "_ao", "occlusion", "height", "distort", "flow"))
        own = pkg.rsplit("/", 1)[0].lower() == own_dir
        cands.append((0 if own and not helper else 1 if not helper else 2 if own else 3, len(cands), pkg))
    cands = sorted(cands)
    return cands[0][2] if cands and cands[0][0] < 3 else None

def matcolor_kind(props):
    bm = str(props.get("BlendMode", "")).split("::")[-1]
    if "Unlit" in str(props.get("ShadingModel", "")): return "unlit"
    return {"BLEND_Masked": "masked", "BLEND_Additive": "additive", "BLEND_Translucent": "translucent", "BLEND_Modulate": "translucent", "BLEND_AlphaComposite": "translucent"}.get(bm, "pbr")

def summary(rows, unconfirmed):
    pbr = [r for r in rows if r["kind"] == "pbr"]
    print("rebuilt Materials considered: %d (opaque lit: %d, other kinds: %d)" % (len(rows), len(pbr), len(rows) - len(pbr)))
    c = collections.Counter(r["action"] for r in pbr); print("opaque lit by decision:", dict(c))
    for act in ("REBASE", "TWIN", "TINT"):
        sel = [r for r in pbr if r["action"] == act]
        print("%s: %d materials in %d maps, %d placements, %.0f m2 (as placed, scaled)" % (act, len(sel), len({r["map"] for r in sel}), sum(r["placements"] for r in sel), sum(r["area"] for r in sel)))
    print("by old chosen base role (opaque lit, decision != KEEP):", dict(collections.Counter((r["old_role"] or "none") for r in pbr if r["action"] != "KEEP")))
    # kept without colour source
    ks = [r for r in pbr if r["action"] == "KEEP" and not r["new_base"]]
    print("KEEP without base texture (sandstone default or normal-only; no colour parameters known): %d in %d maps" % (len(ks), len({r['map'] for r in ks})))

if __name__ == "__main__":
    main()
