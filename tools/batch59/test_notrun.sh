#!/usr/bin/env bash
# test_notrun.sh: a build step that did not run is never DONE (notrun.py, run_editor*.sh, mapport_docker, bq done --notrun).
#   bash tools/batch59/test_notrun.sh
set -u
R="$(cd "$(dirname "$0")/../.." && pwd)"; fail=0; T=$(mktemp -d); trap 'rm -rf "$T"' EXIT
ok() { if [ "$1" = 0 ]; then echo "ok   $2"; else echo "FAIL $2"; fail=$((fail+1)); fi; }
mkdir -p "$T/bin" "$T/w"
cat > "$T/bin/docker" <<'D'
#!/bin/sh
case "$1" in run) echo "$@" >> "$FAKE_RUNS"; [ -n "${FAKE_DOCKER_RC:-}" ] && exit "$FAKE_DOCKER_RC"; [ "${FAKE_NO_MARKER:-0}" = 1 ] || echo "${FAKE_MARKER:-done}" > "$FAKE_STATUS";; esac
exit 0
D
printf '#!/bin/sh\nshift; exec "$@"\n' > "$T/bin/timeout"
cat > "$T/gate.py" <<'P'
import os, sys
if sys.argv[1] == "reserve":
    if os.environ.get("FAKE_REFUSE") == "1": sys.exit("MEMGATE refused: not enough memory")
    print("tok1")
P
chmod +x "$T/bin/docker" "$T/bin/timeout"; : > "$T/s.py"; : > "$T/step_a.py"
export FAKE_RUNS="$T/runs" FAKE_STATUS="$T/status" PATH="$T/bin:$PATH"
export MAPPORT_UE=/x MAPPORT_CONTENT=/x MAPPORT_DATA=/x MAPPORT_UEHOME=/x MAPPORT_EDITOR_IMAGE=img MAPPORT_WORK="$T/w" MAPPORT_CPUS=2 MAPPORT_MEM=8g MAPPORT_MEMGATE=1 MAPPORT_MEMGATE_PY="$T/gate.py"
export MAPPORT_MIN_AVAIL_MB=0 MAPPORT_MEM_WAIT_S=0 MAPPORT_NOTRUN_PY="$R/notrun.py"
export MAPPORT_NOTRUN_FILE="$T/job.notrun"; NR="python3 $R/notrun.py"
touch "$T/runs"; : > "$MAPPORT_NOTRUN_FILE"
ed()  { MAPPORT_STATUS="$T/status" bash "$R/run_editor.sh" "$1" "$T/log" >/dev/null 2>&1 || true; }          # the callers' own "|| true"
edl() { MAPPORT_STATUS="$T/status" bash "$R/run_editor_mainloop.sh" "$1" "$T/log" "$T/status" >/dev/null 2>&1 || true; }

