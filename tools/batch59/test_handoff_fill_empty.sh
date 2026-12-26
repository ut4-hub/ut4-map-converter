#!/bin/bash
# test_handoff_fill_empty.sh: empty stock placeholders are filled or taken out, full files stay, an empty package of the map itself stops the hand-off
R=$(cd "$(dirname "$0")/../.." && pwd); T=$(mktemp -d); F=0; ok() { if [ "$1" = 0 ]; then echo "PASS $2"; else echo "FAIL $2"; F=1; fi; }
mkdir -p "$T/h/Content/StarterContent/M" "$T/h/Content/RecoveredMaps" "$T/s/StarterContent/M"
echo stock > "$T/s/StarterContent/M/a.uasset"; echo stock > "$T/s/StarterContent/M/full.uasset"; echo own > "$T/h/Content/StarterContent/M/full.uasset"; echo l > "$T/h/Content/RecoveredMaps/X.umap"
: > "$T/h/Content/StarterContent/M/a.uasset"; : > "$T/h/Content/StarterContent/M/nostock.uasset"
o=$(bash "$R/handoff_fill_empty.sh" "$T/h" "$T/s"); rc=$?
[ $rc = 0 ] && [ "$(cat "$T/h/Content/StarterContent/M/a.uasset")" = stock ]; ok $? "an empty stock file gets the stock content"
[ ! -e "$T/h/Content/StarterContent/M/nostock.uasset" ]; ok $? "an empty file without a stock copy is taken out"
[ "$(cat "$T/h/Content/StarterContent/M/full.uasset")" = own ]; ok $? "a file with content is never replaced"
echo "$o" | grep -q "EMPTY-ASSETS OK 2"; ok $? "the count is printed"
: > "$T/h/Content/RecoveredMaps/X.umap"; bash "$R/handoff_fill_empty.sh" "$T/h" "$T/s" >/dev/null; [ $? = 4 ]; ok $? "an empty package of the map itself: exit 4"
grep -q 'handoff_fill_empty.sh' "$R/stage_handoff.sh"; ok $? "stage_handoff.sh calls it before SHA256SUMS"
exit $F
