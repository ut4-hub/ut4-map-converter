#!/usr/bin/env bash
# ut4view.sh - viewpoint screenshot mode: fly a spectator camera to listed viewpoints in one map and take
# high-res screenshots, to check a converted map's lighting/layout by eye.
#
#   ut4view.sh [options] <client-dir> <Map> <viewpoints.json>
#
#   viewpoints.json   [{"name":"spawn-red","loc":[x,y,z],"rot":[pitch,yaw,roll]}, ...]   (or {"viewpoints":[...]})
#
# Options:
#   -P PAK     extra pak file (or dir of *.pak) to mount next to the client's paks (the converted map); repeatable
#   -p IMG     original preview image (UTCC thumbnail / docs/previews/<Map>.jpg) shown beside the shots
#   -m MODE    game mode (default inferred from the map prefix)
#   -o DIR     output root (default ./viewtest-out); run goes in <DIR>/<run-id>/<Map>
#   -r ID      run id (default UTC timestamp)
#   -R WxH     screenshot resolution (default 1920x1080)
#   -S FRAMES  frames to wait after teleporting before the shot (default 45 at 30 fps: streaming + exposure)
#   -w SECS    wall-clock limit (default 900)
#   -i IMAGE   docker image with Mesa/Vulkan (default ut4-mapport-editor:mesa24)
# Env UT4VIEW_ENV: "NAME=value NAME2=value" set in the client container (e.g. malloc settings); no spaces in a value.
# Env UT4VIEW_DOCKER_ARGS: extra docker run options (a shared host caps the client: --memory 8g --memory-swap 8g --cpu-shares 256).
# No bots, no network (docker --network none), crash reporter off. Output per map: shots/*.png, contact.png,
# index.json (gallery data for the map site) and report.html (preview beside the converted shots).
set -u
HERE="$(cd "$(dirname "$0")" && pwd)"
OUT="$PWD/viewtest-out"; RUN="$(date -u +%Y%m%d-%H%M%S)"; RES=1920x1080; SETTLE=45; WALL=900
IMAGE="${UT4TEST_IMAGE:-ut4-mapport-editor:mesa24}"; MODE=""; PREVIEW=""; PAKS=()
while getopts "P:p:m:o:r:R:S:w:i:" o; do case $o in
  P) PAKS+=("$OPTARG");; p) PREVIEW="$OPTARG";; m) MODE="$OPTARG";; o) OUT="$OPTARG";; r) RUN="$OPTARG";;
  R) RES="$OPTARG";; S) SETTLE="$OPTARG";; w) WALL="$OPTARG";; i) IMAGE="$OPTARG";; esac; done
shift $((OPTIND-1))
[ $# -eq 3 ] || { sed -n '2,22p' "$0"; exit 2; }
CLIENT="$(cd "$1" && pwd)"; MAP="$2"; VPS="$(cd "$(dirname "$3")" && pwd)/$(basename "$3")"
[ -d "$CLIENT/UnrealTournament/Binaries/Linux" ] || { echo "not a staged Linux client: $CLIENT"; exit 2; }
[ -f "$VPS" ] || { echo "no viewpoints file: $VPS"; exit 2; }
if [ -z "$MODE" ]; then case "$MAP" in CTF-*) MODE=CTF;; FR-*) MODE=FlagRun;; TDM-*) MODE=TDM;; *) MODE=DM;; esac; fi
mkdir -p "$OUT"; OUT="$(cd "$OUT" && pwd)"; MD="$OUT/$RUN/$MAP"; rm -rf "$MD"; mkdir -p "$MD/saved" "$MD/esaved" "$MD/home" "$MD/paks"
FPS=30; WARM=${UT4VIEW_WARM:-700}; STEP=$((SETTLE+25))

