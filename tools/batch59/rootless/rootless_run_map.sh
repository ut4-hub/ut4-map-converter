#!/usr/bin/env bash
# rootless_run_map.sh <base dir> <Map>      build ONE map on a rootless worker (convert -> bake -> cook -> pak).
# Needs <base>/mapsrc-out/<Map>/ (mapsrc + bundle) and a running rootless_guard.sh (RL_NO_GUARD=1 skips that check).
# It writes ONLY under <base>: no claim, no record, no results line, no hand-off and no check queue on any batch host.
# The build itself is the batch's own scripts (ut4-map-converter/build_from_mapsrc.sh, work-mapport/rebake.sh) with the
# wrappers' limits from mapport_host.env; RL_ONLY=rebake re-runs only bake, nav, closure, cook, pak of a converted map; this script adds preflight, the guard's process-group file, timing, a local results line,
#   <base>/results.tsv            map, label, convert rc, lighting, cook, pak, MB, secs, utc (the batch's columns)
#   <base>/state/<Map>.legs.tsv   per-leg seconds (rootless_leg_times.sh)
# and, when RL_SHIP_TO=user@host:/dir is set, rsyncs recovered/<Map>/, the build log and the leg logs/statuses to
# <dir>/<Map>/ (a staging dir of yours; integrating with a batch host's claims/records is batch59_worker_remote.sh's job).
# KEEP_LOCAL=0: after a successful ship (or with no RL_SHIP_TO: after the build) the map's local scratch is deleted:
# its mapsrc, work-dir files, cooked tree, recovered/<Map>, its assets in Content/RecoveredMaps, both Saved dirs.
# The derived-data store (ddc-local/, uehome/) stays: it is what keeps later maps fast.
set -uo pipefail
RL_BASE="${1:?base dir}"; M="${2:?map}"; HERE="$(cd "$(dirname "$(readlink -f "$0")")" && pwd)"
. "$HERE/rootless_lib.sh"
"$HERE/rootless_preflight.sh" "$RL_BASE" || { echo "PREFLIGHT FAILED $(rl_now): not building $M"; exit 1; }
if [ "${RL_NO_GUARD:-0}" != 1 ]; then
  g=$(cat "$RL_STATE/guard.pid" 2>/dev/null || true); [ -n "$g" ] && kill -0 "$g" 2>/dev/null || { echo "FATAL: the health guard is not running (rootless_guard.sh)"; exit 1; }
fi
[ -d "$RL_BASE/mapsrc-out/$M/mapsrc" ] || { echo "FATAL: no $RL_BASE/mapsrc-out/$M/mapsrc"; exit 2; }
cd "$RL_BASE" && . "./$RL_HOSTENV" && . ut4-map-converter/mapport_env.sh
if type ddc_private_begin >/dev/null 2>&1; then ddc_private_begin "rl"; trap ddc_private_end EXIT; fi      # private collision folders of this job
W=$MAPPORT_WORK; B=$W/batch59; mkdir -p "$B/logs"
export MAPPORT_BAKE_LOCK="${MAPPORT_BAKE_LOCK:-$B/bake.lock}" MAPPORT_NAV_SOFT=1 MAPPORT_COLLISION_SOFT=1 MAPPORT_AUDIT_SOFT=1 MAPPORT_VISMESH_SOFT=1   # as batch59_worker_remote.sh
t0=$(date +%s)
echo "BUILD START $M $(rl_now) worker id $RL_WORKER_ID mem $MAPPORT_MEM cpus $MAPPORT_CPUS only=${RL_ONLY:-all} bake gpu=${RL_REBAKE_GPU:-none}"
# The driver, in its own session (= own process group, so the guard can end exactly this build):
#   convert   build_from_mapsrc.sh --steps restore,import            (skipped with RL_ONLY=rebake)
#   bake      rebake.sh, steps lights,prep,bake (RL_ONLY=rebake: bake) with MAPPORT_REBAKE_GPU=$RL_REBAKE_GPU: the ONLY
#             leg whose container may get the host render node; state/watch.log points the guard at its log
#   rest      rebake.sh, steps nav,closure,cook,pak with MAPPORT_REBAKE_GPU=none (skipped when the bake failed)
#   finish    build_from_mapsrc.sh --steps none: only its viewpoints step
#   RL_ONLY=repair: none of these; reconvert_map.sh in repair mode (RECONVERT_LENT=1) on the level the push job staged from the hand-off.  Never a bake.
# rebake.sh truncates its status file per call: the bake phase's copy is <Map>_rebake.status.bake.
cat > "$RL_STATE/driver.sh" <<'DRV'
set -uo pipefail
echo $$ > "$RL_STATE/build.pgid"; BF="${MAPPORT_CLONE_RUN:-$RL_BASE/ut4-map-converter}/build_from_mapsrc.sh"; SRC="$RL_BASE/mapsrc-out/$M"; rc=0
if [ "${RL_ONLY:-all}" = repair ]; then      # a repair of a lent host (NO bake, never): the batch's own reconvert_map.sh in repair mode; the push job staged the level and delivers the results
  RECONVERT_MODE=repair RECONVERT_LENT=1 MAPPORT_DATA="$RL_BASE" MAPPORT_REBAKE_NAV=1 nice -n "${RL_NICE:-10}" bash "${MAPPORT_SCRIPTS:-$W}/reconvert_map.sh" "$M" || rc=$?
  exit $rc
