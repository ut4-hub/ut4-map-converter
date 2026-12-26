#!/usr/bin/env bash
# rootless_worker_setup.sh <base dir>
# One-time set-up of a ROOTLESS editor build worker: no host root, no packages, no services.  Needs: docker usable by
# this user, a kernel NFSv4 client (the docker daemon does the mounts), python3/rsync/flock on the host, and
# <base dir>/rootless_host.env (from rootless_host.env.example) plus the inputs rootless_push_inputs.sh puts in <base dir>/in/.
# What it creates (and rootless_worker_teardown.sh removes): docker volumes $RL_PREFIX-* (read-only NFS definitions),
# the editor image when it was not there, and files under <base dir> ONLY:
#   ue-stub/       top-level files of the engine tree + Engine/Build/Build.version (what host-side scripts read);
#                  in the containers Engine/ and UnrealTournament/ are the READ-ONLY NFS tree
#   Content/       RL_CONTENT_MODE=copy: local copy of the uncooked content tree (host-side legs scan it, the editor
#                  writes it); RL_CONTENT_MODE=nfs: a names-only view, content read-only over NFS, RecoveredMaps/ local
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
C="$RL_CONTENT_DIR"; content_mounts=""
if [ "$RL_CONTENT_MODE" = nfs ]; then
  # Content stays on the NFS source.  $C (what the wrappers bind at /ue/UnrealTournament/Content) is a VIEW: the tree's
  # top-level files, RecoveredMaps/ as a real local dir (the only place this pipeline's legs save: per-map scratch),
  # and for every other top-level dir a names-only skeleton (dirs + zero-byte files).  In the containers each of those
  # dirs is covered by the read-only NFS volume (volume-subpath), so the editor sees the real files; on the host the
  # skeleton answers the existence checks of host-side legs (recover_list.py, audit_census.py).  No package bytes are copied.
  if [ ! -f "$C/.rootless-content-complete" ]; then
    say "content view (names only) ..."; t=$(date +%s); mkdir -p "$C/RecoveredMaps"
    docker run --rm --name "$RL_PREFIX-copy-content" --network none $(rl_limits) -u "$(id -u):$(id -g)" -v "$RL_VOL_CONTENT:/src:ro" -v "$C:/dst" \
      --entrypoint sh "$RL_IMAGE" -c 'cd /src && for f in *; do if [ -f "$f" ]; then cat "$f" > "/dst/$f"; fi; done
        find . -mindepth 1 -path ./RecoveredMaps -prune -o -type d -print0 | (cd /dst && xargs -0 -r mkdir -p)
        find . -mindepth 2 -path "./RecoveredMaps/*" -prune -o -type f -print0 | (cd /dst && xargs -0 -r touch)
        for d in */; do d=${d%/}; [ "$d" = RecoveredMaps ] || echo "$d"; done > /dst/.rootless-content-nfs'
    grep -q '[ ,"]' "$C/.rootless-content-nfs" && { say "FATAL: a top-level content dir name has a space, comma or quote"; exit 3; }
    date -u +%FT%TZ > "$C/.rootless-content-complete"
    say "content view: $(wc -l < "$C/.rootless-content-nfs") dirs over NFS, $(find "$C" -type f | wc -l) names, $(du -sh "$C" | cut -f1) in $(( $(date +%s)-t ))s"
  fi
  if [ "${RL_CONTENT_LAYER:-0}" = 1 ]; then
    # writable layer: every top-level dir is a local FARM (real dirs, one symlink per package to the read-only volume, which is
    # mounted at /c); packages the editor creates are real files in the farm, owned by this container run, and leave through
    # the hand-off (rootless_layer_harvest.sh).  Nothing is written to the volume, and nothing needs more privilege.
    L="$RL_BASE/content-layer"
    if [ ! -f "$L/.farm-complete" ] || [ "$C/.rootless-content-complete" -nt "$L/.farm-complete" ]; then
      say "content layer (symlink farm) ..."; mkdir -p "$L"
      docker run -i --rm --name "$RL_PREFIX-copy-layer" --network none $(rl_limits) -u "$(id -u):$(id -g)" -v "$RL_VOL_CONTENT:/src:ro" -v "$L:/dst" \
        --entrypoint sh "$RL_IMAGE" -c 'while read -r d; do [ -d "/src/$d" ] || continue; mkdir -p "/dst/$d"
            (cd /src && find "$d" -type d -print0) | (cd /dst && xargs -0 -r mkdir -p)
            (cd /src && find "$d" -type f -print0) | (cd /dst && xargs -0 -r -n1 sh -c '"'"'ln -sfn "/c/$0" "$0"'"'"')
          done' < "$C/.rootless-content-nfs"
      date -u +%FT%TZ > "$L/.farm-complete"; say "content layer: $(find "$L" -type l | wc -l) links, $(du -sh "$L" | cut -f1)"
    fi
    # each farm dir is bound twice: at the editor's own Content path and at the host-view path (scripts that take MAPPORT_CONTENT as an os path inside the container see the base through MAPPORT_DATA)
    while read -r d; do content_mounts="$content_mounts -v $L/$d:/ue/UnrealTournament/Content/$d -v $L/$d:$C/$d"; done < "$C/.rootless-content-nfs"
    content_mounts="$content_mounts -v $RL_VOL_CONTENT:/c:ro"
  else
  while read -r d; do content_mounts="$content_mounts --mount type=volume,src=$RL_VOL_CONTENT,dst=/ue/UnrealTournament/Content/$d,volume-subpath=$d,readonly"; done < "$C/.rootless-content-nfs"
  fi
