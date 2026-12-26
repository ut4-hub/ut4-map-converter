#!/usr/bin/env bash
# fr_redump.sh [--first N] [--after-pid FILE]   re-dump already-built maps (list $F/maps.txt) with the newer dumper into a
# SEPARATE dir $F = $UTCC_DATA/utcc-stage/fr-redump/{extract,mapsrc-out}: never over a build host's mapsrc, no publish
# records.  Source paks: $FR_PAKS/<Map>-WindowsNoEditor.pak, used only when their md5 equals the one the first dump
# recorded ($F/<check host id>_pak_md5.txt: map md5 name).  Result: $F/fr_redump.tsv.  Stop: touch $F/STOP.  Resumable.
set -uo pipefail
_HD="$(cd "$(dirname "${BASH_SOURCE[0]:-$0}")" && pwd)"; for _p in "$_HD" "$_HD/.." "$_HD/../.." "$_HD/../../.."; do [ -f "$_p/hostenv.sh" ] && { . "$_p/hostenv.sh"; break; }; done; type hostenv_need >/dev/null 2>&1 || { echo "$0: hostenv.sh not found next to the scripts" >&2; exit 78; }
hostenv_need ID_CHECK ID_BATCH   # the names of the first dump's record files carry the host ids
HERE="$(cd "$(dirname "$(readlink -f "$0")")" && pwd)"; REPO="$(dirname "$(dirname "$HERE")")"
: "${UTCC_DATA:=/mnt/nvme/ut4/mapport}"; cd "$UTCC_DATA" && . ./mapport_host.env
F="$UTCC_DATA/utcc-stage/fr-redump"; N=100000; AFTER=""
while [ $# -gt 0 ]; do case "$1" in --first) N=$2; shift 2;; --after-pid) AFTER=$2; shift 2;; *) shift;; esac; done
: "${FR_PAKS:=/mnt/nvme/ut4/archive/ut4-archive/blitz-maps/paks}" "${REDUMP_DLL:=$UTCC_DATA/utcc-stage/dumper-build/publish/umapdump.dll}"
export MAPPORT_EXTRACT="$F/extract" MAPPORT_DUMPER_DLL="$REDUMP_DLL" MAPPORT_DUMPER_CPUS=4
C=$(git -C "$REPO" rev-parse --short HEAD 2>/dev/null || echo unknown)
log() { echo "$(date -u +%FT%TZ) $*"; }
if [ -n "$AFTER" ]; then while kill -0 "$(cat "$AFTER" 2>/dev/null)" 2>/dev/null; do [ -f "$F/STOP" ] && exit 0; sleep 60; done; fi
head -"$N" "$F/maps.txt" | while read -r m; do
  [ -f "$F/STOP" ] && break
  [ -n "$m" ] || continue
  [ -f "$F/extract/$m/DONE" ] && [ -f "$F/mapsrc-out/$m/mapsrc/provenance.json" ] && continue
  p="$FR_PAKS/$m-WindowsNoEditor.pak"; want=$(awk -v m="$m" '$1==m{print $2}' "$F/${ID_CHECK}_pak_md5.txt")
  [ -f "$p" ] && [ -n "$want" ] && [ "$(md5sum "$p" | cut -d' ' -f1)" = "$want" ] || { log "FAIL $m: pak missing or not the pak of the first dump"; continue; }
  for cap in 4g 12g; do
    a=$(awk '/MemAvailable/{print int($2/1048576)}' /proc/meminfo); [ "$a" -ge $(( ${cap%g} + 2 )) ] || { log "wait: ${a}G available for $cap"; sleep 120; }
    rm -rf "$F/extract/$m"; MAPPORT_DUMPER_MEM=$cap nice -n 12 bash "$REPO/extract_batch.sh" -j 1 "$p" | grep -E "^(OK|FAIL)" | cut -c1-150
    [ -f "$F/extract/$m/DONE" ] && ! grep -aq "Out of memory\|^Killed" "$F/extract/$m/extract.log" && break
    rm -f "$F/extract/$m/DONE"
  done
  [ -f "$F/extract/$m/DONE" ] || { log "FAIL $m: dump"; continue; }
  nice -n 12 python3 "$REPO/mapsrc_batch.py" "$F/extract" "$F/mapsrc-out" --only "$m" --commit "$C" --catalog "$MAPPORT_CATALOG" | head -1
done
python3 - "$F" "$ID_BATCH" <<'PY'
import os, sys, json, glob
F = sys.argv[1]; old = {}
for l in open(os.path.join(F, sys.argv[2] + "_state.txt")):
    c = l.split()
    if len(c) == 3 and c[0] == "old": old[c[1]] = c[2]
rows = []
for m in [l.strip() for l in open(os.path.join(F, "maps.txt")) if l.strip()]:
    O = os.path.join(F, "mapsrc-out", m)
    try:
        b = json.load(open(os.path.join(O, "mapsrc", "bundle.json"))); pv = json.load(open(os.path.join(O, "mapsrc", "provenance.json")))
    except Exception:
        rows.append([m, "NOT-DONE", "", "", "", "", ""]); continue
    cubes = sorted(glob.glob(os.path.join(O, "bundle", "cubemaps", "*.json")))
    cd = ["%s:%sx%sx%s:%s" % (j["name"], j["sizeX"], j["faceSizeY"], j["slices"], j["format"]) for j in (json.load(open(c)) for c in cubes)]
    nsp = sum(1 for f in glob.glob(os.path.join(O, "mapsrc", "materials", "*.json")) if '"staticParameters"' in open(f, errors="replace").read())
    rows.append([m, "y" if pv["audit"]["roundtrip_lossless"] is True else "n", b["sha256"], old.get(m, ""), "same" if old.get(m) == b["sha256"] else "changed",
                 str(len(cubes)), str(nsp), " ".join(cd)])
with open(os.path.join(F, "fr_redump.tsv"), "w") as f:
    f.write("map\tlossless\tnew_bundle_sha256\tbuild_host_bundle_sha256\tbundle\tcubemaps_added\tinstances_with_static_parameters\tcubemaps\n")
    f.write("".join("\t".join(r) + "\n" for r in rows))
print("fr_redump.tsv: %d done of %d" % (sum(1 for r in rows if r[1] in "yn" and r[1]), len(rows)))
PY
log "fr redump pass end"
