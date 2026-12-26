#!/usr/bin/env python3
"""Stock-material ERA-DIVERGENCE detector for the UT4 map-reconstruction batch.

Problem class (found on FR-Horus_WIP03, generic to every 4.15-era community
map): a map's material import resolves BY PATH against the modern content tree,
but Epic REPURPOSED some stock assets after the map's era (e.g. the whole
ShellResources "Ancient" family was retextured with T_Metal_01_D_repurposed /
whitebox greys for the later sci-fi shell).  The import "resolves", the leg
reports success, and the map renders the WRONG material (grey metal where the
author saw tan sandstone brick).  This is NOT the custom-graph ceiling: the
ORIGINAL cooked MIs and their real textures ship in the archived 4.15 client
base pak and are fully recoverable.

This driver:
  1. collects every stock /Game material the map references on surfaces
     (BSP Surfs[].Material + StaticMeshComponent OverrideMaterials) that
     EXISTS in the editor content tree (missing ones are the recover leg's job);
  2. dumper-recovers each from the 4.15 base pak (MAPPORT_BASE415_DIR),
     walking the MI Parent chain until textures are found;
  3. declares a material DIVERGED when the ORIGINAL texture set and the TREE
     asset's texture set (parent-chain strings scan) share NOTHING;
  4. recovers the original albedo/normal textures and writes <out>.json for
     matfix_apply.py (editor leg) to build /Game/RecoveredMaps/MatFix
     substitutes and repoint the map.

usage: stock_matfix.py <actors.json> <tree_content_dir> <base415_dir>
                       <dumper_dir> <recover_out_dir> <matfix_out.json>
env:   ZLIBNG_PATH (for the dumper), MAPPORT_MATFIX_EXTRA (colon-sep extra
       /Game material pkgs to consider, optional)
"""
import json, os, re, subprocess, sys

ACTORS, TREE, BASEDIR, DUMPER, RDIR, OUTJSON = sys.argv[1:7]
ZLIB = os.environ.get(
    "ZLIBNG_PATH",
    "/nix/store/00xpncfcvafhr6vx9q05hkhazm70zw5g-zlib-ng-2.2.5/lib/libz-ng.so")
os.makedirs(RDIR, exist_ok=True)

GAME_RE = re.compile(rb"/Game/[A-Za-z0-9_/\-.]+")

def log(s):
    print("MATFIX: %s" % s, flush=True)

def tree_file(pkg):
    try:
        import case_fold; return case_fold.asset_file(TREE, pkg)       # the folder spelling that exists in the tree (Maps/p4v vs Maps/P4V)
    except ImportError: return os.path.join(TREE, pkg[len("/Game/"):] + ".uasset")

def dumper_recover(pkgs):
    """Run the CUE4Parse dumper 'recover' mode against the 4.15 base pak."""
    if not pkgs:
        return
    # the archived UT4 client base pak is FINAL-build serialization (4.16+),
    # NOT 4.15 like community map paks: GAME_UE4_15 fails with "Invalid bool value"
    egame = os.environ.get("MAPPORT_BASE415_EGAME", "GAME_UE4_16")
    cmd = ("DOTNET_ROLL_FORWARD=Major UE_EGAME=%s ZLIBNG_PATH='%s' dotnet run -c Release "
           "--no-build recover '%s' '%s' %s"
           % (egame, ZLIB, BASEDIR, RDIR, " ".join("'%s'" % p for p in pkgs)))
    log("dumper recover: %d pkgs" % len(pkgs))
    r = subprocess.run(["nix-shell", "-p", "dotnet-sdk_9", "--run", cmd],
                       cwd=DUMPER, capture_output=True, text=True)
    for ln in (r.stderr or "").splitlines():
        if any(k in ln for k in ("NOT-IN-PAK", "LOAD-FAIL", "EXPORT-FAIL",
                                 "material ", "texture ")):
            log("  " + ln.strip())
    if r.returncode != 0:
        log("  WARN dumper rc=%d" % r.returncode)