elif [ ! -f "$C/.rootless-content-complete" ]; then
  say "copying the content tree (once) ..."; t=$(date +%s)
  cpvol "$RL_PREFIX-copy-content" "$RL_VOL_CONTENT" . "$C"
  date -u +%FT%TZ > "$C/.rootless-content-complete"; say "content tree: $(du -sh "$C" | cut -f1) in $(( $(date +%s)-t ))s"
fi
for x in "Int UnrealTournament/Intermediate" "Bin Engine/Binaries/Linux" "Prog Engine/Programs" "Ddc UnrealTournament/DerivedDataCache" "Udp Engine/Plugins/Messaging/UdpMessaging"; do
  set -- $x
  if [ ! -f "$S/$1/.rootless-copied" ]; then
    cpvol "$RL_PREFIX-copy-$(echo "$1" | tr A-Z a-z)" "$RL_VOL_UE" "$2" "$S/$1"
    # files the source tree lacks or that its workers keep in an overlay upper dir (Lightmass: embree/tbb/AgentInterface, UdpMessaging module)
    [ -d "$IN/uppers/$1" ] && cp -a "$IN/uppers/$1/." "$S/$1/" && chmod -R u+w "$S/$1"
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
# RL_NFS_DDC (optional): the batch's shared DDC, READ-ONLY.  A cold store is not workable (host-d: 18 min of global shader
# compiles in the bake, and a cook that had not finished after 47 min; with the shared store both take minutes).
# The store's data dirs (Buckets, Content) are mounted from the NFS volume over the local store dir by volume-subpath:
# reads hit the shared store, nothing can be written to it, new results stay in the editor's own local cache (uehome).
ddc_mounts=""
if [ -n "${RL_NFS_DDC:-}" ]; then
  mkvol "$RL_VOL_DDC" "$RL_NFS_DDC"
  for d in Buckets Content; do
    if [ -n "$(ls -A "$RL_BASE/ddc-local/$d" 2>/dev/null)" ]; then mkdir -p "$RL_BASE/ddc-local.cold"; mv "$RL_BASE/ddc-local/$d" "$RL_BASE/ddc-local.cold/$d"; fi
    mkdir -p "$RL_BASE/ddc-local/$d"
    ddc_mounts="$ddc_mounts --mount type=volume,src=$RL_VOL_DDC,dst=$RL_BASE/ddc-local/$d,volume-subpath=$d,readonly"
  done
fi
# RL_SHADER_WORKERS: cap on ShaderCompileWorker processes (the engine starts cores-3 of them whatever --cpus says; 13
# workers were 2 GiB on top of a 9 GiB bake editor under a 12 GiB cap).  It rides on MAPPORT_COLLISION_ARGS, the one
# wrapper knob that reaches EVERY editor leg including the bake and the cook; the collision argument itself is kept.
shader_line="# shader workers: engine default"
if [ -n "${RL_SHADER_WORKERS:-}" ]; then
  unused=$(( $(nproc) - RL_SHADER_WORKERS )); [ $unused -lt 1 ] && unused=1
  shader_line="export MAPPORT_COLLISION_ARGS=\"-ini:Engine:[ConsoleVariables]:p.BodySetupSkipDDCThreshold=2000000000 -ini:Engine:[DevOptions.Shaders]:NumUnusedShaderCompilingThreads=$unused -ini:Engine:[DevOptions.Shaders]:PercentageUnusedShaderCompilingThreads=0\""
