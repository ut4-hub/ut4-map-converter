#!/usr/bin/env bash
# walktail.sh cmds <spec.json>      the console command list of the phase 3 WALK probe (volrisk spec, as p3_mkwalk.py reads it), frames RELATIVE to env BASE (default 0), after a marker command
#                                   "echo P3WALK" at BASE; line 1: commands, line 2: frames after BASE until the last sample + 200.  Appended to droptail.sh's list (BASE = its frame count) it
#                                   makes looks, drops AND walks ONE client start; the steps are the same teleports and samples as p3run.sh walk (p3_mkwalk.py is the one source), only moved in time.
# walktail.sh res <stdout.log> <Map> <run id> <pak file> <spec.json>     the walk result (format of walkq.log entries, as p3run.sh walk writes it): "== utc Map run pak=<md5 12>", the walk judge's lines,
#                                   the VOLUME-CLIENT line and KillZ.  The walk part of the log = rows from the P3WALK marker's frame on (gvdigest.py GVD_CUT / GVD_SIDE=after).  Exit 3 and a last line
#                                   "INCOMPLETE ..." when the judge says NORUN / INCONCLUSIVE (client ended early: repeat).
set -u
HD="$(cd "$(dirname "${BASH_SOURCE[0]:-$0}")" && pwd)"
tool() { for d in "${P3R_TOOLS:-$HD}" "$HD" "$HD/.." "$HD/../../.."; do [ -f "$d/$1" ] && { echo "$d/$1"; return; }; done; echo "$HD/$1"; }
# the game's own log file (saved/Logs/UnrealTournament.log next to stdout.log) is the source of every evaluation: the engine prints "UE_PROFILER!BUGIT" straight to stdout and that cuts through lines written at the same
# time (21 cut pose lines in one run, 2026-12-26: complete runs were repeated for 7 minutes each).  stdout.log only when the file is missing or empty (then the note says so).
glog() { local d; d=$(dirname "$1"); if [ -s "$d/saved/Logs/UnrealTournament.log" ]; then echo "$d/saved/Logs/UnrealTournament.log"; else echo "$1"; fi; }
case "${1:-}" in
  cmds) shift; SP="${1:?spec.json}"; B="${BASE:-0}"
    { read -r F; read -r X; } < <(python3 -I "$(tool p3_mkwalk.py)" "$SP")
    # p3_mkwalk's list: preamble (weapon hidden, control sample, volume list; frames < 1800) and a closing volume list are left out; the steps start at frame 1800 = BASE + 10
    X=$(python3 -I -c 'import sys,re
B=int(sys.argv[1]); out=["%d:echo P3WALK" % B]
for c in sys.argv[2].split(","):
    f,_,rest=c.partition(":")
    if not f.isdigit(): out[-1]+=","+c; continue
    f=int(f)
    if f<1800 or rest.startswith("getall BrushComponent"): continue
    out.append("%d:%s" % (B+10+f-1800, rest))
print(",".join(out))' "$B" "$X")
    # the walk is the FIRST tail part (no drop tail before it): after the looks (LOOKS_BEFORE=1) the look run's god mode (a toggle), gravity 0, hidden skeletal meshes and HUD are undone, and the weapon hidden, 5 frames
    # before the first teleport (as droptail.sh does for its own start)
    [ "${WT_FIRST:-0}" = 1 ] && [ "${LOOKS_BEFORE:-0}" = 1 ] && X="$X,$((B+5)):ke * SetWeaponHand HAND_Hidden,$((B+5)):God,$((B+5)):set CharacterMovementComponent GravityScale 1,$((B+5)):ShowFlag.SkeletalMeshes 1,$((B+5)):ShowHUD"
    printf '%s\n%s\n' "$X" "$((F - 1800 + 10 + 200))";;
  res) shift; L="${1:?stdout.log}"; M="${2:?Map}"; R="${3:?run id}"; PAK="${4:?pak}"; SP="${5:?spec.json}"
    L0="$L"; L=$(glog "$L"); [ "$L" = "$L0" ] && echo "NOTE: no game log file next to $L0: read it as it is (lines may be cut)" >&2
    cut=$(grep -a -o 'CsvExecCommand : echo P3WALK" \[Frame [0-9]*\]' "$L" | head -1 | grep -o '[0-9]*\]' | tr -d ']')
    [ -n "$cut" ] || { echo "INCOMPLETE: the client never reached the walk part (no P3WALK marker in the log)"; exit 3; }
    D=$(mktemp); trap 'rm -f "$D"' EXIT
    GVD_TAIL=1 GVD_CUT="$cut" GVD_SIDE=after python3 -I "$(tool gvdigest.py)" "$L" > "$D"; [ -z "${DIGEST_OUT:-}" ] || cp "$D" "$DIGEST_OUT"
    { echo "== $(date -u +%FT%TZ) $M $R pak=$(md5sum < "$PAK" | cut -c1-12)"; python3 -I "$(tool walk_judge.py)" "$SP" "$D" "$(grep -a "KillZ = " "$L" | tail -1 | grep -o "[-0-9.]*$")"
      python3 -I "$(tool volume_client.py)" "$L"; grep -a "KillZ = " "$L" | tail -1 | grep -o "KillZ = .*"; } > "$D.res"; cat "$D.res"
    ! grep -q -E "^NORUN|WALK-CHECK INCONCLUSIVE" "$D.res" || { rm -f "$D.res"; echo "INCOMPLETE: the walk judge could not judge every step (the client ended early): repeat the run"; exit 3; }
    rm -f "$D.res";;
  *) sed -n '2,9p' "$0"; exit 2;;
esac
