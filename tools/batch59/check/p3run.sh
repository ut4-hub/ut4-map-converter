#!/usr/bin/env bash
# p3run.sh drop|walk <run id> <Map> <pak> <args>     one client run of the phase 3 drop / walk probe, then its digest, judge and VOLUME-CLIENT line, on THIS host (any host with a client dir, docker and a GPU).
#   drop: <args> = "<x y z>" "<x y z>" "<x y z>"   (warm and low1 = the first point, low2, low3; the dropq.list points)       env CROUCH=1 (default here) also crouches
#   walk: <args> = <spec.json>                      (volrisk spec: warm / drop / walk steps; the format p3_mkwalk.py reads)
# Result file <OUT>/<kind>_<run id>.res in the format of the old dropq.log / walkq.log entries (the caller appends it to the batch host's log and adds the host): its first line
# "== <utc> <Map> <run id> pak=<md5 12>", then for drop KillZ, the VOLUME-CLIENT line and the per-point sample lines, for walk the walk judge's lines.  The result is also printed.
# Env: P3R_CLIENT (client dir, the one that has UnrealTournament/Binaries/Linux; default $P3R_BASE/checker-client/Linux), P3R_OUT (work dir: view/, vp/ with <Map>.json viewpoints, digests, results),
#      P3R_TOOLS (dir of ut4view.sh view_report.py analyze.py gvdigest.py p3_mkwalk.py volume_client.py walk_judge.py; default: this script's dir, then ../), P3R_MEM (container cap, default 8g),
#      P3R_ENV (UT4VIEW_ENV: "NAME=value NAME2=value" for the client container), UT4_CLIENT_LOCK (ut4view.sh's client lock).  The caller holds any host lock (client_guard.sh).
# Exit: 0 ran (read the result: a run that ended early says NORUN / INCONCLUSIVE), 2 usage, 3 run id exists.
set -u
K="${1:?drop|walk}"; R="${2:?run id}"; M="${3:?Map}"; PAK="${4:?pak}"; shift 4
HD="$(cd "$(dirname "${BASH_SOURCE[0]:-$0}")" && pwd)"; T="${P3R_TOOLS:-$HD}"
tool() { for d in "$T" "$HD" "$HD/.." "$HD/../../.."; do [ -f "$d/$1" ] && { echo "$d/$1"; return; }; done; echo "$T/$1"; }
C="${P3R_CLIENT:?P3R_CLIENT (client dir)}"; O="${P3R_OUT:?P3R_OUT (work dir)}"; mkdir -p "$O/vp" "$O/view"; cd "$O" || exit 2
[ -e "view/$R" ] && { echo "run id $R exists"; exit 3; }
[ -s "vp/$M.json" ] || { echo "no vp/$M.json (viewpoints of the map)"; exit 2; }
samp() { echo -n ",$1:BugIt,$(($1+1)):getall UTCharacter Health,$(($1+2)):getall UTCharacterMovement MovementMode,$(($1+3)):getall CapsuleComponent PhysicsVolume,$(($1+4)):getall UTCharacter LastGameVolume"; }
case "$K" in
  drop)
    X="1690:ke * SetWeaponHand HAND_Hidden$(samp 1700)"; f=1730
    X="$X,1794:getall UTWorldSettings KillZ,1796:getall BrushComponent BrushBodySetup"
    f=1800; PTS=("warm:$1" "low1:$1" "low2:$2" "low3:$3")
    for p in "${PTS[@]}"; do X="$X,$f:BugItGo ${p#*:} 0 0 0"; for k in 4 30 70 120 170; do X="$X$(samp $((f+k)))"; done
      [ "${CROUCH:-1}" = 1 ] && X="$X,$((f+90)):ke * Crouch False,$((f+185)):ke * UnCrouch False"; f=$((f+200)); done;;
  walk)
    { read -r f; read -r X; } < <(python3 -I "$(tool p3_mkwalk.py)" "$1")
    [ "${#X}" -lt 14000 ] || { echo "command list too long: ${#X}"; exit 2; };;
  *) echo "unknown kind $K"; exit 2;;
esac
echo "$(date -u +%FT%TZ) start $K $R $M $(md5sum "$PAK" | cut -c1-12) cmds=${#X}"
UT4VIEW_DOCKER_ARGS="--memory ${P3R_MEM:-8g} --memory-swap ${P3R_MEM:-8g} --cpu-shares 256" UT4VIEW_ENV="${P3R_ENV:-}" UT4VIEW_WARM=$((f+200)) UT4VIEW_EXTRA_CMDS="$X" UT4VIEW_MAPURL="/Game/RecoveredMaps/$M" \
  bash "$(tool ut4view.sh)" -w $(( (f+900)/20 + 400 )) -P "$PAK" -o "$O/view" -r "$R" "$C" "$M" "$O/vp/$M.json" > "view_$R.log" 2>&1
echo "$(date -u +%FT%TZ) end $R $(grep -E 'client rc=|PASS|FAIL|WARN' "view_$R.log" | tr '\n' ' ' | cut -c1-200)"
L="view/$R/$M/stdout.log"
if [ "$K" = drop ]; then
  python3 -I "$(tool gvdigest.py)" "$L" "${PTS[@]}" > "digest_$R.txt"
  { echo "== $(date -u +%FT%TZ) $M $R pak=$(md5sum < "$PAK" | cut -c1-12)"; grep -a "KillZ = " "$L" | tail -1 | grep -o "KillZ = .*"; python3 -I "$(tool volume_client.py)" "$L"
    grep -E "^--| f[0-9]*(20|30) " "digest_$R.txt" | grep -v BugIt | cut -c1-80; } > "drop_$R.res"; cat "drop_$R.res"
else
  python3 -I "$(tool gvdigest.py)" "$L" > "digest_$R.txt"
  { echo "== $(date -u +%FT%TZ) $M $R pak=$(md5sum < "$PAK" | cut -c1-12)"; python3 -I "$(tool walk_judge.py)" "$1" "digest_$R.txt"
    python3 -I "$(tool volume_client.py)" "$L"; grep -a "UTWorldSettings.*KillZ" "$L" | grep -v CsvExec | head -1; } > "walk_$R.res"; cat "walk_$R.res"
fi
exit 0
