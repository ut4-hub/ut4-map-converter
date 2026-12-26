#!/usr/bin/env bash
# test_ddc_private_mac.sh: the Mac cook's job-own shared-store folder (mac_cook_pak.sh): links to everything of the share except the two collision buckets, which are empty folders; no Zen layer in the graph.
HERE="$(cd "$(dirname "$0")" && pwd)"; R="$HERE/../.."; T=$(mktemp -d); trap 'rm -rf "$T"' EXIT; fail=0
ok() { if eval "$2"; then echo "PASS $1"; else echo "FAIL $1"; fail=1; fi; }
DDC="$T/share"; S="$T/s"; MAP=FR-X; mkdir -p "$DDC/Buckets/StaticMesh" "$DDC/Buckets/LegacyNavCollision" "$DDC/Buckets/LegacyChaosGeometryData" "$DDC/Buckets/LegacyTEXTURE" "$DDC/Content" "$S"; : > "$DDC/.ut4-ddc"
echo wrong > "$DDC/Buckets/LegacyNavCollision/rec"; echo ok > "$DDC/Buckets/StaticMesh/rec"
sed -n '/^DDC_GRAPH=/,/^else say "DDC-COLLISION shared/p' "$R/mac_cook_pak.sh" > "$T/blk.sh"; echo ' fi' >> "$T/blk.sh"
run() { ( say() { echo "$*"; }; . "$T/blk.sh"; echo "GRAPH=$DDC_GRAPH USE=$DDC_USE PRIV=$DDC_PRIV"; ls -A "$DDC_USE/Buckets/LegacyNavCollision" | wc -l | tr -d " "; cat "$DDC_USE/Buckets/StaticMesh/rec"; ls -A "$DDC_USE" ) 2>&1; }
o=$(UT4_DDC_COLLISION=private; export UT4_DDC_COLLISION; run)
ok "private: line DDC-COLLISION private <job folder>" 'echo "$o" | grep -q "^DDC-COLLISION private $S/ddc-private-FR-X"'
ok "private: graph has no Zen layer" 'echo "$o" | grep -q "GRAPH=(ProjectPak,EnginePak,Shared) "'
ok "private: the wrong record is not visible (0 files in the collision bucket), shader/mesh data are" 'echo "$o" | grep -qx "0" && echo "$o" | grep -qx "ok"'
ok "private: marker and Content are linked" 'echo "$o" | grep -qx ".ut4-ddc" && echo "$o" | grep -qx "Content"'
ok "private: the share itself is untouched (record still there, no job file in it)" '[ -f "$DDC/Buckets/LegacyNavCollision/rec" ] && [ -z "$(find "$DDC" -newer "$T/blk.sh" -type f)" ]'
o=$(UT4_DDC_COLLISION=shared run); ok "shared: old graph, line DDC-COLLISION shared" 'echo "$o" | grep -q "^DDC-COLLISION shared $DDC" && echo "$o" | grep -q "ZenLocal,ZenShared"'
ok "the cook command uses the variables" 'grep -q -- "\"-DDC=\$DDC_GRAPH\" -SharedDataCachePath=\"\$DDC_USE\"" "$R/mac_cook_pak.sh"'
exit $fail
