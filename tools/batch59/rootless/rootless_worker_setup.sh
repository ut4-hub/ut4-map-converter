#!/usr/bin/env bash
# rootless_worker_setup.sh <base dir>
# One-time set-up of a ROOTLESS editor build worker: no host root, no packages, no services.  Needs: docker usable by
# this user, a kernel NFSv4 client (the docker daemon does the mounts), python3/rsync/flock on the host, and
# <base dir>/rootless_host.env (from rootless_host.env.example) plus the inputs rootless_push_inputs.sh puts in <base dir>/in/.
# What it creates (and rootless_worker_teardown.sh removes): docker volumes $RL_PREFIX-* (read-only NFS definitions),
# the editor image when it was not there, and files under <base dir> ONLY:
#   ue-stub/       top-level files of the engine tree + Engine/Build/Build.version (what host-side scripts read);
#                  in the containers Engine/ and UnrealTournament/ are the READ-ONLY NFS tree
#   Content/       local copy of the uncooked content tree (host-side legs scan it and the editor writes it)
#   ue59-scratch/  local copies of the five engine dirs the editor writes (Int Bin Prog Ddc Udp, with the Lightmass
#                  files from in/uppers/) and the two Saved dirs
#   ut4-map-converter/, work-mapport/   the clone and the legs exactly as pushed (= the batch host's live set)
#   ddc-local/    this worker's own derived-data store (cold at first; keep it between maps)
#   uehome/ recovered/ mapsrc-out/ state/
# Idempotent: finished steps are skipped (markers).  Ends with rootless_preflight.sh.
set -euo pipefail
RL_BASE="${1:?base dir}"; HERE="$(cd "$(dirname "$(readlink -f "$0")")" && pwd)"
. "$HERE/rootless_lib.sh"
: "${RL_NFS_ADDR:?}" "${RL_NFS_UE:?}" "${RL_NFS_CONTENT:?}"
S="$RL_S"; IN="$RL_BASE/in"; ST="$RL_STATE"; mkdir -p "$ST" "$S"
say() { echo "rootless_setup $(rl_now): $*"; }
repo="${RL_IMAGE%%:*}"
if [ ! -f "$ST/before.txt" ]; then   # before-state: only OUR names, plus counts and disk
  { echo "utc $(rl_now)"; echo "df:"; df -h "$RL_BASE" /var/lib/docker 2>/dev/null
    echo "images total: $(docker images -q | wc -l); image $RL_IMAGE present: $(docker image inspect "$RL_IMAGE" >/dev/null 2>&1 && echo yes || echo no)"
    echo "images of repository $repo:"; docker images --format '{{.Repository}}:{{.Tag}} {{.ID}} {{.Size}}' "$repo"
    echo "volumes total: $(docker volume ls -q | wc -l); volumes named $RL_PREFIX-*: $(docker volume ls -q | grep -c "^$RL_PREFIX-" || true)"
    echo "containers named *-w$RL_WORKER_ID or $RL_PREFIX-*: $(docker ps -a --format '{{.Names}}' | grep -cE -- "(-w$RL_WORKER_ID\$|^$RL_PREFIX-)" || true)"
  } > "$ST/before.txt"
fi
touch "$ST/created.volumes" "$ST/created.images"
mkvol() {
  docker volume inspect "$1" >/dev/null 2>&1 && return 0
  docker volume create --driver local --opt type=nfs --opt "o=addr=$RL_NFS_ADDR,$RL_NFS_OPTS" --opt "device=:$2" \
    --label "ut4.rootless=$RL_PREFIX" "$1" >/dev/null
  echo "$1" >> "$ST/created.volumes"; say "volume $1 -> $RL_NFS_ADDR:$2 ($RL_NFS_OPTS)"
}
mkvol "$RL_VOL_UE" "$RL_NFS_UE"; mkvol "$RL_VOL_CONTENT" "$RL_NFS_CONTENT"
if ! docker image inspect "$RL_IMAGE" >/dev/null 2>&1; then
  [ -f "$IN/editor-image.tar" ] || { say "FATAL: image $RL_IMAGE not loaded and $IN/editor-image.tar missing"; exit 3; }
  docker load -i "$IN/editor-image.tar"; echo "$RL_IMAGE" >> "$ST/created.images"; say "loaded $RL_IMAGE"
  rm -f "$IN/editor-image.tar"
fi
# cpvol <container name> <volume> <subpath or .> <dst dir>: copy a tree out of a read-only NFS volume (helper
# container under the worker's limits, no network of its own, this user's uid)
cpvol() {
  mkdir -p "$4"
  docker run --rm --name "$1" --network none $(rl_limits) -u "$(id -u):$(id -g)" \
    -v "$2:/src:ro" -v "$4:/dst" --entrypoint sh "$RL_IMAGE" -c "cd '/src/$3' && tar cf - . | tar xf - -C /dst"
}
if [ ! -f "$RL_BASE/Content/.rootless-content-complete" ]; then
  say "copying the content tree (once) ..."; t=$(date +%s)
  cpvol "$RL_PREFIX-copy-content" "$RL_VOL_CONTENT" . "$RL_BASE/Content"
  date -u +%FT%TZ > "$RL_BASE/Content/.rootless-content-complete"; say "content tree: $(du -sh "$RL_BASE/Content" | cut -f1) in $(( $(date +%s)-t ))s"
