#!/usr/bin/env bash
# relay_worker.sh   (run on a machine that can ssh to BOTH hosts, or ON the worker with WORKER=local)
# Second extraction/export worker on a host that cannot reach the pak store and
# has little disk: pulls a small batch of paks of ITS shard from the store host,
# extracts + exports + verifies there, pushes extract/ and mapsrc-out/ back to
# the store host, then deletes everything local.  Resumable: a crash leaves the
# batch unprocessed (nothing is marked done on the store host until pushed back).
#   STORE=user@host-c  STORE_DATA=/mnt/nvme/ut4/mapport  STORE_PAKS=/mnt/nvme/ut4/utcc/paks
#   WORKER=user@host-d  WORKER_DATA=/path/to/data/utcc-relay  WORKER_REPO=/path/to/data/ut4-map-converter   (defaults: SSH_TEST, SSH_ROOTLESS_LAN, DATA_ROOT_DEFAULT of hosts.local.env)
#   SHARD_MOD=3 SHARD=0  BATCH=12   stop: touch \$STOPFILE (default /tmp/relay_worker.stop)
set -uo pipefail
_HD="$(cd "$(dirname "${BASH_SOURCE[0]:-$0}")" && pwd)"; for _p in "$_HD" "$_HD/.." "$_HD/../.." "$_HD/../../.."; do [ -f "$_p/hostenv.sh" ] && { . "$_p/hostenv.sh"; break; }; done; type hostenv_need >/dev/null 2>&1 || { echo "$0: hostenv.sh not found next to the scripts" >&2; exit 78; }
hostenv_need SSH_TEST SSH_ROOTLESS_LAN DATA_ROOT_DEFAULT
: "${STORE:=$SSH_TEST}" "${STORE_DATA:=/mnt/nvme/ut4/mapport}" "${STORE_PAKS:=/mnt/nvme/ut4/utcc/paks}"
: "${WORKER:=$SSH_ROOTLESS_LAN}" "${WORKER_DATA:=$DATA_ROOT_DEFAULT/utcc-relay}" "${WORKER_REPO:=$DATA_ROOT_DEFAULT/ut4-map-converter}"
: "${SHARD_MOD:=3}" "${SHARD:=0}" "${BATCH:=12}" "${WORKER_LIBZ:=$DATA_ROOT_DEFAULT/work-mapport/libz-ng.so}"
: "${WORKER_DLL:=$DATA_ROOT_DEFAULT/work-mapport/dumper/publish/umapdump.dll}" "${STORE_MANIFEST:=/mnt/nvme/ut4/utcc/manifest.tsv}"
S="ssh -o ConnectTimeout=20 -o ServerAliveInterval=30"
log() { echo "$(date +%FT%T) $*"; }
# WORKER=local: this script runs ON the worker host itself (it can reach the store)
if [ "$WORKER" = local ]; then W=(bash -c); WS=(bash -s); else W=($S "$WORKER"); WS=($S "$WORKER" bash -s); fi
: "${STOPFILE:=/tmp/relay_worker.stop}"
while [ ! -f "$STOPFILE" ]; do
  "${W[@]}" true 2>/dev/null || { log "worker host unreachable - retry in 5 min"; sleep 300; continue; }
  # paks of this shard that the store host has not extracted yet (and are settled + status ok)
  LIST=$($S "$STORE" "cd $STORE_PAKS && find . -maxdepth 3 -name '*.pak' -mmin +2 | sort | while read -r p; do
      id=\$(basename \"\$(dirname \"\$p\")\"); case \"\$id\" in ''|*[!0-9]*) continue;; esac
      [ \$((id % $SHARD_MOD)) -eq $SHARD ] || continue
      m=\$(basename \"\$p\"); m=\${m%-WindowsNoEditor.pak}; m=\${m%.pak}
      [ -f $STORE_DATA/extract/\$m/DONE ] || [ -f $STORE_DATA/extract/\$m/RELAY_FAILED ] || echo \"\$p\"; done | head -$BATCH") || { sleep 120; continue; }
  [ -z "$LIST" ] && { log "nothing to do for shard $SHARD/$SHARD_MOD"; sleep 300; continue; }
  N=$(echo "$LIST" | wc -l | tr -d ' ')
  log "batch of $N paks -> worker"
  "${W[@]}" "rm -rf $WORKER_DATA && mkdir -p $WORKER_DATA/paks" || continue
  echo "$LIST" | $S "$STORE" "cd $STORE_PAKS && tar cf - -T - $STORE_MANIFEST 2>/dev/null" | "${W[@]}" "tar xf - -C $WORKER_DATA/paks" || { log "pull failed"; sleep 60; continue; }
  # worker side runs under bash explicitly (the login shell there may be zsh)
  "${WS[@]}" <<WEOF 2>&1 | sed 's/^/   /'
cd $WORKER_DATA && mkdir -p work
export MAPPORT_DATA=$WORKER_DATA MAPPORT_WORK=$WORKER_DATA/work MAPPORT_PAKS=$WORKER_DATA/paks
export MAPPORT_UE=/nonexistent MAPPORT_CONTENT=/nonexistent MAPPORT_UEHOME=/nonexistent
export MAPPORT_DUMPER_DLL=$WORKER_DLL ZLIBNG_PATH=$WORKER_LIBZ MAPPORT_DUMPER_MEM=${DUMPER_MEM:-5g} MAPPORT_DUMPER_CPUS=${DUMPER_CPUS:-3} MAPPORT_EXTRACT=$WORKER_DATA/extract
MAN=\$(find paks -name manifest.tsv | head -1)
mapfile -t PAKS < <(find paks -name '*.pak' | sort)
mapfile -t OKP < <(python3 $WORKER_REPO/manifest_tsv.py filter "\$MAN" "\${PAKS[@]}")
if [ \${#OKP[@]} -gt 0 ]; then
  nice -n 15 bash $WORKER_REPO/extract_batch.sh -j ${DUMPER_JOBS:-2} "\${OKP[@]}" | grep -E '^(OK|FAIL)'
  nice -n 15 python3 $WORKER_REPO/mapsrc_batch.py extract mapsrc-out --manifest "\$MAN" --commit \$(git -C $WORKER_REPO rev-parse --short HEAD) | tail -2
fi
# a pak that produced no DONE is marked so the store does not hand it out forever
for p in "\${PAKS[@]}"; do m=\$(basename "\$p"); m=\${m%-WindowsNoEditor.pak}; m=\${m%.pak}; mkdir -p extract/\$m; [ -f extract/\$m/DONE ] || touch extract/\$m/RELAY_FAILED; done
mkdir -p mapsrc-out
WEOF
  "${W[@]}" "cd $WORKER_DATA && tar cf - extract mapsrc-out" | $S "$STORE" "tar xf - -C $STORE_DATA" \
    && log "pushed back: $("${W[@]}" "ls $WORKER_DATA/extract | wc -l") maps ($("${W[@]}" "ls $WORKER_DATA/extract/*/DONE 2>/dev/null | wc -l") ok)" || { log "push-back failed - batch will be redone"; sleep 60; }
  "${W[@]}" "rm -rf $WORKER_DATA"
done
log "stop file seen - exiting"
