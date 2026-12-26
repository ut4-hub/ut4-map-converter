#!/usr/bin/env bash
# test_bp_steps.sh: the shell part of the repair steps "bpactors" / "bplights" (rebake.sh, tools/batch59/reconvert_map.sh).  No editor.
set -uo pipefail
H="$(cd "$(dirname "$(readlink -f "$0")")" && pwd)"; F=0
ck() { if eval "$2"; then echo "ok   $1"; else echo "FAIL $1"; F=$((F+1)); fi; }
# 1. reconvert repair mode composes the step list: unchanged by default, extended only by the two switches
line=$(grep -m1 'local steps=volumes' "$H/tools/batch59/reconvert_map.sh"); [ -n "$line" ] || { echo "FAIL no steps line in reconvert_map.sh"; exit 1; }
steps() { ( unset REPAIR_BPACTORS REPAIR_BPLIGHTS; eval "$1"; eval "${line#*local }"; echo "$steps" ); }
ck "default repair steps are still volumes" '[ "$(steps ":")" = volumes ]'
ck "REPAIR_BPACTORS=1 adds bpactors only" '[ "$(steps "REPAIR_BPACTORS=1")" = volumes,bpactors ]'
ck "both switches: bpactors before bplights" '[ "$(steps "REPAIR_BPACTORS=1; REPAIR_BPLIGHTS=1")" = volumes,bpactors,bplights ]'
ck "REPAIR_SKYCUBE=1 adds the skymat step after the others" '[ "$(steps "REPAIR_BPACTORS=1; REPAIR_SKYCUBE=1")" = volumes,bpactors,skymat ]'
ck "skymat has its block in rebake.sh and the leg is installed by name" 'grep -q "^if has skymat" "$H/rebake.sh" && [ -f "$H/repair_sky_material.py" ]'
ck "REPAIR_BPLIGHTS=1 alone" '[ "$(steps "REPAIR_BPLIGHTS=1")" = volumes,bplights ]'
# 2. rebake.sh: off by default, no bake needed, nav rebuilds
ck "default STEPS line names neither step" '! grep -m1 "^STEPS=" "$H/rebake.sh" | grep -q "bp"'
ck "bpactors / bplights are not level-changing-without-bake steps (LVL loop)" '! grep -m1 "^for s in lights volumes prep" "$H/rebake.sh" | grep -q bp'
ck "the nav step rebuilds after them" 'grep -q "has bpactors || has bplights" "$H/rebake.sh"'
ck "bpactors runs before bplights" '[ "$(grep -n "^if has bpactors" "$H/rebake.sh" | cut -d: -f1)" -lt "$(grep -n "^if has bplights" "$H/rebake.sh" | cut -d: -f1)" ]'
ck "bpactors runs the leg with MAPPORT_BPACTORS_LIT=1" 'grep -q "MAPPORT_BPACTORS_LIT=1" "$H/rebake.sh"'
ck "both guard lines reach the status (BUILDWARN_RE names)" 'grep -q "BP-ACTOR-CHECK" "$H/rebake.sh" && grep -q "BP-LIGHT-CHECK" "$H/rebake.sh" && echo "BP-ACTOR-CHECK FAIL x" | grep -qE "[A-Z0-9-]+-CHECK FAIL" && echo "BP-LIGHT-CHECK FAIL x" | grep -qE "[A-Z0-9-]+-CHECK FAIL"'
ck "repair_bp_lights deletes RESTORED_ actors only when they are SpotLight actors (the prefix is used by every placing leg)" 'grep -q "startswith(\"RESTORED_\") and isinstance(a, unreal.SpotLight)" "$H/repair_bp_lights.py"'
ck "the SKY-ACTOR-CHECK line reaches the build log and the repair status" 'grep -q "SKY-ACTOR-CHECK" "$H/convert_map.sh" && grep -q "SKY-ACTOR-CHECK" "$H/rebake.sh" && echo "SKY-ACTOR-CHECK FAIL a: 1 of 2 components" | grep -qE "[A-Z0-9-]+-CHECK FAIL"'
ck "REPAIR_SKYCUBE is off by default and stops on a bundle without cubemaps" 'grep -q "REPAIR_SKYCUBE:-0" "$H/tools/batch59/reconvert_map.sh" && grep -q "has no cubemaps" "$H/tools/batch59/reconvert_map.sh" && grep -q "CUBEMAP-CHECK OK" "$H/tools/batch59/reconvert_map.sh"'
bash -n "$H/rebake.sh" && bash -n "$H/tools/batch59/reconvert_map.sh" || F=$((F+1))
echo "$F failed"; exit $((F>0))
