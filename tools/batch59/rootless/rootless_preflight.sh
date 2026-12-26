#!/usr/bin/env bash
# rootless_preflight.sh <base dir> [--check]
# Mount preflight of a rootless worker (the counterpart of check_host_mapport_mounts.sh; nothing here needs host root).
# Exit 0 = a map may be built.  It only LOOKS, except that a missing NFS docker volume is re-created without
# --check (volumes are definitions: the daemon mounts them when a container starts, so they survive a reboot).
# Checks: volumes defined with the read-only options, the engine tree readable through them (a 60 s probe
# container under the worker's limits, network none), the Lightmass files, the local dirs, the image, free disk.
set -u
RL_BASE="${1:?base dir}"; CHECK=0; [ "${2:-}" = "--check" ] && CHECK=1
. "$(dirname "$(readlink -f "$0")")/rootless_lib.sh"
bad=0; SAYLOG="$RL_STATE/.preflight.say"; : > "$SAYLOG"; say() { echo "rootless_preflight: $*" >&2; echo "$*" >> "$SAYLOG"; }
exec 8>"$RL_BASE/.preflight.lock"; flock 8
vol() {   # vol <name> <export path>
  local n="$1" p="$2" o
  if ! docker volume inspect "$n" >/dev/null 2>&1; then
    if [ $CHECK = 1 ]; then say "MISSING volume $n"; bad=1; return; fi
    docker volume create --driver local --opt type=nfs --opt "o=addr=$RL_NFS_ADDR,$RL_NFS_OPTS" --opt "device=:$p" \
      --label "ut4.rootless=$RL_PREFIX" "$n" >/dev/null && { say "created volume $n"; echo "$n" >> "$RL_STATE/created.volumes"; } || { say "FAIL volume create $n"; bad=1; return; }
  fi
  o=$(docker volume inspect -f '{{index .Options "o"}}' "$n" 2>/dev/null)
  case ",$o," in *,ro,*) ;; *) say "FAIL volume $n is NOT read-only (o=$o)"; bad=1;; esac
}
vol "$RL_VOL_UE" "$RL_NFS_UE"
[ "$RL_CONTENT_MODE" != nfs ] || vol "$RL_VOL_CONTENT" "$RL_NFS_CONTENT"
[ -z "${RL_NFS_DDC:-}" ] || vol "$RL_VOL_DDC" "$RL_NFS_DDC"
docker image inspect "$RL_IMAGE" >/dev/null 2>&1 || { say "FAIL image $RL_IMAGE is not loaded"; bad=1; }
for f in "$RL_BASE/ue-stub/Engine/Build/Build.version" "$RL_BASE/ue-stub/Default.uprojectdirs" "$RL_CONTENT_DIR/.rootless-content-complete" \
         "$RL_S/Bin/UnrealLightmass" "$RL_S/Bin/libembree4.so.4" "$RL_S/Bin/libtbb.so.12" "$RL_S/Bin/AgentInterface.dll" \
         "$RL_S/Udp/UdpMessaging.uplugin" "$RL_S/Udp/Binaries/Linux/libUnrealLightmass-UdpMessaging.so" "$RL_S/Int/.rootless-copied" \
         "$RL_BASE/work-mapport/run_editor.sh" "$RL_BASE/ut4-map-converter/build_from_mapsrc.sh" "$RL_BASE/$RL_HOSTENV" "$RL_BASE/ddc-local/.ut4-ddc"; do
  [ -e "$f" ] || { say "FAIL $f is not there"; bad=1; }