fi
if [ "${RL_ONLY:-all}" != rebake ]; then
  rm -f "$W/${M}_rebake.status" "$W/${M}_rebake.status.bake"
  nice -n "${RL_NICE:-10}" bash "$BF" "$SRC" --engine "$MAPPORT_UE" --platform Linux --steps restore,import || rc=$?
  # exit 29 = WRONG-HOST (read-only content here, convert_map.sh step 3.01): the level was saved by the import before that step, so the umap check below would pass; end now, no bake
  [ "$rc" = 29 ] && { echo "WRONG-HOST: the convert ended with 29, no bake on this host"; exit 29; }
  [ -f "$MAPPORT_CONTENT/RecoveredMaps/$M.umap" ] || { echo "CONVERT produced no umap (rc=$rc)"; exit ${rc:-1}; }
  BSTEPS=lights,prep,bake
else BSTEPS="${RL_BAKE_STEPS:-bake}"; fi
echo "$W/${M}_lightmass.log" > "$RL_STATE/watch.log"
MAPPORT_REBAKE_STEPS=$BSTEPS MAPPORT_REBAKE_GPU="${RL_REBAKE_GPU:-none}" nice -n "${RL_NICE:-10}" bash "$W/rebake.sh" "$M" Linux || rc=$?
rm -f "$RL_STATE/watch.log"; cp "$W/${M}_rebake.status" "$W/${M}_rebake.status.bake"
if grep -aq 'LIGHTING OK' "$W/${M}_rebake.status.bake"; then
  MAPPORT_REBAKE_STEPS=nav,closure,cook,pak MAPPORT_REBAKE_GPU=none nice -n "${RL_NICE:-10}" bash "$W/rebake.sh" "$M" Linux || rc=$?
  cat "$W/${M}_rebake.status" >> "$W/${M}_rebake.status.bake"; cp "$W/${M}_rebake.status.bake" "$W/${M}_rebake.status"
  bash "$BF" "$SRC" --engine "$MAPPORT_UE" --platform Linux --steps none || true
else echo "BAKE FAILED: cook and pak skipped"; rc=20; fi
exit $rc
DRV
export RL_BASE RL_STATE M W RL_ONLY RL_BAKE_STEPS RL_REBAKE_GPU RL_NICE
setsid bash "$RL_STATE/driver.sh" >> "$B/logs/$M.log" 2>&1 &
wait $!; rc=$?; rm -f "$RL_STATE/build.pgid" "$RL_STATE/watch.log"
ST="$W/${M}_rebake.status"; g() { grep -aoE "$1" "$ST" 2>/dev/null | tail -1 | awk '{print $NF}'; }
lit=$(g 'LIGHTING (KEPT )?(OK|FAILED)'); cook=$(g 'COOK Linux (OK|FAILED)'); pak=$(g 'PAK Linux (OK|FAILED)')
P="$MAPPORT_RECOVERED/$M/paks/$M-Recovered-LinuxNoEditor.pak"; mb=""; [ -s "$P" ] && mb=$(( $(stat -c %s "$P") / 1048576 ))
printf '%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\n' "$M" "rl$RL_WORKER_ID" "$rc" "${lit:--}" "${cook:--}" "${pak:--}" "$mb" "$(( $(date +%s)-t0 ))" "$(rl_now)" | tee -a "$RL_BASE/results.tsv"
bash "$HERE/rootless_leg_times.sh" "$W" "$M" "$t0" > "$RL_STATE/$M.legs.tsv" 2>/dev/null || true
ok=0; [ "$lit" = OK ] && [ "$cook" = OK ] && [ "$pak" = OK ] && [ -s "$P" ] && ok=1
[ -f "$RL_BASE/GUARD_TRIPPED" ] && { echo "BUILD ABORTED by the health guard: $(head -1 "$RL_BASE/GUARD_TRIPPED")"; exit 3; }
shipped=1
if [ -n "${RL_SHIP_TO:-}" ]; then
  shipped=0
  rsync -a -e 'ssh -o BatchMode=yes -o ConnectTimeout=20' "$MAPPORT_RECOVERED/$M" "$B/logs/$M.log" "$RL_STATE/$M.legs.tsv" "$RL_SHIP_TO/$M/" \
   && rsync -rt -e 'ssh -o BatchMode=yes -o ConnectTimeout=20' --include="${M}_*.txt" --include="${M}_*.log" --include="${M}_*.tsv" --include="${M}_rebake.status" --include="${M}-selfaudit.txt" --include="${M}-closure.txt" --exclude='*' "$W/" "$RL_SHIP_TO/$M/legs/" \
   && shipped=1 || echo "SHIP FAILED: $M stays local"
fi
if [ "${KEEP_LOCAL:-1}" = 0 ] && [ $shipped = 1 ]; then
  rm -rf "$RL_BASE/mapsrc-out/$M" "$W/cooked-rebake/$M" "$MAPPORT_RECOVERED/$M" "$W/recovered-assets/$M" "$W/truth415/$M" "$W/$M-bpdump"
  find "$W" -maxdepth 1 \( -name "${M}_*" -o -name "${M}-*" \) -exec rm -rf {} +
  if [ "$RL_CONTENT_MODE" = nfs ]; then find "$MAPPORT_CONTENT/RecoveredMaps" -mindepth 1 -maxdepth 1 -exec rm -rf {} +; fi   # the whole per-map layer
  find "$MAPPORT_CONTENT/RecoveredMaps" -maxdepth 1 \( -name "$M.umap" -o -name "${M}_BuiltData.uasset" -o -name "SM_$(echo "$M" | tr '-' '_')_*" \) -delete 2>/dev/null
  find "$RL_S/ProjSaved" "$RL_S/EngSaved" -mindepth 1 -maxdepth 1 -exec rm -rf {} + 2>/dev/null
  echo "local scratch of $M deleted (KEEP_LOCAL=0)"
fi
echo "BUILD END $M $(rl_now) ok=$ok rc=$rc"
[ $ok = 1 ]
