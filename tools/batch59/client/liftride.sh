#!/bin/bash
# liftride.sh <tag> <Map> <pak> <Game> "x,y,z;x,y,z;..."  (scoring3; host-a GPU, one client): a human pawn is put on each point
# (a lift's base, a little above it) for 30 game s and its capsule z is sampled every 15 frames -> score/ride_<tag>.txt:
#   POINT i (x,y,z): z0=<first sample> zmax=<highest> rise=<zmax-z0> series=<z every 1.5 s>
# One-time: getall Generic_Lift_C MoveLoopSound / CloseStopSound / Mesh (are the author's instance properties on the lifts?)
S=/mnt/nvme/ut4/mapport/verify59-n3/scoring3; T=$1; M=$2; PAK=$3; GAME=$4; PTS=$5; C=/mnt/nvme/ut4/checker-client-n3/Linux
R="ride-$T-$(date -u +%m%dT%H%M%S)"; MD=$S/score/$R; mkdir -p $MD/saved $MD/esaved $MD/home $MD/paks
for f in $C/UnrealTournament/Content/Paks/*; do ln $f $MD/paks/ 2>/dev/null || cp $f $MD/paks/; done; cp $PAK $MD/paks/; chmod -R a+rwX $MD
X="20:ChangeTeam 0,30:ke * StartMatch,300:God,310:getall Generic_Lift_C MoveLoopSound,311:getall Generic_Lift_C CloseStopSound,312:getall Generic_Lift_C Mesh,313:getall Generic_Lift_C WaitToTriggerTime"
i=0; IFS=";"; for p in $PTS; do f0=$((600+i*900)); X="$X,$f0:BugItGo ${p//,/ } 0 0 0"; f=$((f0+5)); while [ $f -lt $((f0+900)) ]; do X="$X,$f:getall CapsuleComponent RelativeLocation"; f=$((f+15)); done; i=$((i+1)); done; unset IFS
FR=$((600+i*900)); SECS=$((FR/30))
others() { docker ps --format "{{.Names}}" | grep -E "^ut4(view|ct)-" | grep -v "^ut4view-$R\$"; }
g0=$(date +%s); while [ -n "$(others)" ] && [ $(( $(date +%s)-g0 )) -lt ${SCORE_GATE_WAIT_S:-1800} ]; do sleep 0.7; done
( while sleep 5; do o=$(others | tr "\n" " "); [ -n "$o" ] && echo "$(date -u +%FT%TZ) OVERLAP $o"; done ) > $MD/overlap.log 2>&1 & WP=$!
MNT=(); for d in $C/Engine/*; do b=$(basename $d); [ $b = Saved ] || MNT+=(-v $d:/client/Engine/$b:ro); done
for d in $C/UnrealTournament/*; do b=$(basename $d); [ $b = Saved ] || [ $b = Content ] || MNT+=(-v $d:/client/UnrealTournament/$b:ro); done
for d in $C/UnrealTournament/Content/*; do b=$(basename $d); [ $b = Paks ] || MNT+=(-v $d:/client/UnrealTournament/Content/$b:ro); done
MNT+=(-v $MD/paks:/client/UnrealTournament/Content/Paks:ro)
echo "$(date -u +%FT%TZ) start $R pak=$(md5sum $PAK | cut -c1-12) pts=$PTS" > $MD/run.txt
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
  ut4-mapport-editor:mesa24 ./UnrealTournament/Binaries/Linux/UnrealTournament UnrealTournament "/Game/RecoveredMaps/$M?Game=$GAME?BotFill=0?ForceNoBots=1" \
  -windowed -ResX=1280 -ResY=720 -nosound -unattended -NOSPLASH -log -nocrashreports -NoCrashReportClient -RenderOffscreen -benchmark -fps=30 \
  -benchmarkseconds=$((SECS+12)) -csvCaptureFrames=$FR "-csvExecCmds=$X" > $MD/stdout.log 2>&1
RC=$?; [ -z "$MG" ] || python3 "$MGPY" release "$MG" >/dev/null 2>&1; kill $WP 2>/dev/null; echo "$(date -u +%FT%TZ) end rc=$RC overlaps=$(grep -c OVERLAP $MD/overlap.log)" >> $MD/run.txt; rm -rf $MD/paks $MD/home $MD/esaved
python3 - $MD/stdout.log "$PTS" > $S/score/ride_$T.txt <<'PY'
import re, sys
pts = [p for p in sys.argv[2].split(";") if p]; cur = None; fr = 0; Z = {}; props = []
for line in open(sys.argv[1], errors="replace"):
    m = re.search(r'CsvExecCommand : (.*)" \[Frame (\d+)\]', line)
    if m: cur, fr = m.group(1), int(m.group(2)); continue
    m = re.search(r"\]\d+\) (\w+) \S+PersistentLevel\.(\S+?)\.(\w+) = (.*)$", line)
    if not m: continue
    c, o, p, v = m.groups()
    if c.startswith("Generic_Lift"): props.append("%s.%s=%s" % (o, p, v.strip().split("/")[-1][:70]))
    elif c == "CapsuleComponent" and "Character" in o and fr >= 600:
        Z.setdefault((fr - 600) // 900, []).append((fr, float(re.findall(r"=(-?[\d.]+)", v)[2])))
print("PROPS " + " | ".join(props))
for i, p in enumerate(pts):
    z = [b for a, b in sorted(Z.get(i, []))]
    if not z: print("POINT %d (%s): no pawn samples" % (i, p)); continue
    print("POINT %d (%s): z0=%.0f zmax=%.0f rise=%.0f n=%d series=%s" % (i, p, z[0], max(z), max(z) - z[0], len(z), " ".join("%.0f" % x for x in z[::3])))
PY
echo "rc=$RC $(date -u +%FT%TZ)" >> $S/score/ride_$T.txt