done
for d in ProjSaved EngSaved Int Bin Prog Ddc Udp; do [ -d "$RL_S/$d" ] && [ -w "$RL_S/$d" ] || { say "FAIL $RL_S/$d missing or not writable"; bad=1; }; done
# the tree through the volume, as the editor container sees it (also proves the NFS source answers and is read-only)
if [ $bad = 0 ]; then
  docker rm -f "$RL_PREFIX-preflight-w$RL_WORKER_ID" >/dev/null 2>&1 || true      # exactly this worker's check container of a dead run, never another lane's
  out=$(timeout 90 docker run --rm --name "$RL_PREFIX-preflight-w$RL_WORKER_ID" --network none $(rl_limits) -u "$(id -u):$(id -g)" \
        --mount "type=volume,src=$RL_VOL_UE,dst=/ue/Engine,volume-subpath=Engine,readonly" \
        --mount "type=volume,src=$RL_VOL_UE,dst=/ue/UnrealTournament,volume-subpath=UnrealTournament,readonly" \
        $([ "$RL_CONTENT_MODE" = nfs ] && echo "-v $RL_VOL_CONTENT:/c:ro") ${RL_NFS_DDC:+-v "$RL_VOL_DDC:/d:ro"} \
        --entrypoint sh "$RL_IMAGE" -c 'test -f /ue/Engine/Build/Build.version && test -x /ue/UnrealTournament/Binaries/Linux/UnrealTournamentEditor-Cmd && echo TREE-OK; touch /ue/Engine/.rootless-wtest 2>/dev/null && echo WRITABLE; [ ! -d /c ] || { ls /c/RestrictedAssets >/dev/null 2>&1 && echo CONTENT-OK; touch /c/.rootless-wtest 2>/dev/null && echo WRITABLE; }; [ ! -d /d ] || { test -d /d/Buckets && echo DDC-OK; touch /d/Buckets/.rootless-wtest 2>/dev/null && echo WRITABLE; }' 2>&1)
  case "$out" in *TREE-OK*) ;; *) say "FAIL engine tree not readable through $RL_VOL_UE: $(echo "$out" | grep -iE 'error|denied|mount|no such' | head -1 | cut -c1-300)"; bad=1
      # docker names one volume only; say which exports the NFS source refuses, and what to do there
      case "$out" in *[Pp]ermission\ denied*|*[Nn]o\ such\ file*|*access\ denied*|*not\ permitted*) say "MISSING EXPORT on $RL_NFS_ADDR: $RL_NFS_UE and/or ${RL_NFS_CONTENT:-?} is not exported to this host (check there: sudo exportfs -v; restore: sudo exportfs -ra, persistent in /etc/exports.d/ut4-host-d.exports)";; esac;; esac
  [ "$RL_CONTENT_MODE" != nfs ] || case "$out" in *CONTENT-OK*) ;; *) say "FAIL content tree not readable through $RL_VOL_CONTENT"; bad=1;; esac
  [ -z "${RL_NFS_DDC:-}" ] || case "$out" in *DDC-OK*) ;; *) say "FAIL shared DDC not readable through $RL_VOL_DDC"; bad=1;; esac
  case "$out" in *WRITABLE*) say "FAIL a read-only NFS volume is WRITABLE"; bad=1;; esac
fi
free_g=$(df -BG --output=avail "$RL_BASE" | tail -1 | tr -dc 0-9)
[ "${free_g:-0}" -ge "${RL_MIN_FREE_G:-15}" ] || { say "FAIL only ${free_g}G free under $RL_BASE (need ${RL_MIN_FREE_G:-15}G)"; bad=1; }
if [ "${RL_REQUIRE_GUARD:-0}" = 1 ]; then gp=$(cat "$RL_STATE/guard.pid" 2>/dev/null || true); [ -n "$gp" ] && kill -0 "$gp" 2>/dev/null || { say "FAIL the health guard is not running (rootless_guard.sh)"; bad=1; }; fi
[ ! -f "$RL_BASE/GUARD_TRIPPED" ] || { say "FAIL $RL_BASE/GUARD_TRIPPED exists (the health guard stopped a build: read it, then remove it)"; bad=1; }
# one line per failure streak into the hub's host_alerts.tsv (RL_ALERT_HOST, RL_ALERT_FILE), so that an idle worker is
# seen at once and not hours later (3 h lost on 2026-12-25); never changes the verdict
if [ $CHECK = 0 ] && [ -n "${RL_ALERT_HOST:-}" ]; then
  am="$RL_STATE/preflight.alerted"
  if [ $bad = 1 ] && [ ! -f "$am" ]; then
    ssh -o BatchMode=yes -o ConnectTimeout=10 "$RL_ALERT_HOST" "cat >> '$RL_ALERT_FILE'" <<< "$(rl_now)	$RL_PREFIX	PREFLIGHT FAILED	$(tr '\n' ' ' < "$SAYLOG" | cut -c1-500)" 2>/dev/null && touch "$am"
  elif [ $bad = 0 ] && [ -f "$am" ]; then
    ssh -o BatchMode=yes -o ConnectTimeout=10 "$RL_ALERT_HOST" "cat >> '$RL_ALERT_FILE'" <<< "$(rl_now)	$RL_PREFIX	PREFLIGHT OK again" 2>/dev/null && rm -f "$am"
  fi
fi
rm -f "$SAYLOG"; exit $bad
