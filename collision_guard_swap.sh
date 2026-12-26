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
case $rc in
  0) mv -f "$NEW" "$FINAL" && rm -f "$FINAL.collision-not-judged" && echo "COLLISION-GUARD $PLAT PASS (${S}s): $(head -1 "$REP")" || { echo "COLLISION-GUARD $PLAT DID NOT RUN: rename failed"; exit 2; }; exit 0;;
  3) : > "$FINAL.collision-not-judged" && mv -f "$NEW" "$FINAL" && echo "COLLISION-GUARD NOT-JUDGED $PLAT (${S}s): $(head -2 "$REP" | tr '\n' ' ' | cut -c1-600) -- build finished, release held (marker $FINAL.collision-not-judged)" || { echo "COLLISION-GUARD $PLAT DID NOT RUN: rename failed"; exit 2; }; exit 3;;
  1) mv -f "$NEW" "$FINAL.COLLISION-GUARD-FAIL"; echo "COLLISION-GUARD FAIL $PLAT (${S}s): $(head -2 "$REP" | tr '\n' ' ' | cut -c1-600) -- full list $REP; the new pak is $FINAL.COLLISION-GUARD-FAIL, the old pak stays"; exit 1;;
  *) mv -f "$NEW" "$FINAL.UNCHECKED"; echo "COLLISION-GUARD $PLAT DID NOT RUN (check exit $rc): the new pak is $FINAL.UNCHECKED, the old pak stays -- see $REP"; exit 2;;
esac
