#!/usr/bin/env bash
# multi_proof.sh <work dir> <Map> old|grouped|compare|clean [steps]      THE COORDINATOR STARTS IT (it runs the editor).
# Proof that grouped editor legs (MAPPORT_MULTI_LEGS) build the same map as one editor start per leg.  The same map is built twice from its
# mapsrc source under two ALIAS names, so the live level, its _BuiltData, pak, ready record and hand-off are never touched:
#     old      <Map>-mca   MAPPORT_MULTI_LEGS unset                (the old way)
#     grouped  <Map>-mcb   MAPPORT_MULTI_LEGS=${GROUPS_ON:-1}         (1 = every group; or "G1,G2,G3,G4,R1")
# steps (default restore,import; "restore,import,rebake" for the lighting too; rebake steps via MAPPORT_REBAKE_STEPS as in the build).
#     compare  multi_compare.py on the status files, the check lines and the two levels (T3D export of each, made here)
#     clean    removes both aliases' levels, assets and recovered dirs (status files and logs stay in <work dir>/takeover/multi-proof/<Map>)
# Environment: MAPSRC_ROOT (dir holding <Map>/mapsrc and the bundle; default $(dirname work dir)/mapsrc-out), KEEP=1 keeps the alias level after
# 'old'/'grouped' (needed for 'compare').  Output: PROOF-BUILD <alias> rc= sec= editor_starts=, PROOF-LIVE-CHECK OK|FAIL, MULTI-COMPARE OK|FAIL.
# The shared folders /Game/RecoveredMaps/MatFix and /CollFix are written by the build whatever the map name: both are copied first and put back
# after the build (a changed file restored, a new file removed), and every other file under RecoveredMaps that is not the alias's is compared
# by checksum before and after (PROOF-LIVE-CHECK).
set -uo pipefail
W="${1:?work dir}"; M="${2:?map}"; MODE="${3:?old|grouped|compare|clean}"; STEPS="${4:-restore,import}"
HERE="$(cd "$(dirname "$(readlink -f "$0")")" && pwd)"; CLONE="$(cd "$HERE/../../.." && pwd)"
case "$M" in *[!A-Za-z0-9_.-]*) echo "bad map name (no '+', no spaces)"; exit 2;; esac
. "$W/mapport_env.sh"
MSR="${MAPSRC_ROOT:-$(dirname "$W")/mapsrc-out}"; OUT="$W/takeover/multi-proof/$M"; mkdir -p "$OUT"
AO="$M-mca"; AG="$M-mcb"; R="$MAPPORT_CONTENT/RecoveredMaps"
alias_of() { case "$1" in old) echo "$AO";; grouped) echo "$AG";; esac; }
clean_alias() { local a="$1" b; b="${1//-/_}"; [ "${2:-}" = all ] && rm -f "$W/${a}_"*
  case "$a" in *-mca|*-mcb) :;; *) echo "REFUSED: not an alias"; exit 2;; esac
  rm -f "$R/$a.umap" "$R/${a}_BuiltData.uasset" "$R/SM_${b}_"* "$R/${b}_"* 2>/dev/null; rm -rf "$MAPPORT_RECOVERED/$a" "$W/$a-"* "$W/recovered-assets/$a" "$W/${a}-bpdump" 2>/dev/null; }
case "$MODE" in
clean) clean_alias "$AO" all; clean_alias "$AG" all; echo "cleaned $AO $AG"; exit 0;;
compare)
  for a in "$AO" "$AG"; do
    [ -f "$R/$a.umap" ] || { echo "no level for $a (run old and grouped with KEEP=1 first)"; exit 2; }
    MAPPORT_ORACLE_MAP="/Game/RecoveredMaps/$a" MAPPORT_T3D_OUT="$OUT/$a.t3d" MAPPORT_STATUS="$OUT/$a.t3d.status" MAPPORT_DOCKER_NAME=ut4-multiproof \
      bash "$W/run_editor.sh" "$W/editor_export_t3d.py" "$OUT/$a.t3d.log" >/dev/null
  done
  python3 "$HERE/multi_compare.py" "$W" "$AO" "$AG" --t3d "$OUT/$AO.t3d" "$OUT/$AG.t3d" | tee "$OUT/compare.txt"; exit "${PIPESTATUS[0]}";;
