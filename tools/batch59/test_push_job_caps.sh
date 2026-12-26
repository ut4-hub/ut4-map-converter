#!/usr/bin/env bash
# test_push_job_caps.sh: batch59_push_job.sh sends the job's own memory settings to the host (2026-12-26: TheObservatory, FINISH_STEP_MEM=16g, ran with the host's 7/12 GB)
set -u
HERE="$(cd "$(dirname "$0")" && pwd)"; fail=0
ok() { echo "PASS $1"; }; bad() { echo "FAIL $1"; fail=1; }
src=$(awk '/^capenv\(\)/{p=1} p{print} /^henv\(\)/{exit}' "$HERE/batch59_push_job.sh")
[ -n "$src" ] || { bad "capenv/henv not found"; exit 1; }
t() { ( BD=/x WID=3; eval "$src"; unset FINISH_MEM FINISH_STEP_MEM FINISH_BAKE_MEM MAPPORT_MULTI_LEGS; eval "$1"; henv "echo go" ); }
o=$(t 'export FINISH_STEP_MEM=16g'); echo "$o" | grep -q "MAPPORT_MEM=16g" && ! echo "$o" | grep -q "MAPPORT_BAKE_MEM" && ok "FINISH_STEP_MEM=16g reaches the host as MAPPORT_MEM" || bad "step cap: $o"
o=$(t 'export FINISH_BAKE_MEM=20g'); echo "$o" | grep -q "MAPPORT_BAKE_MEM=20g" && ! echo "$o" | grep -q " MAPPORT_MEM=" && ok "FINISH_BAKE_MEM=20g reaches the host as MAPPORT_BAKE_MEM" || bad "bake cap: $o"
o=$(t 'export FINISH_MEM=34g'); echo "$o" | grep -q "MAPPORT_MEM=34g MAPPORT_BAKE_MEM=34g" && ok "FINISH_MEM=34g: both" || bad "both: $o"
o=$(t 'export FINISH_MEM=34g FINISH_STEP_MEM=20g'); echo "$o" | grep -q "MAPPORT_BAKE_MEM=34g MAPPORT_MEM=20g" && ok "a step cap beats FINISH_MEM for the steps (later export wins)" || bad "mixed: $o"
o=$(t ':'); ! echo "$o" | grep -q "MAPPORT_MEM=\|MAPPORT_BAKE_MEM" && ok "nothing set: the host's own caps stay" || bad "nothing: $o"
o=$(t "export FINISH_STEP_MEM='16g;touch /tmp/x'"); ! echo "$o" | grep -q "touch" && ok "a value that is not <n>g is not sent" || bad "injection: $o"
exit $fail
