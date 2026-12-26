#!/usr/bin/env bash
# test_mainloop_memgate.sh: run_editor_mainloop.sh starts its container THROUGH the memory gate: the child shell knows every helper of mapport_env.sh
# and hands the cap over.  2026-12-26: "mapport_mb: command not found", "MEMGATE refused: no memory cap given": no ticking-editor step ran on any host.
#   bash tools/batch59/test_mainloop_memgate.sh
set -u
R="$(cd "$(dirname "$0")/../.." && pwd)"; fail=0; T=$(mktemp -d); trap 'rm -rf "$T"' EXIT
ok() { if [ "$1" = 0 ]; then echo "ok   $2"; else echo "FAIL $2"; fail=$((fail+1)); fi; }
mkdir -p "$T/bin" "$T/w"
cat > "$T/bin/docker" <<'D'
#!/bin/sh
case "$1" in run) echo "$@" >> "$FAKE_RUNS"; echo quitting > "$FAKE_STATUS";; esac
exit 0
D
cat > "$T/bin/timeout" <<'D'
#!/bin/sh
shift; exec "$@"
D
cat > "$T/gate.py" <<'P'
import os, sys
open(os.environ["FAKE_GATE"], "a").write(" ".join(sys.argv[1:]) + "\n")
if sys.argv[1] == "reserve":
    mb = sys.argv[sys.argv.index("--mb") + 1]
    if not mb.isdigit() or int(mb) <= 0: sys.exit("MEMGATE refused: no memory cap given")
    print("tok1")
P
chmod +x "$T/bin/docker" "$T/bin/timeout"; : > "$T/s.py"
export FAKE_RUNS="$T/runs" FAKE_STATUS="$T/status" FAKE_GATE="$T/gate" PATH="$T/bin:$PATH"
export MAPPORT_UE=/x MAPPORT_CONTENT=/x MAPPORT_DATA=/x MAPPORT_UEHOME=/x MAPPORT_EDITOR_IMAGE=img MAPPORT_WORK="$T/w" MAPPORT_CPUS=2 MAPPORT_MEM=8g MAPPORT_MEMGATE=1 MAPPORT_MEMGATE_PY="$T/gate.py"
export MAPPORT_MIN_AVAIL_MB=0 MAPPORT_MEM_WAIT_S=0          # macOS has no /proc/meminfo
touch "$T/runs" "$T/gate" "$T/log"
out=$(bash "$R/run_editor_mainloop.sh" "$T/s.py" "$T/log" "$T/status" 2>&1)
if grep -q "command not found\|MEMGATE refused" "$T/log"; then ok 1 "a helper is missing: $(head -n 1 "$T/log")"; else ok 0 "no missing helper and no refusal in the step log"; fi
grep -q -- "reserve --mb 8192 " "$T/gate"; ok $? "the gate gets the cap in MB (8g = 8192)"
grep -q "^release tok1" "$T/gate"; ok $? "the reservation is given back"
grep -q -- "--memory 8g" "$T/runs"; ok $? "the container starts with that cap"
echo "$out" | grep -q "^rc=0 "; ok $? "rc=0 is reported"
grep -q '^export MAPPORT_MEMGATE_PY=' "$R/run_editor_mainloop.sh"; ok $? "the gate script is handed over by path"
echo "$fail failed"; [ "$fail" = 0 ]
