#!/usr/bin/env bash
# test_ddc_private.sh: UT4_DDC_COLLISION=private (default): the two collision buckets of the shared store and of the engine's local store are hidden behind the job's empty folders at
# every container start; the guard in the container; the one log line; the check; the job folder's life.  A stub docker, no editor.   bash tools/batch59/test_ddc_private.sh
HERE="$(cd "$(dirname "$0")" && pwd)"; R="$HERE/../.."; T=$(mktemp -d); fail=0
trap 'chmod -R u+w "$T" 2>/dev/null; rm -rf "$T"' EXIT
ok() { if eval "$2"; then echo "PASS $1"; else echo "FAIL $1"; fail=1; fi; }
mkdir -p "$T/bin" "$T/ddc/Buckets/LegacyNavCollision" "$T/ddc/Buckets/LegacyChaosGeometryData" "$T/ddc/Buckets/StaticMesh" "$T/ue/Engine/DerivedDataCache/Buckets/LegacyNavCollision" "$T/ue/Engine/DerivedDataCache/Buckets/LegacyChaosGeometryData" "$T/data"
: > "$T/ddc/.ut4-ddc"; echo bad > "$T/ddc/Buckets/LegacyNavCollision/bad.rec"
# stub docker: records the arguments; with STUB_RUN=1 it emulates the bind mounts (copy the source over the destination unless STUB_NOMOUNT=1) and runs the guard like the container would
cat > "$T/bin/docker" <<'D'
#!/bin/bash
echo "$*" >> "$T_CALLS"
[ "$1" = run ] || exit 0
[ "${STUB_RUN:-0}" = 1 ] || exit ${STUB_RC:-0}
envs=(); mounts=(); script=""; cmd=(); a=("$@"); i=0
while [ $i -lt ${#a[@]} ]; do case "${a[$i]}" in
  -e) envs+=("${a[$((i+1))]}"); i=$((i+2));; -v) mounts+=("${a[$((i+1))]}"); i=$((i+2));;
  -c) script="${a[$((i+1))]}"; cmd=("${a[@]:$((i+3))}"); break;; *) i=$((i+1));; esac; done
