#!/usr/bin/env bash
# test_prep_cap.sh: the prep cap of rebake.sh: a MAPPORT_PREP_MEM that is SET (the queue row's) is the first try even when the lane's cap (MAPPORT_MEM) is 16g or more;
# unset: the first try stays the lane's cap.
set -u; R="$(cd "$(dirname "$0")/../.." && pwd)"; T=$(mktemp -d); trap 'rm -rf "$T"' EXIT; fail=0
ok() { if [ "$1" = 0 ]; then echo "PASS $2"; else echo "FAIL $2"; fail=1; fi; }
awk '/^  PREP_FIRST="\$MAPPORT_MEM"$/{f=1} f&&/^  \[ "\$PREP_FIRST" = "\$MAPPORT_MEM" \] \|\| bake_lock$/{exit} f' "$R/rebake.sh" > "$T/cut.sh"
[ "$(wc -l < "$T/cut.sh")" -ge 5 ]; ok $? "the prep cap lines cut out of rebake.sh"
run() { ( W="$T"; MAP=M; say() { echo "$*"; }; unset MAPPORT_PREP_MEM; eval "$1"; . "$T/cut.sh"; echo "FIRST=$PREP_FIRST" ); }
o=$(run 'MAPPORT_MEM=16g; MAPPORT_PREP_MEM=24g'); echo "$o" | grep -q "FIRST=24g"; ok $? "lane cap 16g, row cap 24g: first try 24g"
o=$(run 'MAPPORT_MEM=16g'); echo "$o" | grep -q "FIRST=16g"; ok $? "no row cap: the lane's 16g"
o=$(run 'MAPPORT_MEM=32g; MAPPORT_PREP_MEM=24g'); echo "$o" | grep -q "FIRST=32g"; ok $? "row cap below the lane's: the lane's cap stays"
exit $fail