def mat_json(name):
    p = os.path.join(RDIR, "materials", name + ".json")
    if os.path.exists(p):
        try:
            return json.load(open(p))
        except Exception:
            return None
    return None

def pkg_of(ref):
    """'/Game/x/y.y' or objectpath -> /Game package path."""
    if not ref:
        return None
    s = str(ref)
    m = re.search(r"(/Game/[A-Za-z0-9_/\-.]+)", s)
    if not m:
        return None
    return m.group(1).split(".")[0]

TEXISH = re.compile(r"(^T_|/Textures?/|_D$|_N$|_albedo|_normal|_Base_Color|"
                    r"_BaseColor|_diffuse|_Diffuse|_mask|_Mask)", re.I)
MATISH = re.compile(r"(/Materials?/|/M_[^/]+$|/Mat_[^/]+$|_MASTER$|_Master$|_Inst$)")

def analyze(j):
    """recovered material JSON -> (texparams{name:pkg}, texset, tint, parent)"""
    texparams, texset, tint, parent = {}, set(), None, None
    props = ((j or {}).get("properties") or {}).get("Properties") or {}
    for tp in props.get("TextureParameterValues") or []:
        pkg = pkg_of(((tp.get("ParameterValue") or {}).get("ObjectPath")))
        if pkg:
            texparams[str(tp.get("ParameterName", ""))] = pkg
            texset.add(pkg)
    for r in (j or {}).get("textureRefs") or []:
        pkg = pkg_of(r)
        if pkg:
            texset.add(pkg)
    for vp in props.get("VectorParameterValues") or []:
        nm = str(vp.get("ParameterName", "")).lower()
        if nm in ("tint", "color", "basecolortint", "colortint", "base color"):
            v = vp.get("ParameterValue") or {}
            tint = [float(v.get("R", 1)), float(v.get("G", 1)),
                    float(v.get("B", 1))]
    parent = pkg_of((props.get("Parent") or {}).get("ObjectPath"))
    return texparams, texset, tint, parent

def tree_texture_set(pkg, depth=0, seen=None):
    """All texture-ish /Game paths reachable from the TREE asset via its
    material-ish references (uasset import-table strings scan, depth<=3)."""
    if seen is None:
        seen = set()
    if pkg in seen or depth > 3:
        return set()
    seen.add(pkg)
    f = tree_file(pkg)
    out = set()
    if not os.path.exists(f):
        return out
    try:
        blob = open(f, "rb").read()
    except Exception:
        return out
    for m in GAME_RE.finditer(blob):
        p = m.group(0).decode("utf-8", "replace").split(".")[0]
        if p == pkg:
            continue
        if TEXISH.search(p):
            out.add(p)
        elif MATISH.search(p) and os.path.exists(tree_file(p)):
            out |= tree_texture_set(p, depth + 1, seen)
    return out

def classify(texparams, texset):
    """pick (albedo_pkg, normal_pkg) from the original's textures."""
    albedo = normal = None
    for name, pkg in texparams.items():
        n = name.lower()
        if albedo is None and any(k in n for k in
                                  ("diffuse", "albedo", "basecolor", "base color", "color", "_d")):
            if "normal" not in n:
                albedo = pkg
        if normal is None and "normal" in n:
            normal = pkg
    def nm(p):
        return p.rsplit("/", 1)[-1].lower()
    for p in sorted(texset):
        n = nm(p)
        if normal is None and (n.endswith("_n") or "normal" in n):
            normal = p
        if albedo is None and (n.endswith("_d") or "albedo" in n or
                               "base_color" in n or "basecolor" in n or
                               "diffuse" in n):
            albedo = p
    if albedo is None:  # any non-normal/mask color texture
        for p in sorted(texset):
            n = nm(p)
            if not any(k in n for k in ("_n", "normal", "mask", "rough",
                                        "height", "_ao", "metal")):
                albedo = p
                break
    return albedo, normal

