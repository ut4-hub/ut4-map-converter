#!/usr/bin/env bash
# test_fp_import_check.sh: fp_import_check.py refuses a script set whose module is missing (2026-12: qa_gate.py -> qa_rules.py was not in a lent worker's copy)
set -u
HERE="$(cd "$(dirname "$0")" && pwd)"; T=$(mktemp -d); trap 'rm -rf "$T"' EXIT; fail=0
ok() { echo "PASS $1"; }; bad() { echo "FAIL $1"; fail=1; }
mkdir -p "$T/gates"
printf 'import os, json\nimport qa_rules\nfrom unreal import x\n' > "$T/qa_gate.py"
out=$(python3 -I "$HERE/fp_import_check.py" "$T" 2>&1); rc=$?
[ $rc = 1 ] && echo "$out" | grep -q "qa_gate.py imports qa_rules" && ok "qa_gate.py without qa_rules.py: refused, names the module" || bad "missing module not found (rc=$rc: $out)"
printf 'X = 1\n' > "$T/qa_rules.py"
python3 -I "$HERE/fp_import_check.py" "$T" > /dev/null 2>&1 && ok "with qa_rules.py: passes" || bad "complete set refused"
printf 'import os\ntry:\n    import not_there_anywhere\nexcept ImportError:\n    pass\ndef f():\n    import also_not_there\n' > "$T/opt.py"
python3 -I "$HERE/fp_import_check.py" "$T" > /dev/null 2>&1 && ok "optional (try) and function-level imports are not counted" || bad "optional import refused"
printf 'import helper_in_gates\n' > "$T/uses_gate.py"; printf 'Y = 2\n' > "$T/gates/helper_in_gates.py"
python3 -I "$HERE/fp_import_check.py" "$T" > /dev/null 2>&1 && ok "a module of gates/ resolves" || bad "gates/ module not resolved"
bash -n "$HERE/fp_sync.sh" && ok "fp_sync.sh parses" || bad "fp_sync.sh syntax"
exit $fail