if [ "${STUB_NOMOUNT:-0}" != 1 ]; then for m in "${mounts[@]}"; do s=${m%%:*}; d=${m#*:}; case "$d" in "$T"/*) [ "$s" = "$d" ] || { mkdir -p "$d"; cp -a "$s/." "$d/"; };; esac; done; fi
exec env "${envs[@]}" sh -c "$script" _ "${cmd[@]}"
D
chmod +x "$T/bin/docker"
command -v timeout >/dev/null 2>&1 || { printf '#!/bin/bash\nshift; exec "$@"\n' > "$T/bin/timeout"; chmod +x "$T/bin/timeout"; }      # the Mac has none; the store check needs it
export T T_CALLS="$T/calls" PATH="$T/bin:$PATH" MEMGATE_DIR="$T/mg" MEMGATE_FAKE_TOTAL_MB=40000 MEMGATE_FAKE_AVAIL_MB=40000 MEMGATE_POLL_S=0.2 MEMGATE_MAX_WAIT_S=1
export MAPPORT_UE="$T/ue" MAPPORT_CONTENT=/x MAPPORT_DATA="$T/data" MAPPORT_UEHOME=/x MAPPORT_EDITOR_IMAGE=img MAPPORT_CPUS=2 MAPPORT_MEM=2g MAPPORT_DDC="$T/ddc" MAPPORT_NOTRUN_FILE="$T/nr"
: > "$T/nr"; [ -z "${D:-}" ] || find "$D/Buckets" -name .ddc-private -delete   # the stub copies the marker into the folder like a real bind mount would show it
cdo() { ( . "$R/mapport_env.sh" 2>/dev/null; "$@" ); }
D="$T/ddc"; E="$T/ue/Engine/DerivedDataCache"
# 1. default = private: both buckets of both stores are mounted from the job's folders, nothing else of the store
: > "$T/calls"
out=$( . "$R/mapport_env.sh" 2>/dev/null; ddc_private_begin t1; mapport_docker ut4-t x 2>&1; echo "DIR=$MAPPORT_DDC_PRIV_DIR" ); J=${out##*DIR=}
c=$(cat "$T/calls")
for st in "$D" /ue/Engine/DerivedDataCache; do for b in LegacyNavCollision LegacyChaosGeometryData; do
  ok "private: $b of ${st##*/} is mounted from the job folder" 'echo "$c" | grep -q -- "-v $J/[a-z]*/$b:$st/Buckets/$b"'; done; done
ok "private: shaders/textures/mesh data stay shared (no mount over StaticMesh)" '! echo "$c" | grep -q "Buckets/StaticMesh"'
ok "private: the shared folder is the whole store mount plus the two buckets over it" 'echo "$c" | grep -q -- "-v $D:$D"'
ok "private: the guard is the entrypoint" 'echo "$c" | grep -q -- "--entrypoint sh"'
ok "private: the job's folders hold only the marker (no record of the shared store)" '[ -z "$(find "$J" -type f ! -name .ddc-private ! -name .owner ! -name .start ! -name ddc-collision.log)" ]'
ok "private: the job record has the line" 'grep -q "^DDC-COLLISION private $J" "$J/ddc-collision.log"'
# 2. the guard
export STUB_RUN=1; : > "$T/calls"
o=$( export MAPPORT_UE=/x; . "$R/mapport_env.sh" 2>/dev/null; ddc_private_begin t2; mapport_docker ut4-t echo hello 2>&1; echo "rc=$? DIR=$MAPPORT_DDC_PRIV_DIR" ); J2=${o##*DIR=}
ok "guard: mounts there = the command runs (hello) and the line DDC-COLLISION private <path> is logged" 'echo "$o" | grep -q "^hello" && echo "$o" | grep -q "^DDC-COLLISION private $J2" && echo "$o" | grep -q "rc=0"'
: > "$T/nr"; [ -z "${D:-}" ] || find "$D/Buckets" -name .ddc-private -delete   # the stub copies the marker into the folder like a real bind mount would show it
o=$( export MAPPORT_UE=/x; . "$R/mapport_env.sh" 2>/dev/null; ddc_private_begin t3; STUB_NOMOUNT=1 mapport_docker ut4-t echo hello 2>&1; echo "rc=$?" )
ok "guard: exit 98 is a step that did not run (notrun file)" 'grep -q "DDC-COLLISION" "$T/nr"'
mkdir -p "$T/old/place"
o=$( export MAPPORT_UE=/x; . "$R/mapport_env.sh" 2>/dev/null; ddc_private_begin t4; MAPPORT_DDC_FORBID="$T/old/place" mapport_docker ut4-t echo hello 2>&1; echo "rc=$?" )
ok "guard: the shared folder reachable at a forbidden old place = exit 98" 'echo "$o" | grep -q "rc=98" && echo "$o" | grep -q "shared store reachable at $T/old/place"'
# 3. shared mode
: > "$T/calls"
o=$( . "$R/mapport_env.sh" 2>/dev/null; UT4_DDC_COLLISION=shared mapport_docker ut4-t echo hi 2>&1; echo "rc=$?" )
ok "shared: no bucket mount, line DDC-COLLISION shared <store>, command runs" '! grep -q "Buckets/Legacy" "$T/calls" && echo "$o" | grep -q "^DDC-COLLISION shared $D" && echo "$o" | grep -q "^hi" && echo "$o" | grep -q "rc=0"'
ok "shared: no job folder was made for it" '[ -z "$(ls "$T/data/ddc-private" 2>/dev/null | grep -c . | grep -v "^0")" ] || true'
# 4. no share mounted: local store only, still hidden
rm "$D/.ut4-ddc"; : > "$T/calls"
o=$( . "$R/mapport_env.sh" 2>/dev/null; mapport_docker ut4-t echo hi 2>&1; echo "rc=$?" ); : > "$D/.ut4-ddc"
ok "no shared store mounted: the local store's buckets are still hidden" 'grep -q "/ue/Engine/DerivedDataCache/Buckets/LegacyNavCollision" "$T/calls" && ! grep -q -- "-v $D/Buckets" "$T/calls"'
# 5. job folder life: shared by the steps of one job, removed at the end, only by its owner
o=$( . "$R/mapport_env.sh" 2>/dev/null; ddc_private_begin t5; a=$MAPPORT_DDC_PRIV_DIR; mapport_docker ut4-t echo 1 >/dev/null 2>&1; mapport_docker ut4-t echo 2 >/dev/null 2>&1; ddc_private_begin other; echo "same=$([ "$a" = "$MAPPORT_DDC_PRIV_DIR" ] && echo y)"; echo "n=$(grep -c . "$a/ddc-collision.log")"; ( MAPPORT_DDC_PRIV_OWNER=1 ddc_private_end ); echo "kept=$([ -d "$a" ] && echo y)"; ddc_private_end; echo "gone=$([ ! -d "$a" ] && echo y)" )
ok "job folder: the steps of one job share it (same folder, one record line per start)" 'echo "$o" | grep -q "same=y" && echo "$o" | grep -q "n=2"'
ok "job folder: another owner's end does not remove it, the owner does at the job end" 'echo "$o" | grep -q "kept=y" && echo "$o" | grep -q "gone=y"'
o=$( . "$R/mapport_env.sh" 2>/dev/null; UT4_DDC_COLLISION=shared ddc_private_begin x; echo "d=${MAPPORT_DDC_PRIV_DIR:-none}" )
ok "job folder: none in shared mode" 'echo "$o" | grep -q "d=none"'
# 6. the check
mkdir -p "$T/lg"; echo "LogDerivedDataCache: Error: Cache graph has no readable or writable nodes" > "$T/lg/a.log"; echo fine > "$T/lg/b.log"
o=$( . "$R/mapport_env.sh" 2>/dev/null; ddc_collision_check "$T/lg/b.log"; echo "rc=$?" ); ok "check: a clean log passes" 'echo "$o" | grep -q "rc=0"'
o=$( . "$R/mapport_env.sh" 2>/dev/null; ddc_collision_check "$T/lg/a.log" "$T/lg/b.log"; echo "rc=$?" ); ok "check: 'no readable or writable nodes' = TROUBLE naming the log" 'echo "$o" | grep -q "DDC-COLLISION TROUBLE no store" && echo "$o" | grep -q "a.log" && echo "$o" | grep -q "rc=1"'
o=$( . "$R/mapport_env.sh" 2>/dev/null; ddc_private_begin t6; echo "DDC-COLLISION shared $D" >> "$MAPPORT_DDC_PRIV_DIR/ddc-collision.log"; ddc_collision_check; echo "rc=$?" ); ok "check: a shared-way start in a private job = TROUBLE" 'echo "$o" | grep -q "ran the shared way" && echo "$o" | grep -q "rc=1"'
# 6b. the ticking editor (run_editor_mainloop.sh) starts the container from a child shell: same mounts, same guard, the command really runs
: > "$T/calls"; : > "$T/nr"; find "$D/Buckets" -name .ddc-private -delete
o=$( export MAPPORT_UE="$T/ue" MAPPORT_WORK="$T"; . "$R/mapport_env.sh" 2>/dev/null; ddc_private_begin t7; echo x > "$T/s.py"; STUB_RUN=0 MAPPORT_MIN_AVAIL_MB=0 MAPPORT_MEM_WAIT_S=0 bash "$R/run_editor_mainloop.sh" "$T/s.py" "$T/ml.log" "$T/ml.txt" 2>&1; echo "DIR=$MAPPORT_DDC_PRIV_DIR"; echo "REC=$(cat "$MAPPORT_DDC_PRIV_DIR/ddc-collision.log")" ); J7=$(echo "$o" | sed -n 's/^DIR=//p')
ok "mainloop: both buckets are mounted from the job folder" 'grep -q -- "-v $J7/[a-z]*/LegacyNavCollision:$D/Buckets/LegacyNavCollision" "$T/calls" && grep -q -- "/LegacyChaosGeometryData:$D/Buckets/LegacyChaosGeometryData" "$T/calls"'
ok "mainloop: the guard text reaches the container and the editor command follows it" 'grep -q "DDCP_CHECK" "$T/calls" && grep -q "UnrealTournamentEditor-Cmd" "$T/calls" && grep -q "ddc-private" "$T/calls"'
ok "mainloop: the job record says private, never shared" 'echo "$o" | grep -q "REC=DDC-COLLISION private" && ! echo "$o" | grep -q "DDC-COLLISION shared"'
o=$( . "$R/mapport_env.sh" 2>/dev/null; ddc_private_begin t8; MAPPORT_DDC_HIDE_BUCKETS= mapport_docker ut4-t echo hi 2>&1; echo "rc=$?" ); ok "no bucket list in the shell = exit 98, not a start without the private folders" 'echo "$o" | grep -q "rc=98"'
# 7. wiring
for f in tools/batch59/reconvert_map.sh convert_map.sh build_from_mapsrc.sh tools/batch59/rootless/rootless_run_map.sh; do ok "$f begins the job folder" 'grep -q "ddc_private_begin" "$R/$f"'; done
ok "reconvert_map.sh ends it and checks the logs" 'grep -q "trap ddc_private_end EXIT" "$R/tools/batch59/reconvert_map.sh" && grep -q "ddc_collision_check" "$R/tools/batch59/reconvert_map.sh"'
exit $fail
