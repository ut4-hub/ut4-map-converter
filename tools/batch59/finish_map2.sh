# finish_map.sh <Map> <steps>: rerun rebake steps for a batch map by hand, then do what the worker does after a build
_HD="$(cd "$(dirname "${BASH_SOURCE[0]:-$0}")" && pwd)"; for _p in "$_HD" "$_HD/.." "$_HD/../.." "$_HD/../../.."; do [ -f "$_p/hostenv.sh" ] && { . "$_p/hostenv.sh"; break; }; done; type hostenv_need >/dev/null 2>&1 || { echo "$0: hostenv.sh not found next to the scripts" >&2; exit 78; }
hostenv_need SSH_BATCH
cd /mnt/nvme/ut4/mapport && . ./mapport_host.env && . ut4-map-converter/mapport_env.sh
export MAPPORT_WORKER_ID=${FINISH_ID:-7} MAPPORT_BAKE_LOCK=$MAPPORT_WORK/batch59/bake.lock
M=$1; STEPS=$2; B=$MAPPORT_WORK/batch59; O=$MAPPORT_WORK/oracle/cal; ST=$MAPPORT_WORK/${M}_rebake.status
cp $ST 2>/dev/null
# FINISH_PLAIN=1: a map built from the author's source packs under the plain stem (<Map>-LinuxNoEditor.pak)
[ "${FINISH_PLAIN:-0}" = 1 ] && export MAPPORT_PAK_PLAIN=1
MAPPORT_REBAKE_NAV=${FINISH_NAV:-0} MAPPORT_REBAKE_STEPS=$STEPS bash $MAPPORT_WORK/rebake.sh $M Linux > $O/finish_$M.log 2>&1; rc=$?
P=$MAPPORT_RECOVERED/$M/paks/$M-Recovered-LinuxNoEditor.pak; [ "${FINISH_PLAIN:-0}" = 1 ] && P=$MAPPORT_RECOVERED/$M/paks/$M-LinuxNoEditor.pak
# a build that was stopped in its bake never reached build_from_mapsrc.sh's last step, the viewpoints: make them now
# (MeltDown family: rebake rc=0, then "FINISH FAILED rc=0" and nothing handed over)
VP=$MAPPORT_RECOVERED/$M/viewpoints.json
[ $rc = 0 ] && [ -s $P ] && [ ! -s $VP ] && python3 ut4-map-converter/viewpoints.py ${FINISH_MAPSRC:-$PWD/mapsrc-out/$M} $VP --engine "$MAPPORT_UE_VERSION" --platform Linux --pak $P >> $O/finish_$M.log 2>&1
if [ $rc = 0 ] && [ -s $P ] && [ -s $MAPPORT_RECOVERED/$M/viewpoints.json ]; then
  python3 ut4-map-converter/ready_record.py $M --mapsrc ${FINISH_MAPSRC:-$PWD/mapsrc-out/$M} --origin ${FINISH_ORIGIN:-mapsrc} --host $SSH_BATCH --hold "${FINISH_HOLD:-built; awaiting the client check}" >/dev/null
  bash ut4-map-converter/stage_handoff.sh $M /mnt/ut4-ddc/handoff > $B/logs/$M.handoff.log 2>&1 || { echo "HANDOFF-CHECK FAIL the level of $M was not handed off, see $B/logs/$M.handoff.log" >&2; exit 5; }
  mkdir -p $B/claims/$M; { bash $MAPPORT_WORK/buildwarn_lines.sh $ST || echo "BUILDWARN-CHECK FAIL buildwarn_lines.sh did not run"; } > $B/claims/$M/buildwarn
  [ "${FINISH_NOQ:-0}" = 1 ] || : > $B/checkq/$M; echo "FINISH OK $M" >> $O/finish_$M.log
else echo "FINISH FAILED $M rc=$rc" >> $O/finish_$M.log; fi
