#!/usr/bin/env bash
# droptail.sh cmds "<x y z>" "<x y z>" "<x y z>"     prints the console command list of the phase 3 DROP probe (warm + the three dropq.list points), frames RELATIVE to env BASE (default 0), then the frames it needs
#                                                    (line 1: commands, line 2: frames after BASE until the last sample + 200).  p3run.sh drop uses it with BASE=1690; the check loop's ut4view run
#                                                    gets it as UT4VIEW_TAIL_CMDS (relative, ut4view.sh puts it after the last picture): looks AND drops in ONE client start.
#                                                    LOOKS_BEFORE=1: the run showed the map first (god mode, gravity 0, hidden meshes / HUD): the commands undo that.
# droptail.sh res <stdout.log> <Map> <run id> <pak file> "<x y z>" "<x y z>" "<x y z>"     the result (the format of dropq.log's entries): "== utc Map run pak=<md5 12>", KillZ, the VOLUME-CLIENT line and the
#                                                    sample lines; exit 3 and a last line "INCOMPLETE ..." when fewer than 21 samples were logged (client ended early: nothing to judge, the caller does not use it),
#                                                    or when the first pose of a low point is more than 100 from the requested place in XY, or more than 100 above it in Z (that place was not tested).
# Looks that came first in the same log (their BugItGo / BugIt rows) are left out of the digest (GVD_TAIL=1: rows count from the "echo P3TAIL" marker command on).
set -u
HD="$(cd "$(dirname "${BASH_SOURCE[0]:-$0}")" && pwd)"
tool() { for d in "${P3R_TOOLS:-$HD}" "$HD" "$HD/.." "$HD/../../.."; do [ -f "$d/$1" ] && { echo "$d/$1"; return; }; done; echo "$HD/$1"; }
samp() { echo -n ",$1:BugIt,$(($1+1)):getall UTCharacter Health,$(($1+2)):getall UTCharacterMovement MovementMode,$(($1+3)):getall CapsuleComponent PhysicsVolume,$(($1+4)):getall UTCharacter LastGameVolume"; }
# the game's own log file (saved/Logs/UnrealTournament.log next to stdout.log) is the source of every evaluation: the engine prints "UE_PROFILER!BUGIT" straight to stdout and that cuts through lines written at the same
# time (21 cut pose lines in one run, 2026-12-26: complete runs were repeated for 7 minutes each).  stdout.log only when the file is missing or empty (then the note says so).
glog() { local d; d=$(dirname "$1"); if [ -s "$d/saved/Logs/UnrealTournament.log" ]; then echo "$d/saved/Logs/UnrealTournament.log"; else echo "$1"; fi; }
case "${1:-}" in
  cmds) shift; [ $# -eq 3 ] || { echo "need 3 points" >&2; exit 2; }
    B="${BASE:-0}"; X="$B:echo P3TAIL,$((B+1)):ke * SetWeaponHand HAND_Hidden$(samp $((B+10)))"
    X="$X,$((B+104)):getall UTWorldSettings KillZ,$((B+106)):getall BrushComponent BrushBodySetup"
    # after the looks (LOOKS_BEFORE=1): undo the look run's god mode (a toggle), gravity 0, hidden skeletal meshes and HUD, right after the warm teleport (the pawn is then inside the map)
    [ "${LOOKS_BEFORE:-0}" = 1 ] && X="$X,$((B+111)):God,$((B+111)):set CharacterMovementComponent GravityScale 1,$((B+111)):ShowFlag.SkeletalMeshes 1,$((B+111)):ShowHUD"
    f=$((B+110)); PTS=("$1" "$1" "$2" "$3")
    for p in "${PTS[@]}"; do X="$X,$f:BugItGo $p 0 0 0"; for k in 4 30 70 120 170; do X="$X$(samp $((f+k)))"; done
      [ "${CROUCH:-1}" = 1 ] && X="$X,$((f+90)):ke * Crouch False,$((f+185)):ke * UnCrouch False"; f=$((f+200)); done
    X="$X,$((B + 900)):getall BrushComponent BrushBodySetup"     # the volume list a second time, about 25 seconds after the first: volume_client.py takes the union (a row cut by another thread's log line)
    printf '%s\n%s\n' "$X" "$((f - B + 200))";;
  res) shift; L="${1:?stdout.log}"; M="${2:?Map}"; R="${3:?run id}"; PAK="${4:?pak}"; shift 4; [ $# -eq 3 ] || exit 2
    L0="$L"; L=$(glog "$L"); [ "$L" = "$L0" ] && echo "NOTE: no game log file next to $L0: read it as it is (lines may be cut)" >&2
    D=$(mktemp); trap 'rm -f "$D"' EXIT
    GVD_TAIL=1 python3 -I "$(tool gvdigest.py)" "$L" "warm:$1" "low1:$1" "low2:$2" "low3:$3" > "$D"
    n=$(grep -c "pose=" "$D"); [ -z "${DIGEST_OUT:-}" ] || cp "$D" "$DIGEST_OUT"
    { echo "== $(date -u +%FT%TZ) $M $R pak=$(md5sum < "$PAK" | cut -c1-12)"; grep -a "KillZ = " "$L" | tail -1 | grep -o "KillZ = .*"; python3 -I "$(tool volume_client.py)" "$L"
      python3 -I -c 'import re,sys
tp=[]; L=open(sys.argv[1]).read().split("\n")
for l in L:
    m=re.match(r"== frame (\d+) teleport",l)
    if m: tp.append(int(m.group(1)))
for l in L:
    if l.startswith("--"):
        if "BugIt" not in l: print(l)
        continue
    m=re.match(r"\s+f(\d+)\s",l)
    if not m or "BugIt" in l: continue
    f=int(m.group(1)); b=max([t for t in tp if t<=f] or [None], key=lambda t: -1 if t is None else t)
    if b is not None and any(abs(f-b-k)<=5 for k in (30,120)): print(l[:80])' "$D"; }
    [ "$n" -ge 21 ] || { echo "INCOMPLETE: $n of 21 samples logged (the client ended before the drops were done)"; exit 3; }
    # a sample row lost to a cut log line (a BugIt event line cut by another thread): every one of the four teleports must have its five rows (+4 +30 +70 +120 +170 frames), else repeat
    miss=$(python3 -I -c 'import re,sys
L=open(sys.argv[1]).read().split("\n"); tp=[int(m.group(1)) for m in (re.match(r"== frame (\d+) teleport low[123] ",l) for l in L) if m]
fr=[int(m.group(1)) for m in (re.match(r"\s+f(\d+)\s",l) for l in L) if m]
print(sum(1 for b in tp for k in (4,30,70,120,170) if not any(abs(f-b-k)<=5 for f in fr)) + (4-len(tp)))' "$D")
    [ "$miss" = 0 ] || { echo "INCOMPLETE: $miss sample row(s) missing in the log (a log line was cut): repeat the run"; exit 3; }
    # a sample whose pose line was cut out of the log has no position: the run is repeated, it is not a pass
    # (2026-12-26: three drop runs in a row were repeated for ONE cut pose line among 21 samples, 4 to 7 minutes each, the other samples complete.)  A cut pose line among the first samples of a point is
    # tolerated and said in a NOTE line; the last two samples of every point (where the pawn has settled: the verdict) must have their position, else the run is repeated.
    if grep -q "pose=(?)" "$D"; then
      python3 -I -c 'import re,sys
blocks=re.split(r"(?m)^-- ",open(sys.argv[1]).read())[1:]; bad=0; cut=0
for b in blocks:
    rows=[l for l in b.split("\n") if re.match(r"\s+f\d+\s",l)]
    cut+=sum(1 for l in rows if "pose=(?)" in l)
    if any("pose=(?)" in l for l in rows[-2:]): bad+=1
print("%d %d" % (bad, cut))' "$D" > "$D.posechk"; read -r _bad _cut < "$D.posechk"; rm -f "$D.posechk"
      [ "${_bad:-1}" = 0 ] || { echo "INCOMPLETE: a pose line is missing from the log among the last samples of a point (no position for the verdict): repeat the run"; exit 3; }
      echo "NOTE: ${_cut} sample pose line(s) cut out of the log among the early samples of a point; the last two samples of every point are complete"
    fi
    # first pose of each low point: a later pose can be a death respawn, and the last pose of a settled pawn is not where the drop started.
    # XY more than 100 away, or Z more than 100 above the request, means the requested place was not tested.  Falling (Z below the request) is allowed.
    moved=$(python3 -I -c 'import re,sys
req={"low1":sys.argv[2],"low2":sys.argv[3],"low3":sys.argv[4]}; cur=None; first={}
for l in open(sys.argv[1]).read().split("\n"):
    m=re.match(r"-- (low\d)\b",l)
    if m: cur=m.group(1); continue
    if l.startswith("--"): cur=None; continue
    m=re.search(r"pose=\((-?[\d.]+) (-?[\d.]+) (-?[\d.]+)\)",l)
    if m and cur and cur not in first: first[cur]=tuple(float(x) for x in m.groups())
for k in ("low1","low2","low3"):
    if k not in first: continue
    r=[float(x) for x in req[k].split()]; g=first[k]
    if abs(g[0]-r[0])>100 or abs(g[1]-r[1])>100 or g[2]-r[2]>100:
        print("INCOMPLETE: %s requested (%g %g %g), the pawn stood at (%g %g %g): the requested place was not tested" % ((k,)+tuple(r)+g)); break' "$D" "$1" "$2" "$3")
    [ -z "$moved" ] || { echo "$moved"; exit 3; };;
  *) sed -n '2,10p' "$0"; exit 2;;
esac
