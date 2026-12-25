#!/usr/bin/env bash
# level_b.sh <work dir> <Map> [case ...]      LEVEL B regression: the editor legs that need Unreal.  THE COORDINATOR STARTS IT.
# Runs on a host, in the host's work dir, on a COPY of a built level under a scratch package name:
#     /Game/RecoveredMaps/_Regress/<Map>_rg   (file $MAPPORT_CONTENT/RecoveredMaps/_Regress/<Map>_rg.umap)
# It never writes the live level, a pak, a ready record, a hand-off or claims/: every output goes to <work dir>/takeover/regress-b/<Map>/
# and the scratch package.  The live level is only READ (cp).  The scratch package is deleted at the end unless KEEP=1.
# Cases (default: all that apply to the map's dump):
#   volumes   rebuild_volumes.py on the copy        expect VOLUME-PROPS-CHECK OK (or FAIL listing the diffs), VOLUME-BODIES not FAIL
#   nosave    fix_blitz_bases.py on an unchanged copy   expect: no save_map line, the copy's sha256 unchanged (FR-Coastal class)
#   nobsp     fix_out_of_world.py on the copy       expect NO-BSP line and "done" for a map without BSP (FR-Platforms), no traceback
#   collision collision_qa.py (ticking editor) on the copy   expect QA-COLLISION line with nodes_hazard / nodes_nosource, lift column lines
# Needs: <work dir>/run_editor.sh, run_editor_mainloop.sh, the legs installed, <Map>-actors.json, mapport_env.sh (MAPPORT_CONTENT).
# Prints one line per case: LEVEL-B <case> PASS|FAIL <reason>; exit 0 when every case passed.
set -uo pipefail
W="${1:?work dir}"; M="${2:?map}"; shift 2; CASES="${*:-volumes nosave nobsp collision}"
case "$M" in *[!A-Za-z0-9_.+-]*) echo "bad map name"; exit 2;; esac
. "$W/mapport_env.sh"
SCR="_Regress"; PKG="/Game/RecoveredMaps/$SCR/${M}_rg"; DEST="$MAPPORT_CONTENT/RecoveredMaps/$SCR/${M}_rg.umap"; SRC="$MAPPORT_CONTENT/RecoveredMaps/$M.umap"
OUT="$W/takeover/regress-b/$M"; mkdir -p "$OUT" "$(dirname "$DEST")"
# hard guards: the scratch package is the only thing the legs may be pointed at
case "$PKG" in /Game/RecoveredMaps/_Regress/*) :;; *) echo "REFUSED: package not under _Regress"; exit 2;; esac
case "$DEST" in */RecoveredMaps/_Regress/*_rg.umap) :;; *) echo "REFUSED: destination not a scratch copy"; exit 2;; esac
[ -f "$SRC" ] || { echo "no built level $SRC"; exit 2; }
[ -s "$W/$M-actors.json" ] || { echo "no dump $W/$M-actors.json"; exit 2; }
rc=0; res() { echo "LEVEL-B $1 $2 $3"; [ "$2" = PASS ] || rc=1; }
fresh() { cp "$SRC" "$DEST"; }
ed() { MAPPORT_DOCKER_NAME=ut4-regress-b MAPPORT_OUTPKG="$PKG" MAPPORT_JSON="$W/$M-actors.json" "$@"; }
sha() { sha256sum "$1" | cut -d' ' -f1; }
for c in $CASES; do
  fresh; ST="$OUT/$c.status"; : > "$ST"
  case "$c" in
    volumes)
      ed env MAPPORT_STATUS="$ST" bash "$W/run_editor.sh" "$W/rebuild_volumes.py" "$OUT/$c.log" >/dev/null
      if grep -q '^VOLUME-PROPS-CHECK OK' "$ST" && ! grep -q '^VOLUME-BODIES FAIL' "$ST"; then res $c PASS "$(grep -a '^VOLUME-PROPS-CHECK' "$ST" | cut -c1-160)"
      else res $c FAIL "$(grep -aE '^VOLUME-(PROPS|BODIES)' "$ST" | cut -c1-200 | tr '\n' ' ')"; fi;;
    nosave)
      b=$(sha "$DEST"); ed env MAPPORT_STATUS="$ST" bash "$W/run_editor.sh" "$W/fix_blitz_bases.py" "$OUT/$c.log" >/dev/null; a=$(sha "$DEST")
      if [ "$a" = "$b" ] && ! grep -q 'save_map ok' "$ST"; then res $c PASS "copy unchanged"; else res $c FAIL "copy changed ($b -> $a) or saved: $(grep -a save_map "$ST" | head -1)"; fi;;
    nobsp)
      if grep -q '"VertexBuffer"' <(head -c 3000000 "$W/$M-actors.json"); then res $c PASS "map has BSP: case not applicable (run it on FR-Platforms)"; continue; fi
      ed env MAPPORT_STATUS="$ST" bash "$W/run_editor.sh" "$W/fix_out_of_world.py" "$OUT/$c.log" >/dev/null
      if grep -q 'NO-BSP' "$ST" && grep -q '^done' "$ST" && ! grep -qi 'traceback' "$OUT/$c.log"; then res $c PASS "NO-BSP, done"; else res $c FAIL "$(tail -3 "$ST" | tr '\n' ' ' | cut -c1-200)"; fi;;
    collision)
      ed env MAPPORT_BASEPAK_LIST="$W/basepak-mac.list" MAPPORT_TRUTH_DIR="$W/truth415/$M" MAPPORT_MAINLOOP=1 MAPPORT_STATUS="$ST" bash "$W/run_editor_mainloop.sh" "$W/collision_qa.py" "$OUT/$c.log" "$ST" >/dev/null
      if grep -q '^QA-COLLISION:.*nodes_hazard=[0-9]* nodes_nosource=[0-9]*' "$ST" && ! grep -qi 'traceback' "$OUT/$c.log"; then res $c PASS "$(grep -a '^QA-COLLISION' "$ST" | cut -c1-200)"
      else res $c FAIL "$(grep -a '^QA-COLLISION' "$ST" | cut -c1-200) (no verdict with the hazard / nosource counts, or a traceback)"; fi;;
    *) res $c FAIL "unknown case";;
  esac
done
[ "${KEEP:-0}" = 1 ] || rm -f "$DEST"
exit $rc
