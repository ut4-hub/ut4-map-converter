# reconvert_map.sh <Map>: FULL re-convert of one batch map by hand (a convert-leg change needs it), the way
# batch59_worker.sh builds it, then the worker's post-build steps (results line, pending record, hand-off re-stage,
# buildwarn, check queue).  node3 only, through a rerun slot; one line, e.g.
#   FINISH_ID=4 bash ut4-map-converter/tools/batch59/reconvert_map.sh FR-Coastal
# Env: FINISH_ID (worker id, default 4; never an id another running job uses), FINISH_NOQ=1 (no check queue),
# FINISH_KEEP_VIEWPOINTS=1 (default: put the map's previous viewpoints.json back after the build, so the client
# check takes the same shots; 0 = keep the regenerated one).  Any MAPPORT_* variable set by the caller reaches the legs.
# Log: $MAPPORT_WORK/batch59/logs/<Map>.log (the build), <Map>.reconvert.log (this script).
cd /mnt/nvme/ut4/mapport && . ./mapport_host.env && . ut4-map-converter/mapport_env.sh
M=${1:?map}; ROOT=${FINISH_ROOT:-$PWD/mapsrc-out}; B=$MAPPORT_WORK/batch59; L=$B/logs/$M.reconvert.log
export MAPPORT_WORKER_ID=${FINISH_ID:-4}
export MAPPORT_BAKE_LOCK=$B/bake.lock MAPPORT_NAV_SOFT=1 MAPPORT_COLLISION_SOFT=1 MAPPORT_AUDIT_SOFT=1 MAPPORT_VISMESH_SOFT=1
say() { echo "$(date -u +%FT%TZ) $*" >> $L; }
[ -d "$ROOT/$M/mapsrc" ] || { say "FAILED $M: no mapsrc under $ROOT"; exit 2; }
VP=$MAPPORT_RECOVERED/$M/viewpoints.json; VPB=$B/logs/$M.viewpoints.before-reconvert.json
[ -s $VP ] && cp -p $VP $VPB
say "START $M id=$MAPPORT_WORKER_ID $(env | grep '^MAPPORT_FCOLL' | tr '\n' ' ')"
t0=$(date +%s); ST=$MAPPORT_WORK/${M}_rebake.status
rm -f $ST          # a convert that fails must not be judged by the previous build's status (rebake.sh only truncates it when it starts)
bash ut4-map-converter/build_from_mapsrc.sh "$ROOT/$M" --engine "$MAPPORT_UE" --platform Linux > $B/logs/$M.log 2>&1; rc=$?
g() { grep -aoE "$1" "$ST" 2>/dev/null | tail -1 | awk '{print $NF}'; }
lit=$(g 'LIGHTING (OK|FAILED)'); cook=$(g 'COOK Linux (OK|FAILED)'); pak=$(g 'PAK Linux (OK|FAILED)')
P=$MAPPORT_RECOVERED/$M/paks/$M-Recovered-LinuxNoEditor.pak; mb=""; [ -s $P ] && mb=$(( $(stat -c %s $P) / 1048576 ))
printf '%s\tr%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\n' "$M" "$MAPPORT_WORKER_ID" "$rc" "${lit:--}" "${cook:--}" "${pak:--}" "$mb" "$(( $(date +%s)-t0 ))" "$(date -u +%FT%TZ)" >> $B/results.tsv
if [ "$lit" = OK ] && [ "$cook" = OK ] && [ "$pak" = OK ] && [ -s $P ] && [ -s $VP ]; then
  if [ "${FINISH_KEEP_VIEWPOINTS:-1}" = 1 ] && [ -s $VPB ] && ! cmp -s $VP $VPB; then
    cp -p $VP $B/logs/$M.viewpoints.regenerated.json; cp -p $VPB $VP.tmp && mv $VP.tmp $VP; say "viewpoints.json differed from the previous build's: previous one put back"
  fi
  python3 ut4-map-converter/ready_record.py $M --mapsrc $ROOT/$M --host pick@192.168.69.3 --hold "built; awaiting the client check" >/dev/null
  bash ut4-map-converter/stage_handoff.sh $M /mnt/ut4-ddc/handoff > $B/logs/$M.handoff.log 2>&1 || true
  mkdir -p $B/claims/$M; { bash $MAPPORT_WORK/buildwarn_lines.sh $ST || echo "BUILDWARN-CHECK FAIL buildwarn_lines.sh did not run"; } > $B/claims/$M/buildwarn
  [ "${FINISH_NOQ:-0}" = 1 ] || : > $B/checkq/$M
  say "RECONVERT OK $M rc=$rc secs=$(( $(date +%s)-t0 ))"
else
  say "RECONVERT FAILED $M convert_rc=$rc lighting=${lit:--} cook=${cook:--} pak=${pak:--} (record NOT rewritten; previous pak may be gone: restore from the backup)"; exit 1
fi
