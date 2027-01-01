#!/usr/bin/env bash
# test_job_scripts_clone.sh: a job's script copy (job_scripts_make) holds level_sha.sh beside its stage_handoff.sh even when the clone checkout is old and has none (FR-8-Ball-v02: line 50, file missing).
set -u; R="$(cd "$(dirname "$0")/../.." && pwd)"; T=$(mktemp -d); trap 'rm -rf "$T"' EXIT; fail=0
ok() { if [ "$1" = 0 ]; then echo "PASS $2"; else echo "FAIL $2"; fail=1; fi; }
mkdir -p "$T/w" "$T/c"; echo x > "$T/w/level_sha.sh"; echo x > "$T/w/handoff_fresh.sh"; echo x > "$T/w/a.py"; echo x > "$T/c/stage_handoff.sh"; echo x > "$T/c/b.py"
. "$R/job_scripts.sh"; job_scripts_make "$T/w" "$T/c" "$T/t" >/dev/null 2>&1; ok $? "job_scripts_make runs"
[ -f "$T/t/clone/stage_handoff.sh" ] && [ -f "$T/t/clone/level_sha.sh" ] && [ -f "$T/t/clone/handoff_fresh.sh" ]; ok $? "clone copy: stage_handoff.sh with level_sha.sh and handoff_fresh.sh beside it"
echo "FR-X	d	0	0	0	why" > "$T/w/door_unlock.tsv"; job_scripts_make "$T/w" "$T/c" "$T/t" >/dev/null 2>&1; cmp -s "$T/w/door_unlock.tsv" "$T/t/work/door_unlock.tsv"; ok $? "the per-map list door_unlock.tsv is in the job's script folder"
# a hand-off: handoff_own_packages.py runs from the clone copy, so every module of ours that it imports must be there too (pak_list, 2026-12-31)
rm -rf "$T/w" "$T/c"; mkdir -p "$T/w" "$T/c"; cp "$R/handoff_own_packages.py" "$R/pak_list.py" "$T/w/"; echo x > "$T/w/a.sh"; echo x > "$T/c/stage_handoff.sh"; echo x > "$T/c/b.py"; echo x > "$T/c/b.sh"; job_scripts_make "$T/w" "$T/c" "$T/t" >/dev/null 2>&1
(cd "$T" && python3 -I -c 'import sys; sys.path.insert(0, sys.argv[1]); import handoff_own_packages, pak_list' "$T/t/clone"); ok $? "clone copy: handoff_own_packages.py imports what it needs from its own folder"
exit $fail
