#!/usr/bin/env bash
# collision_guard_swap.sh <Map> <Platform> <new pak> <final pak> <report file>
# The collision guard and the swap of rebake.sh's pak step.  The new pak is written under another name; the final pak (the old one, if any) is not touched until the check has run:
#   guard 0 (pass)        new pak is renamed over the final name; marker <final>.collision-not-judged removed.          exit 0
#   guard 3 (not judged)  new pak is renamed over the final name, marker <final>.collision-not-judged written;          exit 3  (the build is finished, the release is held)
#   guard 1 (FAIL)        new pak stays aside as <final>.COLLISION-GUARD-FAIL, the old pak is not touched;              exit 1
#   anything else / crash new pak stays aside as <final>.UNCHECKED, the old pak is not touched;                         exit 2
# A kill anywhere leaves the old pak under the final name (rename is the only step that changes it) and the new pak under its own name.
# The checker is "$CC_CHECK" (default: python3 cc_check.py next to this script); a stand-in can be set for tests.
MAP="${1:?map}"; PLAT="${2:?platform}"; NEW="${3:?new pak}"; FINAL="${4:?final pak}"; REP="${5:?report file}"
HERE="$(cd "$(dirname "$0")" && pwd)"; CHECK="${CC_CHECK:-python3 $HERE/cc_check.py}"
[ -s "$NEW" ] || { echo "COLLISION-GUARD $PLAT DID NOT RUN: no new pak $NEW"; exit 2; }
rm -f "$FINAL.COLLISION-GUARD-FAIL" "$FINAL.UNCHECKED"
T0=$(date +%s); CCC_TMP="${CCC_TMP:-$(dirname "$REP")}" $CHECK --map "$MAP" --pak "$NEW" --guard -v > "$REP" 2>&1; rc=$?; S=$(( $(date +%s) - T0 ))
# loss guard: the old pak under the final name against the new one (pak_level_compare.py): a class with fewer exports, a mesh actor gone or a mesh component left without a mesh = FAIL (old pak stays, new one aside as
# .LOSS-GUARD-FAIL); navigation counts and replaced meshes are only reported; a level that cannot be read is not judged.  <Map>-loss-ok.txt (MAPPORT_WORK, written by the repair steps through loss_ok.py, emptied at each job start) names what they removed on purpose.  No old pak = nothing to compare.
LOSSCHK="${LOSS_CHECK:-python3 $HERE/pak_level_compare.py}"; rm -f "$FINAL.LOSS-GUARD-FAIL"; LRC=0
if [ "${MAPPORT_LOSS_GUARD:-1}" = 1 ] && [ -s "$FINAL" ] && { [ $rc -eq 0 ] || [ $rc -eq 3 ]; }; then
  ALLOW=""; [ -f "${MAPPORT_WORK:-.}/$MAP-loss-ok.txt" ] && ALLOW="--allow ${MAPPORT_WORK:-.}/$MAP-loss-ok.txt"
  $LOSSCHK "$FINAL" "$NEW" "$MAP" $ALLOW > "$REP.loss" 2>&1; LRC=$?
  { echo "LOSS-GUARD (old pak against the new one):"; cat "$REP.loss"; } >> "$REP"
  if [ $LRC -eq 1 ] && [ "${MAPPORT_LOSS_REPORT_ONLY:-0}" = 1 ]; then      # a full build (with a bake) may build fewer or other actors than the pak before: reported, not holding
    echo "LOSS-GUARD REPORT $PLAT (full build, not holding): $(head -3 "$REP.loss" | tr '\n' ' ' | cut -c1-600) -- full list $REP.loss"; LRC=0
  fi
  if [ $LRC -eq 1 ]; then
    mv -f "$NEW" "$FINAL.LOSS-GUARD-FAIL"; echo "LOSS-GUARD FAIL $PLAT: $(head -3 "$REP.loss" | tr '\n' ' ' | cut -c1-600) -- full list $REP.loss; the new pak is $FINAL.LOSS-GUARD-FAIL, the old pak stays"; exit 1
  elif [ $LRC -ne 0 ] && [ $rc -eq 0 ]; then rc=3; fi         # could not be read: not judged
fi
# account of the build (report only, never changes rc): every actor/component/mesh/script of the author's dump against the NEW pak's level -> one ACCOUNT line and <work>/<Map>-account.tsv; MAPPORT_ACCOUNT=0 off
AW="$(dirname "$REP")"
if [ "${MAPPORT_ACCOUNT:-1}" = 1 ] && [ "$PLAT" = Linux ] && [ -s "$AW/$MAP-actors.json" ] && [ -f "$HERE/map_account.py" ]; then
  _lc=""; [ -s "$AW/$MAP-lvlcalls.json" ] && _lc="--lvlcalls $AW/$MAP-lvlcalls.json"
  python3 "$HERE/map_account.py" "$MAP" --work "$AW" --pak "$NEW" --tsv "$AW/$MAP-account.tsv" $_lc 2>/dev/null | grep -a '^ACCOUNT ' || echo "ACCOUNT $MAP: NOT RUN (no readable level or dump)"
fi
case $rc in
  0) mv -f "$NEW" "$FINAL" && rm -f "$FINAL.collision-not-judged" && echo "COLLISION-GUARD $PLAT PASS (${S}s): $(head -1 "$REP")" || { echo "COLLISION-GUARD $PLAT DID NOT RUN: rename failed"; exit 2; }; exit 0;;
  3) : > "$FINAL.collision-not-judged" && mv -f "$NEW" "$FINAL" && echo "COLLISION-GUARD NOT-JUDGED $PLAT (${S}s): $(head -2 "$REP" | tr '\n' ' ' | cut -c1-600) -- build finished, release held (marker $FINAL.collision-not-judged)" || { echo "COLLISION-GUARD $PLAT DID NOT RUN: rename failed"; exit 2; }; exit 3;;
  1) mv -f "$NEW" "$FINAL.COLLISION-GUARD-FAIL"; echo "COLLISION-GUARD FAIL $PLAT (${S}s): $(head -2 "$REP" | tr '\n' ' ' | cut -c1-600) -- full list $REP; the new pak is $FINAL.COLLISION-GUARD-FAIL, the old pak stays"; exit 1;;
  *) mv -f "$NEW" "$FINAL.UNCHECKED"; echo "COLLISION-GUARD $PLAT DID NOT RUN (check exit $rc): the new pak is $FINAL.UNCHECKED, the old pak stays -- see $REP"; exit 2;;
esac
