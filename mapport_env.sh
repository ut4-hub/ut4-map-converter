#!/usr/bin/env bash
# Shared, host-portable configuration for every mapport script.  Source it.
# Every path is an env var with the nixtop default, so the pipeline moves to
# another build host (picknode-02) by exporting these, not by editing scripts.
: "${MAPPORT_UE:=$HOME/workspace/ue58}"                 # UE5.8 engine + UT project root
: "${MAPPORT_CONTENT:=$HOME/workspace/ut4editor/extracted/UnrealTournamentEditor/UnrealTournament/Content}"
: "${MAPPORT_UEHOME:=$HOME/workspace/ue58-home}"        # editor \$HOME (DDC, config)
# Engine version: auto-detected from the tree (Engine/Build/Build.version), or
# forced with MAPPORT_UE_VERSION=5.9.  Supported: 5.8, 5.9.  The legs read it
# through ue_compat.py (which prefers the running editor's own version).
if [ -z "${MAPPORT_UE_VERSION:-}" ] && [ -f "$MAPPORT_UE/Engine/Build/Build.version" ]; then
  MAPPORT_UE_VERSION=$(python3 -c 'import json,sys; v=json.load(open(sys.argv[1])); print("%d.%d" % (v["MajorVersion"], v["MinorVersion"]))' "$MAPPORT_UE/Engine/Build/Build.version" 2>/dev/null || true)
fi
: "${MAPPORT_UE_VERSION:=5.8}"
case "$MAPPORT_UE_VERSION" in 5.8|5.9) ;; *) echo "mapport: engine $MAPPORT_UE_VERSION is untested (supported: 5.8, 5.9)" >&2;; esac
export MAPPORT_UE_VERSION
: "${MAPPORT_DATA:=/mnt/vms}"                           # bind-mounted 1:1 into the container
: "${MAPPORT_WORK:=$MAPPORT_DATA/work-mapport}"         # batch workdir (scripts + per-map logs)
: "${MAPPORT_RECOVERED:=$MAPPORT_DATA/recovered}"       # per-map export bundles
: "${MAPPORT_PAKS:=$MAPPORT_DATA/ut4-archive/blitz-maps/paks}"
: "${MAPPORT_EDITOR_IMAGE:=ut4-mapport-editor:latest}"  # docker/Dockerfile.editor
# Memory cap for every editor/cook/lightmass container.  The build host also
# runs unrelated VMs: the cap + oom-score-adj make the CONTAINER the OOM victim,
# never a VM.  memory-swap == memory => the container cannot push the host
# further into swap.
: "${MAPPORT_MEM:=8g}"
: "${MAPPORT_CPUS:=12}"
: "${MAPPORT_WORKDIR:=$MAPPORT_WORK}"                    # name the audit/gate legs read
export MAPPORT_WORKDIR
# MAPPORT_DOCKER_EXTRA: host-wide extra `docker run` args (e.g. scratch mounts over
# the engine tree's Saved/ dirs when the tree is shared and must stay untouched).
export MAPPORT_UE MAPPORT_CONTENT MAPPORT_UEHOME MAPPORT_DATA MAPPORT_WORK \
       MAPPORT_RECOVERED MAPPORT_PAKS MAPPORT_EDITOR_IMAGE MAPPORT_MEM MAPPORT_CPUS

# The build host may be memory-starved by co-hosted VMs: a userspace OOM
# killer (earlyoom/systemd-oomd) then SIGTERMs the editor mid-leg (exit 143)
# and the leg silently yields no verdict.  mapport_wait_mem blocks until
# MAPPORT_MIN_AVAIL_MB is available (gives up after MAPPORT_MEM_WAIT_S and
# launches anyway); the launchers retry a 143/137 exit once after waiting.
: "${MAPPORT_MIN_AVAIL_MB:=5000}"
: "${MAPPORT_MEM_WAIT_S:=300}"
mapport_wait_mem() {
  local t=0 a
  while :; do
    a=$(awk '/MemAvailable/{print int($2/1024)}' /proc/meminfo)
    [ "${a:-0}" -ge "$MAPPORT_MIN_AVAIL_MB" ] && return 0
    [ $t -ge "$MAPPORT_MEM_WAIT_S" ] && { echo "mapport: only ${a}MB available after ${t}s wait - launching anyway" >&2; return 1; }
    sync; sleep 20; t=$((t+20))
  done
}
# mapport_docker <container-name> <args...>: run something inside the editor
# image with the engine at /ue, the uncooked content tree mounted over the
# project Content dir, and the data volume at its host path.
mapport_docker() {
  local name="$1"; shift
  docker rm -f "$name" >/dev/null 2>&1
  # No network by default: nothing in the pipeline needs one (Lightmass/Swarm
  # talk over the container's own loopback), and with a network the engine's
  # CrashReportClient uploads crash reports of this project to Epic.
  docker run --rm --name "$name" --network "${MAPPORT_DOCKER_NET:-none}" \
    --memory "$MAPPORT_MEM" --memory-swap "$MAPPORT_MEM" --oom-score-adj 1000 \
    --cpus "$MAPPORT_CPUS" \
    -v "$MAPPORT_UE:/ue" -v "$MAPPORT_CONTENT:/ue/UnrealTournament/Content" \
    -v "$MAPPORT_DATA:$MAPPORT_DATA" \
    -v "$MAPPORT_UEHOME:/uehome" -w /ue -u "$(id -u):$(id -g)" -e HOME=/uehome \
    --env-file <(env | grep "^MAPPORT_" || true) \
    ${MAPPORT_DOCKER_ARGS:-} ${MAPPORT_DOCKER_EXTRA:-} \
    "$MAPPORT_EDITOR_IMAGE" "$@"
}
