#!/usr/bin/env bash
# test_result_install.sh: result_install.sh decisions
set -u
R="$(cd "$(dirname "$0")/../.." && pwd)"; T=$(mktemp -d); trap 'rm -rf "$T"' EXIT; fail=0
ok() { if [ "$1" = 0 ]; then echo "PASS $2"; else echo "FAIL $2"; fail=1; fi; }
S="$R/result_install.sh"
mkdir -p "$T/f" "$T/w"; printf 'pakbytes\n' > "$T/pak"; PS=$(sha256sum "$T/pak" | cut -c1-64)
mk() { printf '{"pak_sha256":"%s","level_sha256":"x"}\n' "$1" > "$T/f/FR-X-blitz_gates.json"; echo "a" > "$T/f/FR-X-loss-ok.txt"; echo rep > "$T/f/FR-X_collguard_Linux.txt"
       ( cd "$T/f" && sha256sum FR-X-blitz_gates.json FR-X-loss-ok.txt FR-X_collguard_Linux.txt > FR-X-results.sha256 ); }
rm -f "$T/w/"*; mk "$PS"; v=$(bash "$S" FR-X "$T/f" "$T/w" "$T/pak"); [ $? = 0 ] && echo "$v" | grep -q INSTALLED && [ -s "$T/w/FR-X-blitz_gates.json" ] && [ -s "$T/w/FR-X-loss-ok.txt" ] && [ -s "$T/w/FR-X_collguard_Linux.txt" ]; ok $? "result for the installed pak: installed with loss list and report"
rm -f "$T/w/"*; mk "deadbeef$PS"; v=$(bash "$S" FR-X "$T/f" "$T/w" "$T/pak"); [ $? = 1 ] && echo "$v" | grep -q "installed pak is" && [ ! -e "$T/w/FR-X-blitz_gates.json" ]; ok $? "result for another pak: refused, nothing installed"
# an existing result for ANOTHER pak is not touched by a refused one
printf '{"pak_sha256":"newerpak"}\n' > "$T/w/FR-X-blitz_gates.json"; bash "$S" FR-X "$T/f" "$T/w" "$T/pak" >/dev/null; grep -q newerpak "$T/w/FR-X-blitz_gates.json"; ok $? "a result already there for a newer pak stays"
rm -f "$T/w/"*; mk "$PS"; echo changed >> "$T/f/FR-X-loss-ok.txt"; v=$(bash "$S" FR-X "$T/f" "$T/w" "$T/pak"); [ $? = 1 ] && echo "$v" | grep -q checksum && [ ! -e "$T/w/FR-X-blitz_gates.json" ]; ok $? "a file changed after the checksum list: refused"
rm -f "$T/w/"*; mk "$PS"; rm "$T/f/FR-X-results.sha256"; bash "$S" FR-X "$T/f" "$T/w" "$T/pak" >/dev/null; [ $? = 1 ]; ok $? "no checksum list: refused"
rm -f "$T/w/"*; mk "$PS"; printf '{"pak_sha256":"%s","k":1}\n' "$PS" > "$T/w/FR-X-blitz_gates.json"; touch -d '+1 hour' "$T/w/FR-X-blitz_gates.json" 2>/dev/null || touch -t 203001010000 "$T/w/FR-X-blitz_gates.json"; v=$(bash "$S" FR-X "$T/f" "$T/w" "$T/pak"); echo "$v" | grep -q KEPT && grep -q '"k":1' "$T/w/FR-X-blitz_gates.json"; ok $? "same pak, the result here is newer: kept"
rm -f "$T/f/"*; v=$(bash "$S" FR-X "$T/f" "$T/w" "$T/pak"); [ $? = 0 ] && echo "$v" | grep -q KEPT; ok $? "nothing came from the building host: nothing to do"
exit $fail
