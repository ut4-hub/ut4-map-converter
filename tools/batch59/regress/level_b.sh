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
#   bpactors  restore_bp_actors.py on the copy of a LIT level (LIT=1 default: new mesh components Movable), twice.  Expect: the
#             live _BuiltData cmp-identical (builtdata_same.py) after the run, the second run imports nothing and leaves the copy
#             byte-identical.  Prints the BP-ACTOR-CHECK line of the first run.  Not in the default set: name it.
#   bplights  repair_bp_lights.py on the copy: check (before), repair, repair again (no change, copy byte-identical), check (after:
#             BP-LIGHT-CHECK OK, no RESTORED_ spot of a Blueprint actor left).  Not in the default set.
#   landscape import_landscape.py on the copy with MAPPORT_RECOVER_DIR from a fresh mapsrc restore (env MAPSRC_ROOT = the mapsrc-out dir,
#             default $(dirname work dir)/mapsrc-out); every new asset gets a scratch name (SM_<Map>_rg_*, MI_<Map>_rg_*, ML_<Map>_rg_* in
#             _Regress, never the live names).  After save and RELOAD (landscape_check.py in a second editor): every material slot of the
#             terrain mesh set, none the engine default, each with bUsedWithStaticLighting, and the collision mesh unchanged (same triangle
#             count and bounds as before).  The scratch assets are deleted at the end unless KEEP=1.  Needs <Map>-landheights.json.
# LEGS=<dir>: take the Blueprint legs (restore_bp_actors.py bp_templates.py bp_ignore.py xform_chain.py ue_compat.py repair_bp_lights.py)
# from that dir instead of the work dir (staged, not installed).  LB_MIN_GB (default 18): an editor is started only when `free -g`
# shows that much available; the case waits (up to LB_WAIT_S, default 1800) otherwise.  The container is capped at MAPPORT_MEM (14g here).
# Needs: <work dir>/run_editor.sh, run_editor_mainloop.sh, the legs installed, <Map>-actors.json, mapport_env.sh (MAPPORT_CONTENT).
# Prints one line per case: LEVEL-B <case> PASS|FAIL <reason>; exit 0 when every case passed.
set -uo pipefail
W="${1:?work dir}"; M="${2:?map}"; shift 2; CASES="${*:-volumes nosave nobsp collision}"   # landscape is not in the default set: name it
case "$M" in *[!A-Za-z0-9_.+-]*) echo "bad map name"; exit 2;; esac
. "$W/mapport_env.sh"
SCR="_Regress"; PKG="/Game/RecoveredMaps/$SCR/${M}_rg"; DEST="$MAPPORT_CONTENT/RecoveredMaps/$SCR/${M}_rg.umap"; SRC="$MAPPORT_CONTENT/RecoveredMaps/$M.umap"
OUT="$W/takeover/regress-b/$M"; mkdir -p "$OUT" "$(dirname "$DEST")"
# hard guards: the scratch package is the only thing the legs may be pointed at
case "$PKG" in /Game/RecoveredMaps/_Regress/*) :;; *) echo "REFUSED: package not under _Regress"; exit 2;; esac
case "$DEST" in */RecoveredMaps/_Regress/*_rg.umap) :;; *) echo "REFUSED: destination not a scratch copy"; exit 2;; esac
[ -f "$SRC" ] || { echo "no built level $SRC"; exit 2; }
[ -s "$W/$M-actors.json" ] || { echo "no dump $W/$M-actors.json"; exit 2; }
# THE LIVE LIGHTING FILE: the scratch level still refers to <Map>_BuiltData, so saving the copy also re-saves that LIVE package (2026-12-25:
# FR-Ruination-Beta002, FR-Canyon_MMT, FR-AlphainSpain).  Both live files are kept aside and put back after every case and on every exit.
docker ps --format '{{.Names}}' 2>/dev/null | grep -qE "^ut4-.*-$M(-|\$)" && { echo "REFUSED: a build of $M is running"; exit 2; }
LBD="${SRC%.umap}_BuiltData.uasset"; KEEPD="$OUT/live-before"; mkdir -p "$KEEPD"; cp -p "$SRC" "$KEEPD/"; [ -f "$LBD" ] && cp -p "$LBD" "$KEEPD/"
live_back() { local f k; for f in "$SRC" "$LBD"; do k="$KEEPD/$(basename "$f")"; [ -f "$k" ] || continue
    cmp -s "$k" "$f" || { cp -p "$k" "$f.lbtmp" && mv "$f.lbtmp" "$f" && echo "LIVE-FILE RESTORED $(basename "$f") (the case had changed it)"; }; done; }
trap live_back EXIT; trap 'exit 130' INT TERM
rc=0; res() { live_back; echo "LEVEL-B $1 $2 $3"; [ "$2" = PASS ] || rc=1; }
fresh() { cp "$SRC" "$DEST"; }
wait_mem() { command -v free >/dev/null 2>&1 || return 0; local t=0 a; while :; do a=$(free -g | awk '/^Mem:/{print $7}'); [ "${a:-0}" -ge "${LB_MIN_GB:-18}" ] && return 0
    [ $t -ge "${LB_WAIT_S:-1800}" ] && { echo "LEVEL-B: only ${a}G available after ${t}s: not started"; return 1; }; sleep 30; t=$((t+30)); done; }
ed() { wait_mem || { rc=1; return 1; }; MAPPORT_MEM="${MAPPORT_MEM:-14g}" MAPPORT_DOCKER_NAME=ut4-regress-b MAPPORT_OUTPKG="$PKG" MAPPORT_JSON="$W/$M-actors.json" "$@"; }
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
    bpactors|bplights)
      L="${LEGS:-$W}"; MS="${MAPSRC_ROOT:-$(dirname "$W")/mapsrc-out}"; BDS="$KEEPD/$(basename "$LBD")"
      bpenv() { env MAPPORT_LEGS_DIR="$L" MAPPORT_BPCLASS_DIRS="$W/$M-bpdump:$MS/$M/bundle/other" MAPPORT_BASEPAK_LIST="$W/basepak-mac.list" MAPPORT_BPACTORS_LIT="${LIT:-1}" "$@"; }
      builtok() { [ ! -f "$BDS" ] && return 0; cmp -s "$BDS" "$LBD" || python3 "$W/builtdata_same.py" "$BDS" "$LBD" >/dev/null 2>&1; }
      S1="$OUT/$c.run1.status"; S2="$OUT/$c.run2.status"; S0="$OUT/$c.before.status"; S3="$OUT/$c.after.status"; : > "$S1"; : > "$S2"
      if [ "$c" = bpactors ]; then
        ed bpenv env MAPPORT_BPACTORS_JSON="$OUT/$c.rec1.json" MAPPORT_BPACTORS_T3D="$OUT/$c.t3d" MAPPORT_STATUS="$S1" bash "$W/run_editor.sh" "$L/restore_bp_actors.py" "$OUT/$c.run1.log" >/dev/null
        a1=$(sha "$DEST"); bok1=0; builtok && bok1=1
        ed bpenv env MAPPORT_BPACTORS_JSON="$OUT/$c.rec2.json" MAPPORT_BPACTORS_T3D="$OUT/$c.t3d2" MAPPORT_STATUS="$S2" bash "$W/run_editor.sh" "$L/restore_bp_actors.py" "$OUT/$c.run2.log" >/dev/null
        a2=$(sha "$DEST"); sum1="$(grep -aE '^(source actors|imported|LIT|BP-ACTOR-CHECK|SKY-ACTOR-CHECK)' "$S1" | cut -c1-230 | tr '\n' '|')"
        if ! grep -q '^done' "$S1" || ! grep -q '^done' "$S2" || grep -qi traceback "$OUT/$c.run1.log" "$OUT/$c.run2.log"; then res $c FAIL "a run did not finish: $(tail -2 "$S1" | tr '\n' ' ' | cut -c1-200)"
        elif [ "$bok1" != 1 ]; then res $c FAIL "the live _BuiltData changed (builtdata_same.py): $sum1"
        elif grep -qE '^(SKY-ACTOR|BP-ACTOR)-CHECK FAIL' "$S1" "$S2"; then res $c FAIL "guard line failed: $(grep -ahE '^(SKY-ACTOR|BP-ACTOR)-CHECK FAIL' "$S1" "$S2" | head -2 | cut -c1-200 | tr '\n' ' ')"
        elif grep -q '^imported' "$S2" || [ "$a1" != "$a2" ]; then res $c FAIL "the second run changed the copy ($a1 -> $a2): $(grep -a '^imported' "$S2" | head -1)"
        else res $c PASS "$sum1 second run: $(grep -a '^source actors' "$S2" | cut -c1-120)|$(grep -a '^SKY-ACTOR-CHECK' "$S2" | cut -c1-120 | tr '\n' '|'); live _BuiltData identical; copy sha unchanged by run 2"; fi
      else
        ed bpenv env MAPPORT_BPLIGHTS_MODE=check MAPPORT_STATUS="$S0" bash "$W/run_editor.sh" "$L/repair_bp_lights.py" "$OUT/$c.before.log" >/dev/null
        ed bpenv env MAPPORT_STATUS="$S1" bash "$W/run_editor.sh" "$L/repair_bp_lights.py" "$OUT/$c.run1.log" >/dev/null
        a1=$(sha "$DEST"); bok1=0; builtok && bok1=1
        ed bpenv env MAPPORT_STATUS="$S2" bash "$W/run_editor.sh" "$L/repair_bp_lights.py" "$OUT/$c.run2.log" >/dev/null
        a2=$(sha "$DEST")
        ed bpenv env MAPPORT_BPLIGHTS_MODE=check MAPPORT_STATUS="$S3" bash "$W/run_editor.sh" "$L/repair_bp_lights.py" "$OUT/$c.after.log" >/dev/null
        sum1="before: $(grep -a '^BP-LIGHT-CHECK' "$S0" | cut -c1-160) | repair: $(grep -a '^BP-LIGHTS' "$S1" | cut -c1-160) | after: $(grep -a '^BP-LIGHT-CHECK' "$S3" | cut -c1-160) | $(grep -a '^LIGHT ' "$S3" | head -3 | cut -c1-160 | tr '\n' '|')"
        if ! grep -q '^done' "$S1" || ! grep -q '^done' "$S3" || grep -qi traceback "$OUT/$c".*.log; then res $c FAIL "a run did not finish"
        elif [ "$bok1" != 1 ]; then res $c FAIL "the live _BuiltData changed: $sum1"
        elif [ "$a1" != "$a2" ] || ! grep -q 'changed=False' "$S2"; then res $c FAIL "the second repair changed the copy ($a1 -> $a2): $sum1"
        elif ! grep -q '^BP-LIGHT-CHECK OK' "$S3"; then res $c FAIL "$sum1"
        else res $c PASS "$sum1"; fi
      fi;;
    landscape)
      LH="$W/$M-landheights.json"; MSR="${MAPSRC_ROOT:-$(dirname "$W")/mapsrc-out}"; RT="$OUT/landscape-restore"
      if ! python3 -c 'import json,sys; sys.exit(0 if json.load(open(sys.argv[1])).get("comps") else 1)' "$LH" 2>/dev/null; then res $c PASS "map has no landscape: case not applicable (run it on FR-Canyon_MMT or FR-City)"; continue; fi
      [ -d "$MSR/$M/mapsrc" ] || { res $c FAIL "no mapsrc $MSR/$M/mapsrc (set MAPSRC_ROOT)"; continue; }
      B="$MSR/$M/bundle"; [ -d "$B" ] || B=$(ls "$MSR/$M"/*.mapsrc-bundle.tar.gz 2>/dev/null | head -1)
      rm -rf "$RT"; mkdir -p "$RT"; python3 "$W/mapsrc.py" restore "$MSR/$M/mapsrc" "$B" "$RT" >"$OUT/$c.restore.log" 2>&1
      [ -s "$RT/recovered-assets/$M/manifest.json" ] || { res $c FAIL "mapsrc restore gave no manifest (see $OUT/$c.restore.log)"; continue; }
      STB="$OUT/$c.before.status"; STA="$OUT/$c.after.status"; : > "$STB"; : > "$STA"
      ed env MAPPORT_STATUS="$STB" bash "$W/run_editor.sh" "$W/landscape_check.py" "$OUT/$c.before.log" >/dev/null
      ed env MAPPORT_LANDJSON="$LH" MAPPORT_RECOVER_DIR="$RT/recovered-assets/$M" MAPPORT_STATUS="$ST" bash "$W/run_editor.sh" "$W/import_landscape.py" "$OUT/$c.log" >/dev/null
      ed env MAPPORT_STATUS="$STA" bash "$W/run_editor.sh" "$W/landscape_check.py" "$OUT/$c.after.log" >/dev/null     # a fresh editor: the saved copy, reloaded
      key() { grep -a '^LANDSCAPE-MESH' "$1" | sed -E 's/ mesh=[^ ]+//; s/ slots=[0-9]+//' | sort; }
      # live names untouched: every asset the leg wrote is *_rg_* under _Regress
      LIVE=$(grep -aoE '(SM|MI|ML)_[A-Za-z0-9_]*' "$ST" | grep -v "_rg_\|_rg\b" | grep -E "^(SM|MI|ML)_${M//-/_}_" | sort -u | tr '\n' ' ')
      if ! grep -q '^done' "$ST" || grep -qi traceback "$OUT/$c.log"; then res $c FAIL "import_landscape did not finish: $(tail -2 "$ST" | tr '\n' ' ' | cut -c1-200)"
      elif [ -n "$LIVE" ]; then res $c FAIL "a live asset name was written: $LIVE"
      elif ! grep -q '^LANDSCAPE-MAT-CHECK OK' "$STA"; then res $c FAIL "$(grep -a '^LANDSCAPE-MAT-CHECK' "$STA" | cut -c1-300)"
      elif [ "$(key "$STB")" != "$(key "$STA")" ]; then res $c FAIL "collision mesh changed: before [$(key "$STB" | tr '\n' '|')] after [$(key "$STA" | tr '\n' '|')]"
      else res $c PASS "$(grep -a '^LANDSCAPE-MATERIAL\|^MATERIAL-COLOR-CHECK' "$ST" | cut -c1-200 | tr '\n' ' ') | $(key "$STA" | head -2 | tr '\n' '|')"; fi
      find "$MAPPORT_CONTENT/RecoveredMaps/$SCR" -maxdepth 1 \( -name "*_${M//-/_}_rg_*" -o -name "*${M//-/_}_rg_*" \) -delete 2>/dev/null
      [ "${KEEP:-0}" = 1 ] || rm -rf "$RT";;
    *) res $c FAIL "unknown case";;
  esac
done
[ "${KEEP:-0}" = 1 ] || rm -f "$DEST"
exit $rc
