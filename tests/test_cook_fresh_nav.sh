#!/usr/bin/env bash
# The cook starts with an empty private navigation collision bucket: an editor step before it can leave an empty stub there, and the cook would ship it (collision guard
# "NAV: <mesh> EMPTY").   bash tests/test_cook_fresh_nav.sh
HERE="$(cd "$(dirname "$0")" && pwd)"; R="$HERE/.."; T=$(mktemp -d); fail=0
trap 'rm -rf "$T"' EXIT
ok() { if eval "$2"; then echo "PASS $1"; else echo "FAIL $1"; fail=1; fi; }
export MAPPORT_DATA="$T/data"
. "$R/lib/mapport_env.sh" >/dev/null 2>&1
ddc_private_begin t; J=$MAPPORT_DDC_PRIV_DIR
for r in shared engine; do for b in LegacyNavCollision LegacyChaosGeometryData; do mkdir -p "$J/$r/$b/aa"; : > "$J/$r/$b/aa/stub.udd"; done; done
ddc_private_fresh LegacyNavCollision
ok "the navigation records of every store are out of the mounted folder" '[ ! -e "$J/shared/LegacyNavCollision/aa/stub.udd" ] && [ ! -e "$J/engine/LegacyNavCollision/aa/stub.udd" ]'
ok "the physics records stay" '[ -e "$J/shared/LegacyChaosGeometryData/aa/stub.udd" ]'
mkdir -p "$J/shared/LegacyNavCollision"; : > "$J/shared/LegacyNavCollision/again.udd"; ddc_private_fresh LegacyNavCollision
ok "a second cook starts empty too" '[ ! -e "$J/shared/LegacyNavCollision/again.udd" ]'
( MAPPORT_DDC_PRIV_DIR="$T/other"; mkdir -p "$T/other/shared/LegacyNavCollision"; ddc_private_fresh LegacyNavCollision; [ -d "$T/other/shared/LegacyNavCollision" ] )
ok "a folder that is no job folder is left alone" '[ $? = 0 ] && [ -d "$T/other/shared/LegacyNavCollision" ]'
ok "the cook leg empties the bucket before each cook" 'sed -n "/^    cook_run() {/,/mapport_docker/p" "$R/convert/rebake.sh" | grep -q "ddc_private_fresh LegacyNavCollision"'
exit $fail
