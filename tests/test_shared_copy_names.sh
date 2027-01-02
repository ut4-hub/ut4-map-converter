#!/usr/bin/env bash
# test_shared_copy_names.sh: the pak step's name rule for shared collision copies (rebake.sh, SHARED-COPY-CHECK).
HERE="$(cd "$(dirname "$0")" && pwd)"; RSP=$(mktemp); trap 'rm -f "$RSP"' EXIT
line=$(grep -E '^    UNHASHED=' "$HERE/../convert/rebake.sh")
run(){ printf '"/x" "../../../UnrealTournament/Content/RecoveredMaps/CollFix/%s.uasset"\n' "$@" > "$RSP"; eval "$line"; printf '%s' "$UNHASHED"; }
ok=0
[ -z "$(run SM_A_0123abcd SM_B_0123abcd0123abcd SM_C_0123abcd__CTF-Some-Map_v2)" ] || { echo "FAIL hashed names refused"; ok=1; }
[ "$(run SM_Sheet_500 SM_A_0123abcd Barrel_01)" = "Barrel_01 SM_Sheet_500 " ] || { echo "FAIL unhashed names not listed: $(run SM_Sheet_500 SM_A_0123abcd Barrel_01)"; ok=1; }
[ $ok = 0 ] && echo OK; exit $ok
