# rootless_lib.sh: source it.  Common names of the rootless worker set-up (tools/batch59/rootless/README.md).
# Expects RL_BASE (the ONE base dir) set by the caller.
[ -n "${RL_BASE:-}" ] && [ -d "$RL_BASE" ] || { echo "rootless: RL_BASE is not a directory" >&2; exit 2; }
RL_BASE="$(cd "$RL_BASE" && pwd)"
[ -f "$RL_BASE/rootless_host.env" ] || { echo "rootless: $RL_BASE/rootless_host.env missing (see rootless_host.env.example)" >&2; exit 2; }
# values already in the environment win over the file (one-off overrides: KEEP_LOCAL=0, guard thresholds for a dry trigger)
_pre="$(export -p | grep -E '^declare -x (RL_[A-Z_]+|KEEP_LOCAL)=' | grep -v 'RL_BASE=' || true)"
set -a; . "$RL_BASE/rootless_host.env"; set +a
eval "$_pre"; unset _pre
: "${RL_PREFIX:?}" "${RL_WORKER_ID:?}" "${RL_IMAGE:?}"
RL_S="$RL_BASE/ue59-scratch"          # local copies of the engine dirs the editor writes
RL_CONTENT_MODE="${RL_CONTENT_MODE:-copy}"   # copy = local copy of the content tree; nfs = content read-only over NFS, only RecoveredMaps/ local
RL_CONTENT_DIR="${RL_CONTENT_DIR:-$RL_BASE/Content}"; RL_HOSTENV="${RL_HOSTENV:-mapport_host.env}"
RL_STATE="$RL_BASE/state"             # before/after lists, created-object lists, pids
RL_VOL_UE="$RL_PREFIX-ue59"; RL_VOL_CONTENT="$RL_PREFIX-content"; RL_VOL_DDC="$RL_PREFIX-ddc"
# rl_limits: the docker limits every helper container of ours runs under
rl_limits() { echo "--memory ${RL_MEM:-12g} --memory-swap ${RL_MEM:-12g} --cpus ${RL_CPUS:-8} --cpu-shares ${RL_CPU_SHARES:-256} --oom-score-adj 1000"; }
# rl_containers: names of this worker's running containers (exact names; suffix -w<id> or prefix <prefix>-)
rl_containers() { docker ps --format '{{.Names}}' | grep -E -- "(-w${RL_WORKER_ID}\$|^${RL_PREFIX}-)" || true; }
# rl_pausable: every build container of ours on this host, all lanes (RL_PAUSE_IDS="77 78"; default: only this worker).  Heat pauses all of them; a hard stop still
# takes only rl_containers (the second builder goes first)
rl_ids_rx() { echo "(-w($(echo "${RL_PAUSE_IDS:-$RL_WORKER_ID}" | tr -s ' ,' '||'))\$|^${RL_PREFIX}-)"; }
rl_pausable() { docker ps --format '{{.Names}}' | grep -E -- "$(rl_ids_rx)" || true; }
rl_now() { date -u +%FT%TZ; }
