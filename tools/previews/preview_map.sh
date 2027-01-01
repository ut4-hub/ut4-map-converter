#!/usr/bin/env bash
# preview_map.sh <client-dir> <Map> <map.pak> <out-prefix>
#
# Record the short preview clip of one cooked map: <out-prefix>.mp4 (480x270, about 7 s, no HUD,
# under 1 MB) and <out-prefix>.jpg (poster).  Two client runs on the GPU: a bot match that finds the
# routes (preview_path.py), then the camera flight along them.  Each run takes the host's UT client
# lock behind every other waiter, so checks and tests go first.  Exit 75 = not enough free memory.
#
# Env PREVIEW_IMAGE (ut4-mapport-editor:mesa24), PREVIEW_FFMPEG_IMAGE (ut4-previews-ffmpeg),
#     PREVIEW_MEM_G (14), PREVIEW_KEEP=1 keeps the work dir (<out-prefix>.work).
set -u
[ $# -eq 4 ] || { sed -n '2,12p' "$0"; exit 2; }
HERE="$(cd "$(dirname "$0")" && pwd)"
CLIENT="$(cd "$1" && pwd)"; MAP="$2"; PAK="$(cd "$(dirname "$3")" && pwd)/$(basename "$3")"
mkdir -p "$(dirname "$4")"; OUT="$(cd "$(dirname "$4")" && pwd)/$(basename "$4")"
IMAGE="${PREVIEW_IMAGE:-ut4-mapport-editor:mesa24}"; FFI="${PREVIEW_FFMPEG_IMAGE:-ut4-previews-ffmpeg}"; MEM="${PREVIEW_MEM_G:-14}"
W="$OUT.work"; rm -rf "$W"; mkdir -p "$W/paks" "$W/frames"
ONEXIT=':'; [ "${PREVIEW_KEEP:-0}" = 1 ] || ONEXIT='rm -rf "$W"'
trap "$ONEXIT" EXIT
case "$MAP" in CTF-*) MODE=CTF;; FR-*) MODE=FlagRun;; TDM-*) MODE=TDM;; DUEL-*) MODE=Duel;; *) MODE=DM;; esac

for f in "$CLIENT"/UnrealTournament/Content/Paks/* "$PAK"; do ln -f "$f" "$W/paks/" 2>/dev/null || cp "$f" "$W/paks/"; done

# client <tag> <map url> <options> <csv frames> <commands> <wall seconds> <log line of the last command> <its count>
client() {
  local tag=$1 url=$2 opts=$3 frames=$4 cmds=$5 wall=$6 mark=$7 count=$8 avail cn d b
  local MNT=()
  [ "${#cmds}" -le 14000 ] || { echo "command list too long (${#cmds})"; return 2; }
  exec 9>>/tmp/ut4-client.lock
  CQ_PRIO=9; . "$HERE/client_queue.sh"; cq_lock 9 /tmp/ut4-client.lock "preview-$MAP"
  trap "$ONEXIT" EXIT                 # cq_lock sets its own EXIT trap: put ours back
  avail=$(awk '/MemAvailable/{print int($2/1048576)}' /proc/meminfo)
  if [ "$avail" -lt $((MEM + 4)) ]; then echo "only ${avail} GB available"; exec 9>&-; return 75; fi
  cn="ut4view-preview-$$-$tag"
  echo "$$ $cn $(date -u +%FT%TZ)" > /tmp/ut4-client.lock.owner 2>/dev/null
  rm -rf "$W/saved" "$W/esaved" "$W/home"; mkdir -p "$W/saved" "$W/esaved" "$W/home"; chmod -R a+rwX "$W"
  for d in "$CLIENT"/Engine/*; do b=$(basename "$d"); [ "$b" = Saved ] || MNT+=(-v "$d:/client/Engine/$b:ro"); done
  for d in "$CLIENT"/UnrealTournament/*; do b=$(basename "$d"); [ "$b" = Saved ] || [ "$b" = Content ] || MNT+=(-v "$d:/client/UnrealTournament/$b:ro"); done
  for d in "$CLIENT"/UnrealTournament/Content/*; do b=$(basename "$d"); [ "$b" = Paks ] || MNT+=(-v "$d:/client/UnrealTournament/Content/$b:ro"); done
  timeout -k 15 "$wall" docker run --network none --name "$cn" --memory "${MEM}g" --memory-swap "${MEM}g" --cpu-shares 256 \
    --device /dev/dri --group-add "$(getent group render | cut -d: -f3)" --group-add "$(getent group video | cut -d: -f3)" \
    -u "$(id -u):$(id -g)" -e HOME=/home/ut -v "$W/home:/home/ut" "${MNT[@]}" -v "$W/paks:/client/UnrealTournament/Content/Paks:ro" \
    -v "$W/esaved:/client/Engine/Saved" -v "$W/saved:/client/UnrealTournament/Saved" -w /client \
    "$IMAGE" ./UnrealTournament/Binaries/Linux/UnrealTournament UnrealTournament "$url?Game=$MODE?$opts" \
    -windowed -ResX=640 -ResY=360 -nosound -unattended -NOSPLASH -log -nocrashreports -NoCrashReportClient -RenderOffscreen \
    -benchmark -fps=30 -benchmarkseconds=$(( frames * 8 / 5 / 30 + 5 )) -csvCaptureFrames="$frames" "-csvExecCmds=$cmds" \
    -ExecCmds="r.HighResScreenshotDelay 4" > "$W/$tag.log" 2>&1 9>&- &
  local run=$!
  # no need to wait for the rest of the benchmark once the last command is done; and some GPUs hang while the
  # client shuts down
  while kill -0 $run 2>/dev/null; do
    if [ "$(grep -ac "$mark" "$W/$tag.log" 2>/dev/null || true)" -ge "$count" ] 2>/dev/null || grep -aq "Engine exit requested" "$W/$tag.log" 2>/dev/null; then
      sleep 8; docker rm -f "$cn" >/dev/null 2>&1; break
    fi
    sleep 3
  done
  wait $run
  echo "$tag client rc=$? $(date -u +%T)"
  docker rm -f "$cn" >/dev/null 2>&1
  exec 9>&-
}

{ read -r PFRAMES; read -r PCMDS; } < <(python3 -I "$HERE/preview_path.py" probe-cmds)
URL="/Game/RecoveredMaps/$MAP"
client probe "$URL" "BotFill=8?SpectatorOnly=1" "$PFRAMES" "$PCMDS" 900 "CsvExecCommand : getall CapsuleComponent" 240 || exit $?
if ! grep -aq "/$MAP\.$MAP:PersistentLevel\." "$W/probe.log"; then
  URL="$MAP"                      # not under RecoveredMaps: the short name
  client probe "$URL" "BotFill=8?SpectatorOnly=1" "$PFRAMES" "$PCMDS" 900 "CsvExecCommand : getall CapsuleComponent" 240 || exit $?
fi
grep -aq "/$MAP\.$MAP:PersistentLevel\." "$W/probe.log" || { echo "FAIL: the map did not load"; cp "$W/probe.log" "$OUT.probe.log"; exit 1; }
PLAN=$(python3 -I "$HERE/preview_path.py" path "$W/probe.log" "$MAP" "$W/cmds.txt") || { echo "FAIL: no camera path"; cp "$W/probe.log" "$OUT.probe.log"; exit 1; }
echo "plan: $PLAN"
RFRAMES=$(echo "$PLAN" | sed 's/^frames=\([0-9]*\).*/\1/'); SHOTS=$(echo "$PLAN" | sed 's/.* shots=\([0-9]*\).*/\1/')
client record "$URL" "BotFill=0?ForceNoBots=1?ForceRespawn=1" "$RFRAMES" "$(cat "$W/cmds.txt")" 900 "High resolution screenshot saved" "$SHOTS" || exit $?

