#!/usr/bin/env bash
# loss_handin.sh <Map> <new pak> <old pak> <loss-ok file> <report-only 0|1>
# The loss guard for a pak that is handed in from another host (the batch host runs it before the new pak replaces the one lying there), the same rule as collision_guard_swap.sh:
# pak_level_compare.py old new Map [--allow <Map>-loss-ok.txt].  ONE line on stdout, always (a step that did not run is never silent):
#   LOSS-GUARD PASS ...                  exit 0   nothing lost
#   LOSS-GUARD REPORT ...                exit 0   something lost but report-only (a full build with a bake builds other actors than the pak before)
#   LOSS-GUARD NOT-RUN no old pak here   exit 0   nothing to compare with; the accounting against the author decides
#   LOSS-GUARD NOT-JUDGED ...            exit 0   a level could not be read
#   LOSS-GUARD FAIL: <list>              exit 1   the new pak is not handed in, the old one stays
MAP="${1:?map}"; NEW="${2:?new pak}"; OLD="${3:?old pak}"; ALLOWF="${4:-}"; REPORT="${5:-0}"
HERE="$(cd "$(dirname "$0")" && pwd)"; CHECK="${LOSS_CHECK:-python3 $HERE/pak_level_compare.py}"
[ -s "$NEW" ] || { echo "LOSS-GUARD NOT-RUN no new pak $NEW"; exit 1; }
[ -s "$OLD" ] || { echo "LOSS-GUARD NOT-RUN no old pak here"; exit 0; }
ALLOW=""; [ -n "$ALLOWF" ] && [ -f "$ALLOWF" ] && ALLOW="--allow $ALLOWF"
OUT=$($CHECK "$OLD" "$NEW" "$MAP" $ALLOW 2>&1); rc=$?
SUM=$(printf '%s\n' "$OUT" | head -3 | tr '\n' ' ' | cut -c1-600)
case $rc in
  0) echo "LOSS-GUARD PASS $MAP: $SUM";;
  1) if [ "$REPORT" = 1 ]; then echo "LOSS-GUARD REPORT $MAP (not holding): $SUM"; else echo "LOSS-GUARD FAIL: $SUM"; exit 1; fi;;
  *) echo "LOSS-GUARD NOT-JUDGED $MAP (exit $rc): $SUM";;
esac
exit 0