fi
for x in "Int UnrealTournament/Intermediate" "Bin Engine/Binaries/Linux" "Prog Engine/Programs" "Ddc UnrealTournament/DerivedDataCache" "Udp Engine/Plugins/Messaging/UdpMessaging"; do
  set -- $x
  if [ ! -f "$S/$1/.rootless-copied" ]; then
    cpvol "$RL_PREFIX-copy-$(echo "$1" | tr A-Z a-z)" "$RL_VOL_UE" "$2" "$S/$1"
    # files the source tree lacks or that its workers keep in an overlay upper dir (Lightmass: embree/tbb/AgentInterface, UdpMessaging module)
    [ -d "$IN/uppers/$1" ] && cp -a "$IN/uppers/$1/." "$S/$1/"
    date -u +%FT%TZ > "$S/$1/.rootless-copied"; say "$S/$1: $(du -sh "$S/$1" | cut -f1)"
  fi
done
mkdir -p "$S/ProjSaved" "$S/EngSaved" "$RL_BASE/uehome" "$RL_BASE/recovered" "$RL_BASE/mapsrc-out" "$RL_BASE/ue-stub/Engine/Build" "$RL_BASE/ue-stub/UnrealTournament"
if [ ! -f "$RL_BASE/ue-stub/Engine/Build/Build.version" ]; then
  docker run --rm --name "$RL_PREFIX-copy-stub" --network none $(rl_limits) -u "$(id -u):$(id -g)" -v "$RL_VOL_UE:/src:ro" -v "$RL_BASE/ue-stub:/dst" \
    --entrypoint sh "$RL_IMAGE" -c 'cd /src && for f in *; do if [ -f "$f" ]; then cat "$f" > "/dst/$f"; fi; done; cat Engine/Build/Build.version > /dst/Engine/Build/Build.version'
fi
# the clone and the legs, exactly as pushed
[ -d "$RL_BASE/ut4-map-converter" ] || { [ -d "$IN/ut4-map-converter" ] && mv "$IN/ut4-map-converter" "$RL_BASE/ut4-map-converter"; }
if [ ! -f "$RL_BASE/work-mapport/run_editor.sh" ]; then
  [ -d "$IN/work-legs" ] || { say "FATAL: $IN/work-legs missing (rootless_push_inputs.sh)"; exit 3; }
  mkdir -p "$RL_BASE/work-mapport/batch59/logs"; cp -a "$IN/work-legs/." "$RL_BASE/work-mapport/"
fi
# DDC: a LOCAL store at the wrappers' shared-DDC knob (same cache graph and arguments on every leg as on the batch
# hosts); it starts cold and persists across maps.  Nothing is written to any other host's cache.
mkdir -p "$RL_BASE/ddc-local"; : > "$RL_BASE/ddc-local/.ut4-ddc"
cat > "$RL_BASE/mapport_host.env.new" <<ENV
# rootless worker host configuration (UE 5.9), written by rootless_worker_setup.sh $(rl_now): \`. mapport_host.env\`
# Engine tree: READ-ONLY NFS docker volume $RL_VOL_UE (Engine/ and UnrealTournament/ mounted by sub-path); MAPPORT_UE is a
# stub with the files host-side scripts read.  Every dir the editor writes is a local dir under ue59-scratch/.
export MAPPORT_UE=$RL_BASE/ue-stub
export MAPPORT_CONTENT=$RL_BASE/Content
export MAPPORT_UEHOME=$RL_BASE/uehome
export MAPPORT_DATA=$RL_BASE
export MAPPORT_EDITOR_IMAGE=$RL_IMAGE
export MAPPORT_MEM=${RL_MEM:-12g} MAPPORT_CPUS=${RL_CPUS:-8} MAPPORT_MIN_AVAIL_MB=${RL_MIN_AVAIL_MB:-5000}
export MAPPORT_WORKER_ID=$RL_WORKER_ID
export MAPPORT_REBAKE_GPU=${RL_REBAKE_GPU:-none}
export PATH=$RL_BASE/bin:\$PATH
export ZLIBNG_PATH=$RL_BASE/work-mapport/libz-ng.so
export MAPPORT_DOCKER_EXTRA="--cpu-shares ${RL_CPU_SHARES:-256} --mount type=volume,src=$RL_VOL_UE,dst=/ue/Engine,volume-subpath=Engine,readonly --mount type=volume,src=$RL_VOL_UE,dst=/ue/UnrealTournament,volume-subpath=UnrealTournament,readonly -v $S/ProjSaved:/ue/UnrealTournament/Saved -v $S/EngSaved:/ue/Engine/Saved -v $S/Int:/ue/UnrealTournament/Intermediate -v $S/Bin:/ue/Engine/Binaries/Linux -v $S/Prog:/ue/Engine/Programs -v $S/Ddc:/ue/UnrealTournament/DerivedDataCache -v $S/Udp:/ue/Engine/Plugins/Messaging/UdpMessaging"
export MAPPORT_EDITOR_ARGS="-EnablePlugins=PythonScriptPlugin,EditorScriptingUtilities,GPULightmass"
export MAPPORT_DDC=$RL_BASE/ddc-local
export MAPPORT_BASEPAK_LIST=$RL_BASE/work-mapport/basepak-linux.txt
export MAPPORT_BASEPAK_FLOOR=$RL_BASE/work-mapport/basepak-floor-linux.list
ENV
mv "$RL_BASE/mapport_host.env.new" "$RL_BASE/mapport_host.env"
say "set-up done; preflight:"
"$HERE/rootless_preflight.sh" "$RL_BASE" && say "PREFLIGHT OK"
