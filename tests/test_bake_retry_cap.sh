#!/usr/bin/env bash
# The second light bake after a memory kill runs with as big a cap as the host has room for, not only with 1.5 times the first.   bash tests/test_bake_retry_cap.sh
HERE="$(cd "$(dirname "$0")" && pwd)"; fail=0
eval "$(grep -E '^  bake_retry_cap\(\)' "$HERE/../convert/rebake.sh")"
ok() { if [ "$2" = "$3" ]; then echo "PASS $1"; else echo "FAIL $1: $2, want $3"; fail=1; fi; }
ok "the full step when it fits" "$(bake_retry_cap 24 16 40000)" 24
ok "as much as fits when the full step does not" "$(bake_retry_cap 24 16 25722)" 19
ok "no second try without a bigger cap" "$(bake_retry_cap 24 16 22000)" 16
exit $fail