# 1. refused step, the job's rc would be 0: a line is left, the check fails
rm -f "$T/status"; FAKE_REFUSE=1 edl "$T/s.py"
$NR check >"$T/chk"; rc=$?; [ $rc = 1 ] && grep -q "STEP-NOT-RUN: s (the memory gate refused" "$T/chk"; ok $? "a refused start leaves 'step (reason)' and the check says so (rc=$rc)"
[ "$($NR names --kind infra)" = s ]; ok $? "it is an infrastructure refusal (no try)"
# 2. the same step runs again and succeeds: its line is gone
rm -f "$T/status"; edl "$T/s.py"; $NR check >/dev/null; ok $? "refused, then a successful retry of the same step: nothing left"
# 3. not started (docker rc 125 to 127)
rm -f "$T/status"; FAKE_DOCKER_RC=126 ed "$T/step_a.py"; [ "$($NR names --kind infra)" = step_a ]; ok $? "docker rc 126: recorded as not started"
rm -f "$T/status"; ed "$T/step_a.py"; $NR check >/dev/null; ok $? "and cleared by the next good run"
# 4. container ran, rc 0, but no done marker (also: a stale marker of an earlier run does not count)
rm -f "$T/status"; FAKE_NO_MARKER=1 ed "$T/step_a.py"; [ "$($NR names --kind step)" = step_a ]; ok $? "no status file written: recorded as step not run"
echo done > "$T/status"; sleep 0.02; FAKE_NO_MARKER=1 ed "$T/step_a.py"; [ "$($NR names --kind step)" = step_a ]; ok $? "a done marker from an EARLIER run does not count"
rm -f "$T/status"; FAKE_MARKER=working ed "$T/step_a.py"; [ "$($NR names --kind step)" = step_a ]; ok $? "a status file without done: recorded"
rm -f "$T/status"; ed "$T/step_a.py"; $NR check >/dev/null; ok $? "a good run clears it"
rm -f "$T/status"; FAKE_MARKER=quitting edl "$T/s.py"; $NR check >/dev/null; ok $? "ticking-loop leg with the quitting marker counts as run"
# 5. allowlisted step may pass, with its reason on show
rm -f "$T/status"; FAKE_NO_MARKER=1 ed "$T/step_a.py"
NOTRUN_ALLOW_EXTRA="step_a:soft by design" $NR check >/dev/null; ok $? "an allowlisted step does not fail the build"
NOTRUN_ALLOW_EXTRA="step_a:soft by design" $NR show | grep -q "allowed: soft by design"; ok $? "the allowlist reason is shown"
$NR check >/dev/null; [ $? = 1 ]; ok $? "without the allowlist entry the same line fails"
grep -q '^ALLOW = {' "$R/notrun.py" && ! grep -qE '^    "[A-Za-z0-9_]+": ' "$R/notrun.py"; ok $? "the shipped allowlist is empty (every editor step must run)"
: > "$MAPPORT_NOTRUN_FILE"
# 6. a gate that cannot find its script says so
rm -f "$T/status"; MAPPORT_MEMGATE_PY="$T/none.py" bash "$R/run_editor.sh" "$T/s.py" "$T/log" >/dev/null 2>&1; grep -q "MEMGATE-SKIPPED" "$T/log"; ok $? "missing mem_gate.py is named in the log"
: > "$MAPPORT_NOTRUN_FILE"
# 7. the lane side (bq done --notrun / --notrun-infra, notrun_not_done in test_auto.py) and the drivers
grep -q 'NRP" check' "$R/tools/batch59/reconvert_map.sh"; ok $? "reconvert_map.sh ends the build as failed on a line left (also with convert rc 0)"
grep -q 'MAPPORT_NOTRUN_FILE="$NRF"' "$R/tools/batch59/auto/lane.sh" && grep -q -- '--notrun' "$R/tools/batch59/auto/lane.sh"; ok $? "lane.sh hands the file down and passes the names to bq done"
! grep -n "no done marker" "$R/gates/blitz_gates.sh" | grep -q WARN; ok $? "blitz_gates.sh no longer calls a missing done marker a WARN"
# 8. every script the drivers start as an editor step with a status file writes a done marker (bsp_collision_probe.py did not: each full build with a bake would have ended as "not run")
bad=""; n=0
for s in $(cat "$R"/convert_map.sh "$R"/rebake.sh "$R"/tools/batch59/reconvert_map.sh "$R"/gates/blitz_gates.sh | grep MAPPORT_STATUS= | grep -v '^ *#' | grep -oE '[a-z_0-9]+\.py' | sort -u); do
  f=$(find "$R" -maxdepth 3 -name "$s" -not -path '*/.git/*' | head -n 1); [ -n "$f" ] || continue
  grep -q MAPPORT_STATUS "$f" || continue; n=$((n+1))
  grep -qE "[\"'](\\\\n)?(done|quitting)|\\\\ndone" "$f" || bad="$bad $s"
done
[ $n -ge 30 ] && [ -z "$bad" ]; ok $? "every editor step ($n) writes its done marker; without:${bad:- none}"
echo "$fail failed"; [ "$fail" = 0 ]
