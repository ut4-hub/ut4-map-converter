#!/usr/bin/env bash
# test_wronghost_stop.sh: a convert that ends with 29 (WRONG-HOST, convert_map.sh step 3.01) ends the lent worker's driver at once with 29: no rebake, although the level was saved;
# any other convert exit with a level goes on to the bake; and a failed build's log goes to the batch host before the results fetch (push_job_fp.sh).
set -u; R="$(cd "$(dirname "$0")/../.." && pwd)"; T=$(mktemp -d); trap 'rm -rf "$T"' EXIT; fail=0
ok() { if [ "$1" = 0 ]; then echo "PASS $2"; else echo "FAIL $2"; fail=1; fi; }
awk '/^cat > "\$RL_STATE\/driver.sh" <<.DRV.$/{f=1;next} /^DRV$/{f=0} f' "$R/tools/batch59/rootless/rootless_run_map.sh" > "$T/driver.sh"
[ -s "$T/driver.sh" ]; ok $? "driver text cut out of rootless_run_map.sh"
mkdir -p "$T/st" "$T/W" "$T/C/RecoveredMaps"; : > "$T/C/RecoveredMaps/M1.umap"
printf '#!/bin/bash\necho "convert called"; exit ${FAKE_RC:-0}\n' > "$T/bf.sh"; printf '#!/bin/bash\necho "REBAKE CALLED"; echo "LIGHTING OK" > "$MAPPORT_STATE_FILE"; exit 0\n' > "$T/W/rebake.sh"
drive() { ( export RL_BASE="$T" RL_STATE="$T/st" M=M1 W="$T/W" RL_ONLY=all MAPPORT_CONTENT="$T/C" MAPPORT_UE=x MAPPORT_CLONE_RUN="$T" FAKE_RC=$1 MAPPORT_STATE_FILE="$T/W/M1_rebake.status"; cp "$T/bf.sh" "$T/build_from_mapsrc.sh"; bash "$T/driver.sh" 2>&1 ); }
o=$(drive 29); rc=$?; [ $rc = 29 ] && ! echo "$o" | grep -q "REBAKE CALLED" && echo "$o" | grep -q "WRONG-HOST"; ok $? "convert exit 29 with a saved level: driver exit 29, no rebake"
o=$(drive 1); rc=$?; echo "$o" | grep -q "REBAKE CALLED"; ok $? "convert exit 1 with a level: goes on to the rebake (as before)"
grep -q "log of the failed build delivered to the batch host" "$R/tools/batch59/auto/push_job_fp.sh" && awk '/build ended rc=/{a=NR} /log of the failed build delivered/{b=NR} /stat_ok=0/{c=NR} END{exit !(a&&b>a&&c>b)}' "$R/tools/batch59/auto/push_job_fp.sh"; ok $? "push job: the failed build's log is delivered before the results fetch"
exit $fail