# viewpoint -> timed console commands (BugItGo teleports the spectator camera; shot after SETTLE frames)
CMDS=$(python3 -I - "$VPS" "$WARM" "$STEP" "$SETTLE" "$RES" "${UT4VIEW_TAIL_FRAMES:-0}" <<'PY'
import json, sys
vps = json.load(open(sys.argv[1])); vps = vps.get("viewpoints", vps) if isinstance(vps, dict) else vps
warm, step, settle, res = int(sys.argv[2]), int(sys.argv[3]), int(sys.argv[4]), sys.argv[5]
cmds = ["30:ke * StartMatch",  "%d:God" % (warm - 95), "35:ke * SetWeaponHand HAND_Hidden", "300:ke * SetWeaponHand HAND_Hidden", "%d:ke * SetWeaponHand HAND_Hidden" % (warm - 130),
        "%d:set CharacterMovementComponent GravityScale 0" % (warm - 110), "%d:SwitchWeapon 3" % (warm - 100), "%d:ke * SetWeaponHand HAND_Hidden" % (warm - 90), "%d:ShowFlag.SkeletalMeshes 0" % (warm - 30), "%d:ShowHUD" % (warm - 20)]
# BugItGo teleports the pawn and the character's teleport effect (white strands at screen centre) stayed in front of the camera in every shot: no effect classes
cmds.append("%d:set UTCharacter TeleportEffect ()" % (warm - 105))
for i, v in enumerate(vps):
    f = warm + i * step
    x, y, z = v["loc"]; p, yw, r = v.get("rot", [0, 0, 0])
    cmds.append("%d:BugItGo %g %g %g %g %g %g" % (f, x, y, z, p, yw, r))
    cmds.append("%d:BugIt" % (f + settle - 2))   # logs the camera pose actually reached ("BugItGo x y z p y r")
    cmds.append("%d:HighResShot %s" % (f + settle, res))
import os
if os.environ.get("UT4VIEW_EXTRA_CMDS"): cmds.append(os.environ["UT4VIEW_EXTRA_CMDS"].strip(","))
last = warm + (len(vps) - 1) * step + settle
frames = last + 40
# UT4VIEW_TAIL_CMDS ("<frame>:<command>,..." with frames RELATIVE to the tail start) + UT4VIEW_TAIL_FRAMES (frames they need): a probe run AFTER the last picture, in the same client start
# (looks and drops in one run).  The pictures come first, unchanged (same views, same frames).  The look part's changes (God, gravity 0, hidden meshes, HUD) are undone by the tail's own commands
# (droptail.sh with LOOKS_BEFORE=1), right after its first teleport: the last view can be far above the map (outside the world's bounds), where a pawn with gravity would be killed.
tail_frames = int(sys.argv[6])
if os.environ.get("UT4VIEW_TAIL_CMDS") and tail_frames > 0:
    t0 = last + 60
    for c in os.environ["UT4VIEW_TAIL_CMDS"].strip(",").split(","):
        f, _, rest = c.partition(":")
        if rest and f.strip().isdigit(): cmds.append("%d:%s" % (t0 + 20 + int(f), rest))
        elif c.strip(): cmds[-1] += "," + c          # a comma inside a command (none today): glue it back
    frames = t0 + 20 + tail_frames
print(",".join(cmds), end="")
print("\n%d\n%d\n%d" % (len(vps), frames, last + 60 if os.environ.get("UT4VIEW_TAIL_CMDS") and tail_frames > 0 else 0))
PY
)
NVP=$(echo "$CMDS" | sed -n 2p); FRAMES=$(echo "$CMDS" | sed -n 3p); TAILAT=$(echo "$CMDS" | sed -n 4p); CMDS=$(echo "$CMDS" | sed -n 1p)
[ "${TAILAT:-0}" = 0 ] || { WALL=$((WALL + ${UT4VIEW_TAIL_FRAMES:-0} / 15 + 60)); echo "[ut4view] probe tail from frame $TAILAT ($UT4VIEW_TAIL_FRAMES frames), wall limit ${WALL}s"; }
[ "${NVP:-0}" -ge 1 ] || { echo "no viewpoints"; exit 2; }

