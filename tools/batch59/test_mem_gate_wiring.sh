#!/usr/bin/env bash
# test_mem_gate_wiring.sh: mapport_docker asks the memory gate before every container start and drops the reservation afterwards (a stub docker, fake host numbers)
HERE="$(cd "$(dirname "$0")" && pwd)"; R="$HERE/../.."; T=$(mktemp -d); fail=0
mkdir -p "$T/bin"; printf '#!/bin/sh\necho "$@" >> %s/docker.calls\nexit ${STUB_RC:-0}\n' "$T" > "$T/bin/docker"; chmod +x "$T/bin/docker"
export PATH="$T/bin:$PATH" MEMGATE_DIR="$T/mg" MEMGATE_FAKE_TOTAL_MB=40000 MEMGATE_FAKE_AVAIL_MB=40000 MEMGATE_POLL_S=0.2 MEMGATE_MAX_WAIT_S=1
export MAPPORT_UE=/x MAPPORT_CONTENT=/x MAPPORT_DATA=/x MAPPORT_UEHOME=/x MAPPORT_EDITOR_IMAGE=img MAPPORT_CPUS=2
ok() { if eval "$2"; then echo "PASS $1"; else echo "FAIL $1"; fail=1; fi; }
run() { ( . "$R/mapport_env.sh" 2>/dev/null; MAPPORT_MEM=$1 mapport_docker ut4-test x ) >/dev/null 2>"$T/err"; }
STUB_RC=0 run 20g; ok "a 20g start goes through the gate and reaches docker run" 'grep -q "run --rm --name ut4-test" "$T/docker.calls"'
ok "the reservation is gone after the container ended" '[ -z "$(ls "$T/mg/res" 2>/dev/null)" ]'
STUB_RC=7 run 20g; rc=$?; ok "the container's own exit code is kept (7)" '( . "$R/mapport_env.sh" 2>/dev/null; STUB_RC=7 MAPPORT_MEM=20g mapport_docker ut4-test x >/dev/null 2>&1; [ $? = 7 ] )'
ok "and its reservation is gone as well" '[ -z "$(ls "$T/mg/res" 2>/dev/null)" ]'
: > "$T/docker.calls"; run 39g; ok "a start that can never fit (39g on 40000-8192 MB) never reaches docker run" '! grep -q "run --rm" "$T/docker.calls"'
L="$HERE/auto/lane.sh"
ok "lane.sh reserves for the job, hands MEMGATE_JOB to its steps and releases after the job" 'grep -q "reserve --kind job --job" "$L" && grep -q "export MEMGATE_JOB=" "$L" && grep -q "mem_gate.py\" release \"\$MGJ\"\|\$MGPY\" release" "$L"'
F="$HERE/auto/fp_sync.sh"
ok "fp_sync.sh also installs the worker's rootless/ scripts (parse-checked, renamed into place, logged)" 'grep -q "tools/batch59/rootless/" "$F" && grep -q "rootless/\\\\\$f does not parse" "$F" && grep -q "\\.sh\\.new\\.sync\\|\\.new\\.sync && mv rootless" "$F"'
exit $fail
