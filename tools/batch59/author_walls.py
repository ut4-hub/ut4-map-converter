#!/usr/bin/env python3
"""author_walls.py <Map-actors.json> <mapsrc dir>   (pure python, read-only)

One line for the look reviewers: the author's main BSP wall/floor materials by name, share of the BSP polys and colour, to hold next to the
client picture.  A look that passed only means "no grid, no black, no grey"; this line says what the walls were meant to look like.

  AUTHOR-WALLS FR-Process: WallSimpleGray 61% #808080 | FloorSimpleGray 30% #808080 | ...   [grid 2%, no material 0%]

colour: sRGB hex of the material's own colour: for an instance the ColorBG / ColorDetail (or other *Color* / *Tint* / *Base* vector parameters),
for a material the first Constant3Vector / Constant4Vector expression; "tex:<name>" when it only samples a texture (no texture files ship in mapsrc);
"stock" when the material is not an author file (a base-pak material).  Exit 0 always.
"""
import json, os, re, sys, collections

def hexc(c):
    if not isinstance(c, dict): return None
    h = c.get("Hex")
    if h: return "#" + str(h)[:6].upper()
    try: return "#%02X%02X%02X" % tuple(int(round(max(0.0, min(1.0, float(c[k]))) ** (1 / 2.2) * 255)) for k in "RGB")
    except Exception: return None

def colour(path):
    try: j = json.load(open(path))
    except Exception: return "?"
    pr = j.get("properties") or j
    pr = pr.get("Properties", pr) if isinstance(pr, dict) else {}
    cols = []
    for v in pr.get("VectorParameterValues") or []:
        n = str(v.get("ParameterName", "")); h = hexc(v.get("ParameterValue"))
        if h and re.search(r"colou?r|tint|base|detail|bg", n, re.I): cols.append("%s=%s" % (n, h))
    if cols: return " ".join(cols[:3])
    txt = json.dumps(j)
    mm = re.search(r'"Constant"\s*:\s*\{[^{}]*?"R"\s*:\s*([-0-9.e]+)\s*,\s*"G"\s*:\s*([-0-9.e]+)\s*,\s*"B"\s*:\s*([-0-9.e]+)', txt)
    if mm: return hexc({"R": mm.group(1), "G": mm.group(2), "B": mm.group(3)}) or "?"
    t = j.get("textureRefs") or re.findall(r"Texture\w*'([^.']+)'", txt)
    return "tex:" + ",".join(sorted(set(os.path.basename(str(x)) for x in t))[:2]) if t else "?"

def main():
    af, ms = sys.argv[1:3]; m = os.path.basename(af)[:-len("-actors.json")]
    if not os.path.exists(af): print("AUTHOR-WALLS %s: no actors dump (%s)" % (m, os.path.basename(af))); return
    ex = json.load(open(af)); wm = None
    for e in ex:
        if e.get("Type") == "Model" and (e.get("VertexBuffer") or {}).get("Vertices"):
            if wm is None or len(e["VertexBuffer"]["Vertices"]) > len(wm["VertexBuffer"]["Vertices"]): wm = e
    if wm is None: print("AUTHOR-WALLS %s: no BSP in the dump" % m); return
    S = wm["Surfs"]; c = collections.Counter(); tot = 0
    for nd in wm["Nodes"]:
        if nd["NumVertices"] < 3: continue
        tot += 1; i = nd["iSurf"]; mt = S[i].get("Material") if 0 <= i < len(S) else None
        mm = re.search(r"'([^.']+)'$", mt.get("ObjectName", "")) if isinstance(mt, dict) else None
        c[mm.group(1) if mm else None] += 1
    grid = c.pop("WorldGridMaterial", 0); none = c.pop(None, 0); parts = []
    for n, k in c.most_common(4):
        f = os.path.join(ms, "materials", n + ".json")
        parts.append("%s %d%% %s" % (n, round(100.0 * k / max(tot, 1)), colour(f) if os.path.exists(f) else "stock"))
    print("AUTHOR-WALLS %s: %s   [author grid %d%%, no material %d%%]" % (m, " | ".join(parts) or "none", round(100.0 * grid / max(tot, 1)), round(100.0 * none / max(tot, 1))))
main()
