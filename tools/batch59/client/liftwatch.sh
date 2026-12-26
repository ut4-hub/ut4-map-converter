#!/bin/bash
# liftwatch.sh <tag> <Map> <pak> <Game> "name:x,y,zbase,ztop;..."  (scoring3; host-a GPU, one client)
# Lift travel as PLAYED: a 6-bot match (spectator client, the gate's client line) with every pawn's capsule position logged
# every 45 frames (a longer command string crashes the client at startup); per lift (pawns within 300 uu XY of its base) the lowest and highest pawn z seen.  ztop = base z + the
# author's "Lift Destination" z: a lift that works as authored carries pawns to about ztop + 90..140 (capsule half height +
# platform thickness).  No cheat commands, no human pawn (a pawn-less player was all `ChangeTeam`/`StartMatch` gave on CTF).
#   score/watch_<tag>.txt:  LIFT <name> base=<z> authored_top=<z> pawn_z min=<a> max=<b> samples=<n> reached_top=yes|no
S=/mnt/nvme/ut4/mapport/verify59/scoring3; T=$1; M=$2; PAK=$3; GAME=$4; LIFTS=$5; C=/mnt/nvme/ut4/checker-client/Linux; SECS=${WATCH_SECS:-240}
R="watch-$T-$(date -u +%m%dT%H%M%S)"; MD=$S/score/$R; mkdir -p $MD/saved $MD/esaved $MD/home $MD/paks
for f in $C/UnrealTournament/Content/Paks/*; do ln $f $MD/paks/ 2>/dev/null || cp $f $MD/paks/; done; cp $PAK $MD/paks/; chmod -R a+rwX $MD
FR=$((SECS*30)); X="r100:ViewNextPlayer,310:getall Generic_Lift_C MoveLoopSound"; f=315; while [ $f -lt $FR ]; do X="$X,$f:getall CapsuleComponent RelativeLocation"; f=$((f+45)); done
f=300; while [ $f -lt $FR ]; do X="$X,$((f+7)):getall UTBot GoalString"; f=$((f+300)); done
others() { docker ps --format "{{.Names}}" | grep -E "^ut4(view|ct)-" | grep -v "^ut4view-$R\$"; }
g0=$(date +%s); while [ -n "$(others)" ] && [ $(( $(date +%s)-g0 )) -lt ${SCORE_GATE_WAIT_S:-1800} ]; do sleep 0.7; done
( while sleep 5; do o=$(others | tr "\n" " "); [ -n "$o" ] && echo "$(date -u +%FT%TZ) OVERLAP $o"; done ) > $MD/overlap.log 2>&1 & WP=$!
MNT=(); for d in $C/Engine/*; do b=$(basename $d); [ $b = Saved ] || MNT+=(-v $d:/client/Engine/$b:ro); done
for d in $C/UnrealTournament/*; do b=$(basename $d); [ $b = Saved ] || [ $b = Content ] || MNT+=(-v $d:/client/UnrealTournament/$b:ro); done
for d in $C/UnrealTournament/Content/*; do b=$(basename $d); [ $b = Paks ] || MNT+=(-v $d:/client/UnrealTournament/Content/$b:ro); done
MNT+=(-v $MD/paks:/client/UnrealTournament/Content/Paks:ro)
echo "$(date -u +%FT%TZ) start $R pak=$(md5sum $PAK | cut -c1-12) lifts=$LIFTS" > $MD/run.txt
_gcap=12
# the memory gate of this host (mem_gate.py): reserve this client's cap before the container starts, release it after; no gate file = no gate.  No start = exit 75 (no result).
MG=""; MGPY="${MEMGATE_PY:-}"
if [ -z "$MGPY" ]; then for _c in "$(cd "$(dirname "$0")" && pwd)"/mem_gate.py "$(cd "$(dirname "$0")" && pwd)"/../mem_gate.py "$(cd "$(dirname "$0")" && pwd)"/../work-mapport/mem_gate.py "$(cd "$(dirname "$0")" && pwd)"/../../mem_gate.py "$(cd "$(dirname "$0")" && pwd)"/../../mapport-w/work-mapport/mem_gate.py; do [ -f "$_c" ] && { MGPY="$_c"; break; }; done; fi
if [ -n "$MGPY" ] && [ -f "$MGPY" ] && [ "${MAPPORT_MEMGATE:-1}" != 0 ] && command -v python3 >/dev/null 2>&1; then
  MG=$(python3 "$MGPY" reserve --mb $(( _gcap * 1024 )) --step client --name ut4view-$R --pid $$ --wait "${UT4VIEW_MEMGATE_WAIT_S:-3600}") || { echo "memory gate: no start (cap $_gcap)"; kill ${WP:-} ${MP:-} 2>/dev/null; exit 75; }
fi
timeout -k 15 $((SECS*3+300)) docker run --rm --network none --name ut4view-$R --memory 12g --memory-swap 12g --cpu-shares 256 \
  --device /dev/dri --group-add $(getent group render | cut -d: -f3) --group-add $(getent group video | cut -d: -f3) \
  -u $(id -u):$(id -g) -e HOME=/home/ut -v $MD/home:/home/ut "${MNT[@]}" -v $MD/esaved:/client/Engine/Saved -v $MD/saved:/client/UnrealTournament/Saved -w /client \
  ut4-mapport-editor:mesa24 ./UnrealTournament/Binaries/Linux/UnrealTournament UnrealTournament "/Game/RecoveredMaps/$M?Game=$GAME?BotFill=6?SpectatorOnly=1" \
  -windowed -ResX=1280 -ResY=720 -nosound -unattended -NOSPLASH -log -nocrashreports -NoCrashReportClient -RenderOffscreen -benchmark -fps=30 \
  -benchmarkseconds=$((SECS+12)) -csvCaptureFrames=$FR "-csvExecCmds=$X" > $MD/stdout.log 2>&1
RC=$?; [ -z "$MG" ] || python3 "$MGPY" release "$MG" >/dev/null 2>&1; kill $WP 2>/dev/null; echo "$(date -u +%FT%TZ) end rc=$RC overlaps=$(grep -c OVERLAP $MD/overlap.log)" >> $MD/run.txt; rm -rf $MD/paks $MD/home $MD/esaved
python3 - $MD/stdout.log "$LIFTS" > $S/score/watch_$T.txt <<'PY'
import re, sys
lifts = []
for t in sys.argv[2].split(";"):
    if ":" in t:
        n, v = t.split(":"); x, y, zb, zt = [float(a) for a in v.split(",")]; lifts.append([n, x, y, zb, zt, None, None, 0])
fr = 0; last = 0; npos = 0; goals = {}
for line in open(sys.argv[1], errors="replace"):
    m = re.search(r'CsvExecCommand : (.*)" \[Frame (\d+)\]', line)
    if m: fr = int(m.group(2)); last = max(last, fr); continue
    m = re.search(r"\]\d+\) (\w+) \S+PersistentLevel\.(\S+?)\.(\w+) = (.*)$", line)
    if not m: continue
    c, o, p, v = m.groups()
    if p == "GoalString" and "ift" in v: goals[v.strip()[:40]] = goals.get(v.strip()[:40], 0) + 1
    if c != "CapsuleComponent" or "Character" not in o: continue
    q = [float(a) for a in re.findall(r"=(-?[\d.]+)", v)[:3]]
    if len(q) != 3: continue
    npos += 1
    for L in lifts:
        if abs(q[0] - L[1]) <= 300 and abs(q[1] - L[2]) <= 300 and q[2] >= L[3] - 50:
            L[5] = q[2] if L[5] is None else min(L[5], q[2]); L[6] = q[2] if L[6] is None else max(L[6], q[2]); L[7] += 1
print("RUN last_frame=%d pawn_samples=%d lift_goals=%s" % (last, npos, goals))
for n, x, y, zb, zt, lo, hi, k in lifts:
    if k == 0: print("LIFT %s base=%.0f authored_top=%.0f no pawn seen at the lift" % (n, zb, zt)); continue
    print("LIFT %s base=%.0f authored_top=%.0f pawn_z min=%.0f max=%.0f samples=%d reached_top=%s" % (n, zb, zt, lo, hi, k, "yes" if hi >= zt + 40 else "no"))
PY
echo "rc=$RC $(date -u +%FT%TZ)" >> $S/score/watch_$T.txt
