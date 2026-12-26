#!/usr/bin/env bash
# p3run.sh drop|walk <run id> <Map> <pak> <args>     one client run of the phase 3 drop / walk probe, then its digest, judge and VOLUME-CLIENT line, on THIS host (any host with a client dir, docker and a GPU).
#   drop: <args> = "<x y z>" "<x y z>" "<x y z>"   (warm and low1 = the first point, low2, low3; the dropq.list points)       env CROUCH=1 (default here) also crouches
#   all:  <args> = "<x y z>" "<x y z>" "<x y z>" <spec.json>   drop AND walk in ONE client start (no look pictures: one view point only); two result files drop_<run id>.res, walk_<run id>.res
#   walk: <args> = <spec.json>                      (volrisk spec: warm / drop / walk steps; the format p3_mkwalk.py reads)
# Result file <OUT>/<kind>_<run id>.res in the format of the old dropq.log / walkq.log entries (the caller appends it to the batch host's log and adds the host): its first line
# "== <utc> <Map> <run id> pak=<md5 12>", then for drop KillZ, the VOLUME-CLIENT line and the per-point sample lines, for walk the walk judge's lines.  The result is also printed.
# Env: P3R_CLIENT (client dir, the one that has UnrealTournament/Binaries/Linux; default $P3R_BASE/checker-client/Linux), P3R_OUT (work dir: view/, vp/ with <Map>.json viewpoints, digests, results),
#      P3R_TOOLS (dir of ut4view.sh view_report.py analyze.py gvdigest.py p3_mkwalk.py volume_client.py walk_judge.py; default: this script's dir, then ../), P3R_MEM (container cap, default 8g),
#      P3R_ENV (UT4VIEW_ENV: "NAME=value NAME2=value" for the client container), UT4_CLIENT_LOCK (ut4view.sh's client lock).  The caller holds any host lock (client_guard.sh).
# Exit: 0 ran (read the result: a run that ended early says NORUN / INCONCLUSIVE), 2 usage, 3 run id exists.
set -u
export CQ_PRIO="${CQ_PRIO:-2}"      # client lock queue: phase 3 jobs go before looks of the check loop and before scoring (client_queue.sh)
K="${1:?drop|walk}"; R="${2:?run id}"; M="${3:?Map}"; PAK="${4:?pak}"; shift 4
HD="$(cd "$(dirname "${BASH_SOURCE[0]:-$0}")" && pwd)"; T="${P3R_TOOLS:-$HD}"
tool() { for d in "$T" "$HD" "$HD/.." "$HD/../../.."; do [ -f "$d/$1" ] && { echo "$d/$1"; return; }; done; echo "$T/$1"; }
C="${P3R_CLIENT:?P3R_CLIENT (client dir)}"; O="${P3R_OUT:?P3R_OUT (work dir)}"; mkdir -p "$O/vp" "$O/view"; cd "$O" || exit 2
[ -e "view/$R" ] && { echo "run id $R exists"; exit 3; }
[ -s "vp/$M.json" ] || { echo "no vp/$M.json (viewpoints of the map)"; exit 2; }
samp() { echo -n ",$1:BugIt,$(($1+1)):getall UTCharacter Health,$(($1+2)):getall UTCharacterMovement MovementMode,$(($1+3)):getall CapsuleComponent PhysicsVolume,$(($1+4)):getall UTCharacter LastGameVolume"; }
case "$K" in
  drop)
    { read -r X; read -r F; } < <(BASE=1690 bash "$(tool droptail.sh)" cmds "$1" "$2" "$3"); f=$((1690 + F - 200)); PTS=("$1" "$2" "$3");;
  all)
    { read -r X; read -r F; } < <(BASE=1690 bash "$(tool droptail.sh)" cmds "$1" "$2" "$3"); PTS=("$1" "$2" "$3"); SPEC="$4"
    { read -r XW; read -r FW; } < <(BASE=$((1690 + F)) bash "$(tool walktail.sh)" cmds "$SPEC"); X="$X,$XW"; f=$((1690 + F + FW - 200))
    [ "${#X}" -lt 14000 ] || { echo "command list too long: ${#X}"; exit 2; };;
  walk)
    { read -r f; read -r X; } < <(python3 -I "$(tool p3_mkwalk.py)" "$1")
    [ "${#X}" -lt 14000 ] || { echo "command list too long: ${#X}"; exit 2; };;
  *) echo "unknown kind $K"; exit 2;;
esac
VP="$O/vp/$M.json"; if [ "${P3R_ONE_VP:-1}" = 1 ]; then python3 -I -c 'import json,sys
v=json.load(open(sys.argv[1])); v=v.get("viewpoints",v) if isinstance(v,dict) else v; json.dump(v[:1],open(sys.argv[2],"w"))' "$VP" "$O/vp/$M.one.json" && VP="$O/vp/$M.one.json"; fi     # the probe takes no pictures: one view point keeps ut4view.sh happy and costs one shot, not seven
echo "$(date -u +%FT%TZ) start $K $R $M $(md5sum "$PAK" | cut -c1-12) cmds=${#X}"
UT4VIEW_DOCKER_ARGS="--memory ${P3R_MEM:-8g} --memory-swap ${P3R_MEM:-8g} --cpu-shares 256" UT4VIEW_ENV="${P3R_ENV:-}" UT4VIEW_WARM=$((f+200)) UT4VIEW_EXTRA_CMDS="$X" UT4VIEW_MAPURL="/Game/RecoveredMaps/$M" \
  bash "$(tool ut4view.sh)" -w $(( (f+900)/20 + 400 )) -P "$PAK" -o "$O/view" -r "$R" "$C" "$M" "$VP" > "view_$R.log" 2>&1
echo "$(date -u +%FT%TZ) end $R $(grep -E 'client rc=|PASS|FAIL|WARN' "view_$R.log" | tr '\n' ' ' | cut -c1-200)"
L="view/$R/$M/stdout.log"
if [ "$K" = all ]; then
  cut=$(grep -a -o 'CsvExecCommand : echo P3WALK" \[Frame [0-9]*\]' "$L" | head -1 | grep -o '[0-9]*\]' | tr -d ']')
  [ -n "$cut" ] || { echo "INCOMPLETE: the client never reached the walk part"; echo "INCOMPLETE: no P3WALK marker" > "walk_$R.res"; cut=999999999; }
  GVD_CUT="$cut" GVD_SIDE=before DIGEST_OUT="digest_$R.txt" bash "$(tool droptail.sh)" res "$L" "$M" "$R" "$PAK" "${PTS[@]}" > "drop_$R.res"; cat "drop_$R.res"
  [ "$cut" = 999999999 ] || { DIGEST_OUT="digest_walk_$R.txt" bash "$(tool walktail.sh)" res "$L" "$M" "$R" "$PAK" "$SPEC" > "walk_$R.res"; cat "walk_$R.res"; }
elif [ "$K" = drop ]; then
  DIGEST_OUT="digest_$R.txt" bash "$(tool droptail.sh)" res "$L" "$M" "$R" "$PAK" "${PTS[@]}" > "drop_$R.res"; cat "drop_$R.res"
else
  python3 -I "$(tool gvdigest.py)" "$L" > "digest_$R.txt"
  { echo "== $(date -u +%FT%TZ) $M $R pak=$(md5sum < "$PAK" | cut -c1-12)"; python3 -I "$(tool walk_judge.py)" "$1" "digest_$R.txt"
    python3 -I "$(tool volume_client.py)" "$L"; grep -a "KillZ = " "$L" | tail -1 | grep -o "KillZ = .*"; } > "walk_$R.res"; cat "walk_$R.res"
fi
exit 0