old|grouped) :;;
*) echo "unknown mode"; exit 2;;
esac
A="$(alias_of "$MODE")"
docker ps --format '{{.Names}}' 2>/dev/null | grep -qE "^ut4-.*-($M|$A)(-|\$)" && { echo "REFUSED: a build of $M is running"; exit 2; }
[ -d "$MSR/$M/mapsrc" ] || { echo "no mapsrc $MSR/$M/mapsrc (set MAPSRC_ROOT)"; exit 2; }
# the alias source: the same mapsrc under another name (map.json "name"); the bundle is shared
SRC="$OUT/src-$A"; rm -rf "$SRC"; mkdir -p "$SRC"; cp -a "$MSR/$M/mapsrc" "$SRC/mapsrc"
python3 - "$SRC/mapsrc/map.json" "$A" <<'PY'
import json, sys
d = json.load(open(sys.argv[1])); d["name"] = sys.argv[2]; json.dump(d, open(sys.argv[1], "w"), indent=1)
PY
B="$MSR/$M/bundle"; [ -e "$B" ] || B=$(ls "$MSR/$M"/*.mapsrc-bundle.tar.gz 2>/dev/null | head -1)
[ -e "$B" ] || { echo "no bundle for $M"; exit 2; }
clean_alias "$A" all
# live guard
SNAP="$OUT/shared-before-$A"; rm -rf "$SNAP"; mkdir -p "$SNAP"
for d in MatFix CollFix; do [ -d "$R/$d" ] && cp -a "$R/$d" "$SNAP/"; done
man() { (cd "$R" && find . -type f ! -path './MatFix/*' ! -path './CollFix/*' ! -name "$A*" ! -name "*_${A//-/_}_*" ! -name "SM_${A//-/_}_*" -print0 | sort -z | xargs -0 sha256sum 2>/dev/null); }
man > "$OUT/live-before-$A.sha"
t0=$(date +%s)
if [ "$MODE" = grouped ]; then export MAPPORT_MULTI_LEGS="${GROUPS_ON:-1}"; else unset MAPPORT_MULTI_LEGS; fi
nice bash "$CLONE/build_from_mapsrc.sh" "$SRC" --engine "$MAPPORT_UE" --bundle "$B" --steps "$STEPS" > "$OUT/$A.build.log" 2>&1; rc=$?
sec=$(( $(date +%s) - t0 ))
starts=$(grep -cE '^rc=[0-9]+ log=' "$OUT/$A.build.log")
echo "PROOF-BUILD $A rc=$rc sec=$sec editor_starts=$starts steps=$STEPS multi_legs=${MAPPORT_MULTI_LEGS:-off}"
# The shared folders are put back only on request (SHARED_PUTBACK=1): on a host where other builds run they write there at the same
# time, and putting an old copy back would undo THEIR files.  Default: name what changed; the snapshot stays in $SNAP.
if [ "${SHARED_PUTBACK:-0}" != 1 ]; then
  for d in MatFix CollFix; do [ -d "$R/$d" ] && diff -rq "$SNAP/$d" "$R/$d" | sed 's/^/PROOF-SHARED /'; done | head -40
fi
chg=0
for d in MatFix CollFix; do
  [ "${SHARED_PUTBACK:-0}" = 1 ] || break
  [ -d "$R/$d" ] || continue
  for f in "$R/$d"/*; do [ -f "$f" ] || continue; k="$SNAP/$d/$(basename "$f")"
    if [ ! -f "$k" ]; then rm -f "$f"; chg=$((chg+1)); elif ! cmp -s "$k" "$f"; then cp -p "$k" "$f"; chg=$((chg+1)); fi; done
done
man > "$OUT/live-after-$A.sha"
if cmp -s "$OUT/live-before-$A.sha" "$OUT/live-after-$A.sha"; then echo "PROOF-LIVE-CHECK OK (shared folders: $chg file(s) put back; nothing else under RecoveredMaps changed)"
else echo "PROOF-LIVE-CHECK FAIL $(diff "$OUT/live-before-$A.sha" "$OUT/live-after-$A.sha" | grep -c '^[<>]') changed lines in $OUT/live-{before,after}-$A.sha"; fi
[ "${KEEP:-0}" = 1 ] || clean_alias "$A"
exit $rc