# ---- 1. candidate stock materials from the dump -----------------------------
d = json.load(open(ACTORS))
cands = set()
def collect(o):
    if isinstance(o, dict):
        on, op = o.get("ObjectName", ""), o.get("ObjectPath", "")
        if isinstance(on, str) and isinstance(op, str) and \
           ("Material" in on and "Dynamic" not in on) and op.startswith("/Game/"):
            cands.add(op.split(".")[0])
        for v in o.values():
            collect(v)
    elif isinstance(o, list):
        for v in o:
            collect(v)
for e in d:
    if not isinstance(e, dict):
        continue
    t = e.get("Type", "")
    p = e.get("Properties") or {}
    if t == "Model":
        for s in e.get("Surfs") or []:
            collect(s.get("Material"))
    elif t == "StaticMeshComponent":
        collect(p.get("OverrideMaterials"))
for x in (os.environ.get("MAPPORT_MATFIX_EXTRA", "") or "").split(":"):
    if x.startswith("/Game/"):
        cands.add(x)
in_tree = sorted(c for c in cands if os.path.exists(tree_file(c)))
log("stock material candidates=%d (in tree=%d)" % (len(cands), len(in_tree)))

# ---- 2. recover originals (walk parents until textures found) ---------------
dumper_recover(in_tree)
orig = {}
for c in in_tree:
    j = mat_json(c.rsplit("/", 1)[-1])
    if j is None:
        log("no original recovered for %s (not in 4.15 base pak)" % c)
        continue
    texparams, texset, tint, parent = analyze(j)
    depth = 0
    while not texset and parent and depth < 3:
        pj = mat_json(parent.rsplit("/", 1)[-1])
        if pj is None:
            dumper_recover([parent])
            pj = mat_json(parent.rsplit("/", 1)[-1])
        if pj is None:
            break
        tp2, ts2, tint2, parent = analyze(pj)
        texparams = texparams or tp2
        texset |= ts2
        tint = tint or tint2
        depth += 1
    orig[c] = (texparams, texset, tint)

# ---- 3. divergence check ----------------------------------------------------
fixes = {}
tex_needed = set()
for c, (texparams, texset, tint) in sorted(orig.items()):
    if not texset:
        log("SKIP %s: original textures unrecoverable (graph-only)" % c)
        continue
    tset = tree_texture_set(c)
    shared = texset & tset
    if shared:
        log("OK   %s: tree shares %d/%d original textures (faithful)"
            % (c, len(shared), len(texset)))
        continue
    albedo, normal = classify(texparams, texset)
    if not albedo:
        log("SKIP %s: diverged but no classifiable albedo" % c)
        continue
    log("DIVERGED %s -> albedo=%s normal=%s tint=%s (tree had: %s)"
        % (c, albedo, normal, tint, sorted(tset)[:3]))
    fixes[c] = {"name": c.rsplit("/", 1)[-1], "albedo_pkg": albedo,
                "normal_pkg": normal, "tint": tint}
    tex_needed.add(albedo)
    if normal:
        tex_needed.add(normal)

# ---- 4. recover the original textures ---------------------------------------
missing_tex = [t for t in sorted(tex_needed) if not os.path.exists(
    os.path.join(RDIR, "textures", t.rsplit("/", 1)[-1] + ".png"))]
dumper_recover(missing_tex)
for c in list(fixes):
    e = fixes[c]
    def png(pkg):
        if not pkg:
            return None
        p = os.path.join(RDIR, "textures", pkg.rsplit("/", 1)[-1] + ".png")
        return p if os.path.exists(p) else None
    e["albedo_png"] = png(e["albedo_pkg"])
    e["normal_png"] = png(e["normal_pkg"])
    if not e["albedo_png"]:
        log("DROP %s: albedo texture %s did not recover" % (c, e["albedo_pkg"]))
        del fixes[c]

json.dump(fixes, open(OUTJSON, "w"), indent=1)
log("wrote %s: %d diverged stock materials" % (OUTJSON, len(fixes)))
