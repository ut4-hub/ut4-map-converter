#!/usr/bin/env bash
# push_job_fp.sh --setcheck: the installed script set of a lent worker is whole (SC defined, leg_done defined) and the core files are the ones install.log says; broken = exit 3 with the file named.  Offline (ssh runs here).
set -u; R="$(cd "$(dirname "$0")/../.." && pwd)"; T=$(mktemp -d); trap 'rm -rf "$T"' EXIT; fail=0
ok() { if [ "$1" = 0 ]; then echo "PASS $2"; else echo "FAIL $2"; fail=1; fi; }
mkdir -p "$T/bin" "$T/base/w9/work-mapport"; cat > "$T/bin/ssh" <<'FS'
#!/bin/bash
while [ "${1:-}" = -o ]; do shift 2; done; [ "${1:-}" = -n ] && shift; shift; exec bash -c "$*"
FS
chmod +x "$T/bin/ssh"; W="$T/base/w9/work-mapport"
printf 'SC="${MAPPORT_SCRIPTS:-$MAPPORT_WORK}"\n' > "$W/mapport_env.sh"; printf 'leg_done() { :; }\n' > "$W/rebake.sh"
h() { shasum -a 256 "$1" | cut -c1-16; }
printf '2026-12-26T00:00:00Z\tabc123\tmapport_env.sh\t%s\tx\n2026-12-26T00:00:00Z\tabc123\trebake.sh\t%s\tx\n2026-12-26T00:00:00Z\tabc123\t(sync: 2 file(s) changed)\t-\tx\n' "$(h "$W/mapport_env.sh")" "$(h "$W/rebake.sh")" > "$W/install.log"
run() { PATH="$T/bin:$PATH" FP_SSH=x FP_BASE="$T/base" bash "$R/tools/batch59/auto/push_job_fp.sh" --setcheck 9 2>&1; }
o=$(run); rc=$?; [ $rc = 0 ] && echo "$o" | grep -q "set ok: abc123"; ok $? "whole set: exit 0"
printf 'echo changed\n' >> "$W/rebake.sh"; o=$(run); rc=$?; [ $rc = 3 ] && echo "$o" | grep -q "rebake.sh(installed"; ok $? "a core file that is not the one install.log says: exit 3, file named"
printf 'leg_done() { :; }\n' > "$W/rebake.sh"; printf 'X=1\n' > "$W/mapport_env.sh"; printf '2026-12-26T00:00:01Z\tabc123\tmapport_env.sh\t%s\tx\n' "$(h "$W/mapport_env.sh")" >> "$W/install.log"; printf '2026-12-26T00:00:01Z\tabc123\trebake.sh\t%s\tx\n' "$(h "$W/rebake.sh")" >> "$W/install.log"
o=$(run); rc=$?; [ $rc = 3 ] && echo "$o" | grep -q "no SC="; ok $? "mapport_env.sh without SC= : exit 3"
exit $fail
