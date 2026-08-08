#!/usr/bin/env python3
# completeness.py <MAP> <recovered_dir> <workdir>
# Proves, per map, TWO things and writes <workdir>/<MAP>-completeness.json:
#  (1) RECONSTRUCTION PARITY  O >= C  (output superset of cooked): from the
#      self-audit accounting (mappak_assets + base_refs dispositions).  Every
#      cooked package must be accounted (in the recovered bundle OR resolvable
#      from the base UT4 pak).  MISSING = C\O must be empty.
#  (2) PACKAGING CLOSURE COMPLETENESS: every /Game/RecoveredMaps/** member the
#      umap depends on (leg-14 <MAP>-closure.txt) must be present as a file in
#      the bundle.  Builds an allowlist "shiplist" = exactly those closure
#      members + the umap + map-owned SM_* + audit sidecars (excludes stale
#      cross-map CollFix/MatFix and .umap.prev* backups).
import json, os, sys

MAP, REC, W = sys.argv[1], sys.argv[2], sys.argv[3]

def loadj(*paths):
    for p in paths:
        try:
            return json.load(open(p))
        except Exception:
            continue
    return {}

acc = loadj(os.path.join(REC, "%s-accounting.json" % MAP), os.path.join(W, "%s-accounting.json" % MAP))
sa  = loadj(os.path.join(REC, "%s-selfaudit.json" % MAP),  os.path.join(W, "%s-selfaudit.json" % MAP))

# ---------- (1) reconstruction parity, package level ----------
ACCOUNTED = {"resolves-from-tree", "reconstructed-map", "builtdata-skip",
             "in-shipped-base", "shipped-via-closure"}
cooked_items = 0
accounted = 0
missing = []                       # (pkg, disposition) not resolvable in O
for sec in ("mappak_assets", "base_refs"):
    det = (acc.get(sec) or {}).get("detail", {})
    if isinstance(det, dict):
        for pkg, info in det.items():
            disp = info.get("disposition") if isinstance(info, dict) else info
            cooked_items += 1
            if disp in ACCOUNTED:
                accounted += 1
            else:
                missing.append((pkg, disp))
hard_flags = acc.get("hard_flags", []) or []
soft_flags = acc.get("soft_flags", []) or []

# shippability soft-flags = /Game/maps assets that resolve in-tree but the cooker
# refuses the path and no relocated copy exists -> they WON'T be in the shipped
# output -> count as a (recoverable) parity miss.
ship_misses = [s for s in soft_flags if s.lower().startswith("shippability")]
# categorize the remaining known-gaps
bp_logic_gaps  = [s for s in soft_flags if s.startswith("known-gap[gameplay]") or "bp:" in s.lower()]
cosmetic_gaps  = [s for s in soft_flags if s.startswith("known-gap[cosmetic]")]

parity_missing = ["%s [%s]" % (p, d) for p, d in missing] \
                 + ["HARD:%s" % h for h in hard_flags] \
                 + ship_misses
missing_count = len(parity_missing)

# fidelity: unresolved (approximate-rendered) material refs
unres_p = os.path.join(REC, "unresolved-refs.txt")
if not os.path.exists(unres_p):
    unres_p = os.path.join(W, "%s.unresolved" % MAP)
unresolved = []
if os.path.exists(unres_p):
    unresolved = [l.strip() for l in open(unres_p) if l.strip() and not l.startswith("#")]

# collision residual (soft gate): parse the QA-COLLISION verdict line
import re
cqa_p = os.path.join(W, "%s_cqa.txt" % MAP)
cqa_verdict = "NA"
cqa = {"reach_fail": "NA", "nodes_nofloor": "NA", "stairs_fail": "NA",
       "grid_passthrough": "NA", "grid_hover": "NA"}
if os.path.exists(cqa_p):
    txt = open(cqa_p).read()
    mv = re.search(r"QA-COLLISION:\s*([A-Za-z]+)", txt)
    if mv:
        cqa_verdict = mv.group(1)
    for k in cqa:
        mk = re.search(r"\b%s=([^\s]+)" % k, txt)
        if mk:
            cqa[k] = mk.group(1)
collision_clean = (cqa_verdict == "PASS")

# nav completeness (soft gate): navstatus written by convert_map.sh leg 13.
# Absent => the map predates the nav-status marker AND passed the old hard nav
# gate => nav complete.
nav_p = os.path.join(W, "%s_navstatus.txt" % MAP)
nav_complete = True
if os.path.exists(nav_p):
    nav_complete = (open(nav_p).read().strip() == "nav_complete")