i=0
for f in $(ls "$W"/saved/Screenshots/Linux/*.png 2>/dev/null | sort); do printf -v n '%04d' "$i"; mv "$f" "$W/frames/$n.png"; i=$((i + 1)); done
echo "frames captured: $i of $SHOTS"
[ "$i" -ge $((SHOTS - 2)) ] || { echo "FAIL: capture incomplete"; cp "$W/record.log" "$OUT.record.log"; exit 1; }

ff() { docker run --rm --network none --cpu-shares 256 -u "$(id -u):$(id -g)" -v "$W:/w" -w /w "$FFI" ffmpeg -nostdin -hide_banner -y "$@"; }
for crf in 27 31 35 39; do
  ff -loglevel error -framerate 15 -i frames/%04d.png -vf scale=480:270:flags=lanczos -c:v libx264 -preset slow -crf $crf -pix_fmt yuv420p -an -movflags +faststart clip.mp4 || exit 1
  [ "$(stat -c %s "$W/clip.mp4")" -le 900000 ] && break
done
# a clip that is black nearly all the way is a failure, not a preview
BRIGHT=$(ff -i clip.mp4 -vf signalstats,metadata=print:key=lavfi.signalstats.YAVG -f null - 2>&1 | grep -o "YAVG=[0-9.]*" | awk -F= '{n++; if ($2 > 28) b++} END {print n ? int(100 * b / n) : 0}')
[ "$BRIGHT" -ge 35 ] || { echo "FAIL: dark clip (only $BRIGHT % of the frames show something)"; cp "$W/clip.mp4" "$OUT.dark.mp4"; exit 1; }
# poster: the frame with the most detail (the largest png) in the first third, which shows the flag
POSTER=$(cd "$W/frames" && ls | head -34 | xargs stat -c '%s %n' | sort -rn | head -1 | cut -d' ' -f2)
ff -loglevel error -i "frames/$POSTER" -vf scale=480:270:flags=lanczos -q:v 4 poster.jpg || exit 1
cp "$W/clip.mp4" "$OUT.mp4"; cp "$W/poster.jpg" "$OUT.jpg"
echo "OK: $OUT.mp4 $(stat -c %s "$OUT.mp4") bytes, bright=$BRIGHT%"
