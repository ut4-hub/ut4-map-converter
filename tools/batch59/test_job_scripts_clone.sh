#!/usr/bin/env bash
# test_job_scripts_clone.sh: a job's script copy (job_scripts_make) holds level_sha.sh beside its stage_handoff.sh even when the clone checkout is old and has none (FR-8-Ball-v02: line 50, file missing).
set -u; R="$(cd "$(dirname "$0")/../.." && pwd)"; T=$(mktemp -d); trap 'rm -rf "$T"' EXIT; fail=0
ok() { if [ "$1" = 0 ]; then echo "PASS $2"; else echo "FAIL $2"; fail=1; fi; }
mkdir -p "$T/w" "$T/c"; echo x > "$T/w/level_sha.sh"; echo x > "$T/w/handoff_fresh.sh"; echo x > "$T/w/a.py"; echo x > "$T/c/stage_handoff.sh"; echo x > "$T/c/b.py"
. "$R/job_scripts.sh"; job_scripts_make "$T/w" "$T/c" "$T/t" >/dev/null 2>&1; ok $? "job_scripts_make runs"
[ -f "$T/t/clone/stage_handoff.sh" ] && [ -f "$T/t/clone/level_sha.sh" ] && [ -f "$T/t/clone/handoff_fresh.sh" ]; ok $? "clone copy: stage_handoff.sh with level_sha.sh and handoff_fresh.sh beside it"
echo "FR-X	d	0	0	0	why" > "$T/w/door_unlock.tsv"; job_scripts_make "$T/w" "$T/c" "$T/t" >/dev/null 2>&1; cmp -s "$T/w/door_unlock.tsv" "$T/t/work/door_unlock.tsv"; ok $? "the per-map list door_unlock.tsv is in the job's script folder"
exit $fail
