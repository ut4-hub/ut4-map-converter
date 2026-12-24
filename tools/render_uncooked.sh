#!/usr/bin/env bash
# render_uncooked.sh <Map package path> <viewpoints.json> <out dir> [game mode]
# Screenshot the UNCOOKED map from the editor binary in -game mode at the same
# viewpoints the client check uses.  Purpose: split "the bake is wrong" from
# "the cook/pak/client is wrong" -- if a surface is black here too, the defect
# is in the map or its built lighting, not in cooking.
set -uo pipefail
. "$(dirname "$(readlink -f "$0")")/../mapport_env.sh"
PKG="$1"; VPS="$2"; OUT="$3"; MODE="${4:-DM}"; mkdir -p "$OUT"; chmod a+rwx "$OUT"
read -r CMDS LAST < <(python3 - "$VPS" <<'PY'
import json, sys
v = json.load(open(sys.argv[1])); v = v.get("viewpoints", v) if isinstance(v, dict) else v
warm, step, settle, cmds = 900, 60, 35, []
for i, p in enumerate(v):
    f = warm + i * step; x, y, z = p["loc"]; pi, yw, r = p.get("rot", [0, 0, 0])
    cmds.append("%d:BugItGo %g %g %g %g %g %g" % (f, x, y, z, pi, yw, r)); cmds.append("%d:HighResShot 1280x720" % (f + settle))
print(",".join(cmds).replace(" ", "\x01"), warm + len(v) * step + 40)
PY
)
CMDS=${CMDS//$'\x01'/ }
GPU=""; [ -e /dev/dri/renderD128 ] && GPU="--device /dev/dri --group-add $(stat -c %g /dev/dri/renderD128)"
MAPPORT_DOCKER_ARGS="$GPU -v $OUT:/ue/UnrealTournament/Saved/Screenshots" mapport_docker "ut4-render-$$" \
  ./UnrealTournament/Binaries/Linux/UnrealTournamentEditor /ue/UnrealTournament/UnrealTournament.uproject \
  "$PKG?Game=$MODE?BotFill=0?ForceNoBots=1" -game -windowed -ResX=1280 -ResY=720 -RenderOffscreen -nosound -unattended -nosplash \
  -nocrashreports -benchmark -fps=30 -benchmarkseconds=$(( LAST / 30 + 15 )) -csvCaptureFrames=$LAST "-csvExecCmds=$CMDS" \
  -stdout -NoLogTimes ${MAPPORT_EDITOR_ARGS:-} $MAPPORT_DDC_ARGS > "$OUT/render.log" 2>&1
echo "render rc=$? shots=$(find "$OUT" -name '*.png' | wc -l) -> $OUT"