# pak dir = client paks + extra paks (hardlinks, copy as fallback; nothing in the client dir is modified)
for f in "$CLIENT"/UnrealTournament/Content/Paks/*; do ln -f "$f" "$MD/paks/" 2>/dev/null || cp "$f" "$MD/paks/"; done
for p in "${PAKS[@]:-}"; do [ -z "$p" ] && continue
  if [ -d "$p" ]; then for f in "$p"/*.pak; do ln -f "$f" "$MD/paks/" 2>/dev/null || cp "$f" "$MD/paks/"; done
  else ln -f "$p" "$MD/paks/" 2>/dev/null || cp "$p" "$MD/paks/"; fi; done
chmod -R a+rwX "$MD"

MNT=(); for d in "$CLIENT"/Engine/*; do b=$(basename "$d"); [ "$b" = Saved ] || MNT+=(-v "$d:/client/Engine/$b:ro"); done
for d in "$CLIENT"/UnrealTournament/*; do b=$(basename "$d"); [ "$b" = Saved ] || [ "$b" = Content ] || MNT+=(-v "$d:/client/UnrealTournament/$b:ro"); done
for d in "$CLIENT"/UnrealTournament/Content/*; do b=$(basename "$d"); [ "$b" = Paks ] || MNT+=(-v "$d:/client/UnrealTournament/Content/$b:ro"); done
MNT+=(-v "$MD/paks:/client/UnrealTournament/Content/Paks:ro")
ARGS=("${UT4VIEW_MAPURL:-$MAP}?Game=${MODE}?BotFill=0?ForceNoBots=1?ForceRespawn=1" -windowed -ResX=1280 -ResY=720 -nosound -unattended -NOSPLASH -log
      -nocrashreports -NoCrashReportClient -RenderOffscreen -benchmark -fps=$FPS -benchmarkseconds=$((FRAMES/FPS+2))
      -csvCaptureFrames=$FRAMES "-csvExecCmds=$CMDS" -ExecCmds="r.HighResScreenshotDelay 8")
CN="ut4view-$RUN-$MAP"; CN="${CN//[^A-Za-z0-9_.-]/_}"      # docker takes no "+" in a container name (FR-Heist+: rc=125, no run at all)
echo "[ut4view] $MAP mode=$MODE viewpoints=$NVP res=$RES frames=$FRAMES"
# one client at a time on a host: the "wait until no client runs" gates let several waiters start in the same moment
# (2026-12-25: four at once on host-a, one died in the GPU driver).  The lock is held until this script ends; a caller
# that switched the gate off (UT4VIEW_GATE=0) does not take it.
if [ "${UT4VIEW_GATE:-1}" = 1 ]; then exec 9>>"${UT4_CLIENT_LOCK:-/tmp/ut4-client.lock}"; L="${UT4_CLIENT_LOCK:-/tmp/ut4-client.lock}"
  # first come, first served, named maps first (client_queue.sh); a killed waiter must not let the run start without the lock: cq_lock only returns with the flock held
  . "$HERE/client_queue.sh"; cq_lock 9 "$L" "$MAP"
  echo "$$ $CN $(date -u +%FT%TZ)" > "$L.owner" 2>/dev/null; fi
# the memory gate of this host (mem_gate.py, one lock per host, the sum of the expected peaks of all our containers must stay within RAM minus 8 GB): this client's cap is reserved
# before the container starts and released when it is gone.  MEMGATE_PY names the file; else the places the hosts keep it (next to the check dir, in the work dir).  No file = no gate (MAPPORT_MEMGATE=0 also).
# No start (exit 75, "memory gate: no start") is no result: the callers treat it as later, never as a finding about the map.
MG=""; MGPY="${MEMGATE_PY:-}"
if [ -z "$MGPY" ]; then for _c in "$HERE/mem_gate.py" "$HERE/../mem_gate.py" "$HERE/../work-mapport/mem_gate.py" "$HERE/../../mapport-w/work-mapport/mem_gate.py" "$HERE/../../mem_gate.py"; do [ -f "$_c" ] && { MGPY="$_c"; break; }; done; fi
if [ -n "$MGPY" ] && [ -f "$MGPY" ] && [ "${MAPPORT_MEMGATE:-1}" != 0 ] && command -v python3 >/dev/null 2>&1; then
  _g=$(printf '%s' "${UT4VIEW_DOCKER_ARGS-}" | sed -n 's/.*--memory[ =]\([0-9]*\)g.*/\1/p'); [ -n "$_g" ] || { _g="${P3R_MEM:-12g}"; _g="${_g%[gG]}"; _g="${_g%%[!0-9]*}"; }; _mb=$(( ${_g:-12} * 1024 ))
  MG=$(python3 "$MGPY" reserve --mb "$_mb" --step client --name "$CN" ${MEMGATE_JOB:+--job "$MEMGATE_JOB"} --pid $$ --wait "${UT4VIEW_MEMGATE_WAIT_S:-3600}"); _mgrc=$?
  if [ "$_mgrc" != 0 ]; then echo "[ut4view] memory gate: no start (rc $_mgrc, cap ${_g:-12} GB)"; exit 75; fi
fi
START=$(date +%s)
docker rm -f "$CN" >/dev/null 2>&1
ENVA=(); for kv in ${UT4VIEW_ENV:-}; do ENVA+=(-e "$kv"); done
timeout -k 15 "$WALL" docker run --network none ${UT4VIEW_DOCKER_ARGS:-} ${ENVA[@]+"${ENVA[@]}"} --name "$CN" \
  --device /dev/dri --group-add "$(getent group render | cut -d: -f3)" --group-add "$(getent group video | cut -d: -f3)" \
  -u "$(id -u):$(id -g)" -e HOME=/home/ut -v "$MD/home:/home/ut" "${MNT[@]}" \
  -v "$MD/esaved:/client/Engine/Saved" -v "$MD/saved:/client/UnrealTournament/Saved" -w /client \
  "$IMAGE" ./UnrealTournament/Binaries/Linux/UnrealTournament UnrealTournament "${ARGS[@]}" >"$MD/stdout.log" 2>&1
RC=$?
# killed by the container's memory cap?  (docker's OOMKilled, read before the container is removed: the checker must not
# take such a run for a verdict on the map)
OOM=$(docker inspect -f '{{.State.OOMKilled}}' "$CN" 2>/dev/null); OOM=${OOM:-unknown}
docker rm -f "$CN" >/dev/null 2>&1
[ -z "$MG" ] || python3 "$MGPY" release "$MG" >/dev/null 2>&1
echo "[ut4view] client rc=$RC oom=$OOM wall=$(( $(date +%s)-START ))s"
python3 -I "$HERE/view_report.py" --map "$MAP" --dir "$MD" --viewpoints "$VPS" ${PREVIEW:+--preview "$PREVIEW"} --rc "$RC" --res "$RES"
RC2=$?
echo "[ut4view] report: $MD/report.html"
exit $RC2
