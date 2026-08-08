#!/usr/bin/env bash
# package_and_push.sh <TAG> [--no-push]
# Builds clean, closure-complete per-map bundles from /mnt/vms/recovered/<Map>/,
# proves reconstruction parity (O>=C) + packaging closure-completeness per map via
# completeness.py, writes a rich MANIFEST, tars+zstd, and pushes an OCI artifact
# to ghcr (oras).  Mirrors ghcr.io/itpick/ut4-editor-content-uncooked layout:
# empty config + MANIFEST.txt + SHA256SUMS.txt + chunks/*.tar.zst.part-NNN.
set -euo pipefail
TAG="${1:?usage: package_and_push.sh <tag> [--no-push]}"
NOPUSH="${2:-}"
REPO="ghcr.io/itpick/ut4-maps-uncooked"
REC=/mnt/vms/recovered
W=/mnt/vms/work-mapport
STAGE=/mnt/vms/oci-stage-$TAG
BUNDLE="$STAGE/bundle"
TSV=$W/batch_results.tsv
rm -rf "$STAGE"; mkdir -p "$STAGE/chunks" "$BUNDLE"
PIPE_REV=$(cd /mnt/vms/ut4-map-converter && git rev-parse --short HEAD)

# fully-reconstructed maps = DONE_FIXED + a umap present
mapfile -t MAPS < <(for d in "$REC"/*/; do m=$(basename "$d"); \
  [ -f "$d/$m.umap" ] && [ -f "$d/DONE_FIXED" ] && echo "$m"; done | sort)
echo "packaging ${#MAPS[@]} fully-reconstructed maps"

# per-map: compute completeness + copy the clean shiplist into the staging bundle
: > "$STAGE/completeness.ndjson"
for m in "${MAPS[@]}"; do
  python3 "$W/completeness.py" "$m" "$REC/$m" "$W" >> "$STAGE/pkg.log" 2>&1 || \
    echo "WARN: completeness.py failed for $m" | tee -a "$STAGE/pkg.log"
  cj="$W/$m-completeness.json"
  [ -f "$cj" ] || { echo "WARN: no completeness.json for $m, skipping"; continue; }
  cat "$cj" | python3 -c 'import sys,json;print(json.dumps(json.load(sys.stdin)))' >> "$STAGE/completeness.ndjson"
  dest="$BUNDLE/$m"; mkdir -p "$dest"
  # copy exactly the shiplist (closure-complete, clean) preserving subdirs
  python3 - "$cj" "$REC/$m" "$dest" <<'PY'
import json,sys,os,shutil
cj,src,dest=sys.argv[1],sys.argv[2],sys.argv[3]
for rel in json.load(open(cj))["shiplist"]:
    s=os.path.join(src,rel); d=os.path.join(dest,rel)
    if os.path.exists(s):
        os.makedirs(os.path.dirname(d),exist_ok=True); shutil.copy2(s,d)
PY
  # self-proving sidecars: closure + census + completeness record
  cp "$W/$m-closure.txt"       "$dest/closure.txt"        2>/dev/null || true
  cp "$W/$m-census.json"       "$dest/census.json"        2>/dev/null || true
  cp "$W/${m}_cqa.txt"         "$dest/collision-qa.txt"   2>/dev/null || true
  cp "$W/${m}_navstatus.txt"   "$dest/nav-status.txt"     2>/dev/null || true
  cp "$cj"                     "$dest/completeness.json"  2>/dev/null || true
done

# ---------- MANIFEST.txt ----------
python3 - "$STAGE/completeness.ndjson" "$TAG" "$PIPE_REV" "$BUNDLE" "$TSV" > "$STAGE/MANIFEST.txt" <<'PY'
import json,sys,os,time
nd,tag,rev,bundle,tsv=sys.argv[1:6]
recs=[json.loads(l) for l in open(nd) if l.strip()]
recs.sort(key=lambda r:r["map"])
def usz(m):
    p=os.path.join(bundle,m,m+".umap")
    return os.path.getsize(p) if os.path.exists(p) else 0
def bcount(m):
    d=os.path.join(bundle,m); n=0
    for _,_,fs in os.walk(d): n+=len(fs)
    return n
cls_ct={}; miss_maps=[]; closure_bad=[]; ready_n=0; nav_bad=[]; coll_bad=[]
for r in recs:
    cls_ct[r["class"]]=cls_ct.get(r["class"],0)+1
    if r["missing_count"]>0: miss_maps.append(r)
    if not r["closure_complete"]: closure_bad.append(r)
    if r.get("player_ready"): ready_n+=1
    if not r.get("nav_complete",True): nav_bad.append(r)
    if r.get("collision_verdict","NA") not in ("PASS","NA"): coll_bad.append(r)
print("UT4 Blitz uncooked map reconstructions --", tag)
print("built:", time.strftime("%Y-%m-%dT%H:%M:%SZ",time.gmtime()))
print("pipeline: itpick/ut4-map-converter @", rev)
print("stored (struct-valid, full-asset-parity) maps:", len(recs))
print()
print("COMPLETENESS SUMMARY")
print("  player-ready (nav-complete & collision-clean) : %d/%d" % (ready_n, len(recs)))
print("  --- follow-up subsets (separate passes) ---")
print("  nav-incomplete (bump timeout / coarser tiles) : %d" % len(nav_bad))
print("  collision-residual (stair/reach fix)          : %d" % len(coll_bad))
print("  parity MISSING>0 (relocate/heal)              : %d" % len(miss_maps))
print("  packaging closure-incomplete                  : %d" % len(closure_bad))
print("  --- reconstruction parity ---")
print("  reconstruction parity O>=C (missing=0)        : %d/%d"
      % (sum(1 for r in recs if r["missing_count"]==0), len(recs)))
print("  packaging closure-complete                    : %d/%d"
      % (sum(1 for r in recs if r["closure_complete"]), len(recs)))
for k in ("FAITHFUL","GAPS-RECOVERABLE","GAPS-IRRECOVERABLE"):
    print("  class %-18s                    : %d" % (k, cls_ct.get(k,0)))
print()
if nav_bad:
    print("NAV-INCOMPLETE MAPS (stored, navmesh not built in time -> follow-up nav pass):")
    for r in nav_bad: print("   %s" % r["map"])
    print()
if miss_maps:
    print("!!! MAPS WITH NON-EMPTY MISSING SET (package/shippability regressions -- fix pipeline):")
    for r in miss_maps:
        print("   %-30s missing=%d" % (r["map"], r["missing_count"]))
        for x in r["missing"]: print("        - %s" % x)
    print()
else:
    print("OK: every packaged map has an EMPTY missing set (output >= cooked).")
    print()
if closure_bad:
    print("!!! MAPS WITH INCOMPLETE PACKAGING CLOSURE (umap references a bundle-absent asset):")
    for r in closure_bad:
        print("   %-30s absent=%s" % (r["map"], r["closure_absent"]))
    print()
else:
    print("OK: every packaged bundle contains its full /Game/RecoveredMaps closure.")
    print()
print("PER-MAP TABLE  (READY=player-ready=nav+collision clean; NAV=navmesh built; REACH/STAIRS=collision residual)")
print("%-30s %-18s %5s %4s %-9s %-7s %6s %5s %-8s %5s %5s %6s" %
      ("MAP","CLASS","READY","NAV","REACH_F","STAIRS_F","COOKED","MISS","CLOSURE","UNRES","BPLOG","UMAP_KB"))
print("-"*128)
for r in recs:
    c=r.get("collision",{})
    print("%-30s %-18s %5s %4s %-9s %-7s %6d %5d %-8s %5d %5d %6d" % (
        r["map"], r["class"], "Y" if r.get("player_ready") else "N",
        "Y" if r.get("nav_complete",True) else "N",
        str(c.get("reach_fail","NA")), str(c.get("stairs_fail","NA")),
        r["cooked_items"], r["missing_count"],
        "%d/%d"%(r["closure_present"],r["closure_recovered_total"]),
        r["unresolved_fidelity"], len(r["bp_logic_gaps"]), usz(r["map"])//1024))
print()
print("BP-LOGIC-ONLY GAPS (cooked Blueprint event-graphs stripped by cooking; no tool recovers -- NOT counted as missing assets):")
for r in recs:
    if r["bp_logic_gaps"]:
        print("   %-30s %s" % (r["map"], "; ".join(r["bp_logic_gaps"])))
PY

echo "=== MANIFEST head ==="; head -40 "$STAGE/MANIFEST.txt"

if [ "$NOPUSH" = "--no-push" ]; then
  echo "=== --no-push: staged at $STAGE, bundle size: $(du -sh "$BUNDLE" | cut -f1) ==="
  exit 0
fi

# ---------- tar + zstd + chunk ----------
TARBALL="$STAGE/maps.tar.zst"
( cd "$BUNDLE" && tar -c . | zstd -19 -T0 -o "$TARBALL" -f )
TARSZ=$(stat -c%s "$TARBALL"); echo "tarball bytes: $TARSZ"
CHUNK=5368709120
cd "$STAGE"
if [ "$TARSZ" -gt "$CHUNK" ]; then
  split -b $CHUNK -d -a 3 "$TARBALL" chunks/maps.tar.zst.part-; rm -f "$TARBALL"
else
  mv "$TARBALL" chunks/maps.tar.zst.part-000
fi
( cd "$STAGE" && sha256sum chunks/* MANIFEST.txt > SHA256SUMS.txt )

# ---------- oras push ----------
FILES=(MANIFEST.txt:text/plain SHA256SUMS.txt:text/plain)
for c in chunks/*; do FILES+=("$c:application/zstd"); done
nix-shell -p oras --run "oras push --artifact-type application/vnd.ut4.map-reconstruction \
  --annotation org.opencontainers.image.description='UT4 Blitz uncooked UE5.8 map reconstructions ($TAG)' \
  $REPO:$TAG ${FILES[*]}"

echo "=== verify round-trip (crane) ==="
crane manifest "$REPO:$TAG" | python3 -m json.tool | grep -E 'title|mediaType|size|artifactType' | head -40
echo "PUSH OK: $REPO:$TAG"