fi
# RL_COOK_MAXMB: the cook's MemoryMaxUsedPhysical (rebake.sh MAPPORT_COOK_MAXMB, default 4500).  RL_MAX_BUNDLE_MB: the
# remote worker does not claim maps whose mapsrc bundle is larger (batch59_worker_remote.sh MAPPORT_MAX_BUNDLE_MB)
knob_line="# cook memory / bundle-size limit: defaults"
[ -z "${RL_COOK_MAXMB:-}" ] || knob_line="export MAPPORT_COOK_MAXMB=$RL_COOK_MAXMB"
[ -z "${RL_MAX_BUNDLE_MB:-}" ] || knob_line="$knob_line"$'\n'"export MAPPORT_MAX_BUNDLE_MB=$RL_MAX_BUNDLE_MB"
cat > "$RL_BASE/$RL_HOSTENV.new" <<ENV
# rootless worker host configuration (UE 5.9), written by rootless_worker_setup.sh $(rl_now): \`. mapport_host.env\`
# Engine tree: READ-ONLY NFS docker volume $RL_VOL_UE (Engine/ and UnrealTournament/ mounted by sub-path); MAPPORT_UE is a
# stub with the files host-side scripts read.  Every dir the editor writes is a local dir under ue59-scratch/.
export MAPPORT_UE=$RL_BASE/ue-stub
export MAPPORT_CONTENT=$C
export MAPPORT_UEHOME=$RL_BASE/uehome
export MAPPORT_DATA=$RL_BASE
export MAPPORT_EDITOR_IMAGE=$RL_IMAGE
# memory caps: FINISH_STEP_MEM (the lane's cap for every step) and FINISH_BAKE_MEM (the light bake only) win when the job sets them
export MAPPORT_MEM=\${FINISH_STEP_MEM:-${RL_MEM:-12g}} MAPPORT_CPUS=${RL_CPUS:-8} MAPPORT_MIN_AVAIL_MB=${RL_MIN_AVAIL_MB:-5000}
[ -z "\${FINISH_BAKE_MEM:-}" ] || export MAPPORT_BAKE_MEM=\$FINISH_BAKE_MEM
[ -z "${RL_DDC_LOCAL:-}" ] || { export MAPPORT_DDC_LOCAL=$RL_DDC_LOCAL; export MAPPORT_DOCKER_EXTRA="\${MAPPORT_DOCKER_EXTRA:-} -v $RL_DDC_LOCAL:$RL_DDC_LOCAL"; }    # writable cache layer behind the read-only shared cache (one folder for all workers)
[ -z "${RL_BAKE_CPUS:-}" ] || export MAPPORT_BAKE_CPUS=$RL_BAKE_CPUS    # the bake container alone may use more CPUs than the other steps
[ -z "${RL_START_GAP_S:-}" ] || export MAPPORT_START_GAP_S=$RL_START_GAP_S MAPPORT_START_LOCK=$RL_START_LOCK    # no two container starts of the host within this many seconds
[ -z "\${RL_BAKE_MIN_AVAIL_MB:-}" ] || export MAPPORT_BAKE_MIN_AVAIL_MB=\$RL_BAKE_MIN_AVAIL_MB
export MAPPORT_WORKER_ID=$RL_WORKER_ID
export MAPPORT_REBAKE_GPU=${RL_REBAKE_GPU:-none} MAPPORT_COOK_GPU=none   # render node: bake container only
${RL_REBAKE_NODE:+export MAPPORT_REBAKE_NODE=$RL_REBAKE_NODE   # exactly this one render node (rebake.sh), never all of /dev/dri}
export PATH=$RL_BASE/bin:\$PATH
export ZLIBNG_PATH=$RL_BASE/work-mapport/libz-ng.so
export MAPPORT_DOCKER_EXTRA="--cpu-shares ${RL_CPU_SHARES:-256} --mount type=volume,src=$RL_VOL_UE,dst=/ue/Engine,volume-subpath=Engine,readonly --mount type=volume,src=$RL_VOL_UE,dst=/ue/UnrealTournament,volume-subpath=UnrealTournament,readonly -v $S/ProjSaved:/ue/UnrealTournament/Saved -v $S/EngSaved:/ue/Engine/Saved -v $S/Int:/ue/UnrealTournament/Intermediate -v $S/Bin:/ue/Engine/Binaries/Linux -v $S/Prog:/ue/Engine/Programs -v $S/Ddc:/ue/UnrealTournament/DerivedDataCache -v $S/Udp:/ue/Engine/Plugins/Messaging/UdpMessaging$content_mounts$ddc_mounts"
export MAPPORT_EDITOR_ARGS="-EnablePlugins=PythonScriptPlugin,EditorScriptingUtilities,GPULightmass"
export MAPPORT_DDC=$RL_BASE/ddc-local
$shader_line
$knob_line
export MAPPORT_BASEPAK_LIST=$RL_BASE/work-mapport/basepak-linux.txt
export MAPPORT_BASEPAK_FLOOR=$RL_BASE/work-mapport/basepak-floor-linux.list
ENV
mv "$RL_BASE/$RL_HOSTENV.new" "$RL_BASE/$RL_HOSTENV"
# batch59_worker_remote.sh runs $MAPPORT_DATA/mapport_mounts.sh at start and before every claim
if [ "$RL_HOSTENV" = mapport_host.env ]; then
  printf '#!/usr/bin/env bash\n# mount preflight of this rootless worker (see tools/batch59/rootless/README.md); non-zero = claim nothing\nRL_REQUIRE_GUARD=1 exec bash %q %q "$@"\n' "$HERE/rootless_preflight.sh" "$RL_BASE" > "$RL_BASE/mapport_mounts.sh.new"
  chmod +x "$RL_BASE/mapport_mounts.sh.new"; mv "$RL_BASE/mapport_mounts.sh.new" "$RL_BASE/mapport_mounts.sh"
fi
say "set-up done; preflight:"
"$HERE/rootless_preflight.sh" "$RL_BASE" && say "PREFLIGHT OK"
