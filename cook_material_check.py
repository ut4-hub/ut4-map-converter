#!/usr/bin/env python3
"""cook_material_check.py <cook log> <Content dir> <map package, e.g. /Game/RecoveredMaps/FR-X>: materials the cook could not compile.

A material that fails to compile at the cook has no shader map; the cooked client logs "Invalid shader map ID caching shaders for '<name>', will
use default material" and draws the grey default material.  Per failing material (the SM5 line of the cook log, with its reasons):
  used in the level = the map's package reaches it within 3 hops (map -> mesh / Blueprint -> material instance -> material) by the package names
  in the .uasset name tables of the source tree;
  our own (outside /Game/RestrictedAssets: MatFix copies, stand-ins) and used  -> FAIL (a converter fault: the repair is in matfix_usage.py)
  stock (under /Game/RestrictedAssets), used                                  -> INFO, "5.9.1 list" (stock content that 5.x cannot compile)
  anything else                                                               -> INFO (loaded by the closure only, e.g. by every game mode)
One line:  COOK-MATERIAL-CHECK OK|INFO|FAIL n failing, k in the level, ...  then one  COOK-MATERIAL <class> <material> <reason> lines (class FAIL|LIST|LOADED).
The reason tells the group: "Missing input texture" / "Found NULL" = a texture the original game did not ship either (probably grey there as well,
not verified); "Sampler type" = fixed by the repair for copies; "Arithmetic" / "must be a primitive type" = a 5.x engine function change.
"""
import sys, re, os
log, C, pkg = sys.argv[1:4]
t = open(log, encoding="utf-8", errors="replace").read().split("\n")
fail = {}
for i, l in enumerate(t):
    m = re.search(r"\[AssetLog\] (?:/ue/UnrealTournament/Content/|\S+?\.pak/\S*?Content/)(\S+?)\.uasset: Failed to compile Material( Instance)?.* for platform SF_VULKAN_SM5", l)
    if not m: continue
    j = i + 1; why = []
    while j < len(t) and t[j].startswith("\t"):
        if "Error on property" not in t[j]: why.append(re.sub(r"\(Node \w+\) ", "", t[j].strip())[:90])
        j += 1
    fail["/Game/" + m.group(1)] = why[0] if why else "?"
_c = {}
def refs(p):
    if p in _c: return _c[p]
    r = set()
    for e in (".uasset", ".umap"):
        try:
            import case_fold; f = case_fold.asset_file(C, p, e)
        except ImportError: f = os.path.join(C, p[len("/Game/"):] + e)
        if os.path.exists(f):
            b = open(f, "rb").read(400000)
            r = {x.decode().split(".")[0].split(":")[0] for x in re.findall(rb"/Game/[\x21-\x7e]+", b)}; r.discard(p); break
    _c[p] = r; return r
known = bool(refs(pkg))      # the map's own package is readable; if not, nothing can be judged and every failing material counts as used
reach = {pkg: 0}; fr = [pkg]
for d in range(1, 4):
    nf = []
    for x in fr:
        for y in refs(x):
            if y not in reach: reach[y] = d; nf.append(y)
    fr = nf
rows = []
for p, why in sorted(fail.items()):
    stock = p.startswith("/Game/RestrictedAssets/")
    used = p in reach or (not known and not stock)
    cls = ("LIST" if stock else "FAIL") if used else "LOADED"
    rows.append((cls, p, why))
nf = sum(1 for r in rows if r[0] == "FAIL"); nl = sum(1 for r in rows if r[0] == "LIST")
print("COOK-MATERIAL-CHECK %s %d failing, %d of them in the level (%d ours: FAIL, %d stock: 5.9.1 list), %d only loaded" % (
    "FAIL" if nf else ("INFO" if rows else "OK"), len(rows), nf + nl, nf, nl, len(rows) - nf - nl))
for cls, p, why in rows:
    if cls != "LOADED": print("COOK-MATERIAL %s %s %s" % (cls, p, why))