# ---------- (2) packaging closure completeness ----------
closure_p = os.path.join(W, "%s-closure.txt" % MAP)
rec_members = []
if os.path.exists(closure_p):
    for l in open(closure_p):
        l = l.strip()
        if l.startswith("/Game/RecoveredMaps/"):
            rec_members.append(l)

def member_to_relfile(m):
    rel = m[len("/Game/RecoveredMaps/"):]
    if rel.lower() == MAP.lower():
        return "%s.umap" % MAP
    return rel + ".uasset"

def find_in_bundle(relfile):
    full = os.path.join(REC, relfile)
    if os.path.exists(full):
        return relfile
    d, b = os.path.dirname(full), os.path.basename(full).lower()
    if os.path.isdir(d):
        for x in os.listdir(d):
            if x.lower() == b:
                return os.path.join(os.path.dirname(relfile), x)
    return None

closure_present, closure_absent, shiplist = [], [], set()
for m in rec_members:
    rel = member_to_relfile(m)
    got = find_in_bundle(rel)
    if got:
        closure_present.append(got); shiplist.add(got)
    else:
        closure_absent.append(rel)
closure_complete = (len(closure_absent) == 0)

# safety net + sidecars: always ship the umap, every map-owned SM_* mesh, and the
# provenance/audit files (so each bundle self-proves).
mapbase = MAP.replace("-", "_")
for x in sorted(os.listdir(REC)):
    full = os.path.join(REC, x)
    if not os.path.isfile(full):
        continue
    if x == "%s.umap" % MAP:
        shiplist.add(x)
    elif x.startswith("SM_%s_" % mapbase) and x.endswith(".uasset"):
        shiplist.add(x)
    elif x in ("deps.json", "unresolved-refs.txt", "provenance.json", "SHA256SUMS",
               "%s-accounting.json" % MAP, "%s-selfaudit.json" % MAP, "%s-selfaudit.txt" % MAP):
        shiplist.add(x)

audit_clean = (sa.get("verdict") == "PASS")   # pure pass, no PASS-WITH-GAPS/FAIL

# player-ready = a human+bot can play it: collision-clean AND a complete navmesh.
player_ready = collision_clean and nav_complete

def classify():
    # GAPS-RECOVERABLE: any stored map with a fixable gap -- nav-incomplete
    # (bots can't path), collision residual, package/shippability miss,
    # fidelity-unresolved material, cosmetic actor skip, or a non-clean audit.
    if (not nav_complete) or (not collision_clean) or missing_count > 0 or unresolved or cosmetic_gaps or not audit_clean:
        return "GAPS-RECOVERABLE"
    if bp_logic_gaps:
        return "GAPS-IRRECOVERABLE"        # only cooked-BP event-graphs stripped
    return "FAITHFUL"

rec = {
    "map": MAP,
    "verdict": sa.get("verdict"),
    "class": classify(),
    "player_ready": player_ready,
    "nav_complete": nav_complete,
    "cooked_items": cooked_items,
    "accounted": accounted,
    "missing_count": missing_count,
    "missing": parity_missing,
    "collision_verdict": cqa_verdict,
    "collision": cqa,
    "bp_logic_gaps": bp_logic_gaps,
    "cosmetic_gaps": cosmetic_gaps,
    "unresolved_fidelity": len(unresolved),
    "closure_recovered_total": len(rec_members),
    "closure_present": len(closure_present),
    "closure_absent": closure_absent,
    "closure_complete": closure_complete,
    "bundle_file_count": len(shiplist),
    "shiplist": sorted(shiplist),
}
json.dump(rec, open(os.path.join(W, "%s-completeness.json" % MAP), "w"), indent=1)
print("%-30s class=%-18s ready=%s nav=%s coll=%-5s cooked=%-5d acct=%-5d MISSING=%-3d closure=%d/%d complete=%s unres=%d bp_logic=%d files=%d" % (
    MAP, rec["class"], "Y" if player_ready else "N", "Y" if nav_complete else "N", cqa_verdict, cooked_items, accounted, missing_count,
    len(closure_present), len(rec_members), "Y" if closure_complete else "N",
    len(unresolved), len(bp_logic_gaps), len(shiplist)))
